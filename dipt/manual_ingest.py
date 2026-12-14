"""Add one paper by hand: an arXiv link, a DOI, or an uploaded PDF.

Everything else in DIPT arrives through the fetch stage. This is the one way
in for a paper a person chooses, such as a long report a professor wants
read. It does the parts of fetch and parse that apply to one paper, then
records the person's choice as a human selection decision, so:

- the selection model cannot exclude it (a person already decided);
- every later stage takes it ahead of the backlog (see
  ``PaperRepository.fetch_papers_by_status``);
- the decision is on record next to any model's, like a restore.

From there it follows the normal flow on the next cycle: categorise,
summarise, score, QA, TRL and the detailed summary. A paper that is already
stored is moved forward rather than added twice.

Nothing here calls a language model. The metadata lookups go to the same
public APIs the fetch stage uses: arXiv's OAI-PMH and OpenAlex.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from typing import Final

import requests

from dipt.agents.parser_agent import ParserAgent
from dipt.config import Settings
from dipt.database.repository import PaperRepository
from dipt.exceptions import DIPTError, RepositoryError
from dipt.models.schemas import (
    PaperRecord,
    PaperSource,
    PaperStatus,
    RelevanceClass,
    SelectionDecision,
    SelectionStage,
)
from dipt.sources.arxiv import ArxivSource, _parse_xml_safely
from dipt.sources.openalex import OpenAlexSource

logger = logging.getLogger(__name__)

_OAI_URL: Final[str] = "https://oaipmh.arxiv.org/oai"
_OAI_NS: Final[str] = "{http://www.openarchives.org/OAI/2.0/}"
_OPENALEX_WORK_URL: Final[str] = "https://api.openalex.org/works/doi:{doi}"
#: The largest PDF accepted from an upload. A 300-page thesis is well under.
MAX_UPLOAD_BYTES: Final[int] = 100 * 1024 * 1024

_ARXIV_NEW: Final[re.Pattern[str]] = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?", re.IGNORECASE)
_ARXIV_OLD: Final[re.Pattern[str]] = re.compile(r"([a-z\-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?", re.IGNORECASE)
_DOI: Final[re.Pattern[str]] = re.compile(r"(10\.\d{4,9}/[^\s\"<>]+)", re.IGNORECASE)
_ARXIV_DOI: Final[re.Pattern[str]] = re.compile(r"10\.48550/arxiv\.(.+)", re.IGNORECASE)

#: Statuses at which a paper has not yet been selected, so adding it by hand
#: sends it on to categorisation.
_BEFORE_SELECTION: Final[frozenset[str]] = frozenset(
    {"fetched", "parsed", "no_pdf", "no_text", "excluded", "rejected"}
)


class ManualIngestError(DIPTError):
    """Raised when a paper cannot be added, with a reason fit for the user."""


@dataclass(frozen=True)
class Reference:
    """What a person typed, recognised.

    Attributes:
        kind: ``arxiv`` or ``doi``.
        value: The arXiv identifier without version, or the bare DOI.
    """

    kind: str
    value: str


@dataclass(frozen=True)
class AddResult:
    """What adding a paper did.

    Attributes:
        paper_id: The paper's id.
        created: ``True`` for a new row, ``False`` if it was already stored.
        status: The paper's status afterwards.
        has_text: Whether its full text is available to summarise.
        message: A sentence for the person who added it.
    """

    paper_id: int
    created: bool
    status: str
    has_text: bool
    message: str


def parse_reference(text: str) -> Reference | None:
    """Recognise an arXiv link or identifier, or a DOI, in what was typed.

    Args:
        text: An arXiv URL or id, a DOI, or a doi.org URL.

    Returns:
        The reference, or ``None`` if nothing usable was recognised.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return None

    doi_match = _DOI.search(cleaned)
    if doi_match:
        doi = doi_match.group(1).rstrip(".,;)")
        arxiv_doi = _ARXIV_DOI.match(doi)
        if arxiv_doi:
            return parse_reference(arxiv_doi.group(1))
        return Reference("doi", doi.lower())

    lowered = cleaned.lower()
    if "arxiv" in lowered or re.fullmatch(r"\s*(arxiv:)?\s*[\w.\-/]+\s*", cleaned):
        match = _ARXIV_NEW.search(cleaned)
        if match:
            return Reference("arxiv", match.group(1))
        match = _ARXIV_OLD.search(cleaned)
        if match:
            return Reference("arxiv", match.group(1))
    return None


def lookup_arxiv(arxiv_id: str, settings: Settings) -> PaperRecord:
    """Fetch one arXiv paper's metadata.

    Args:
        arxiv_id: The identifier, without a version.
        settings: Application settings.

    Returns:
        The paper record.

    Raises:
        ManualIngestError: If arXiv cannot be reached or has no such paper.
    """
    params = {
        "verb": "GetRecord",
        "identifier": f"oai:arXiv.org:{arxiv_id}",
        "metadataPrefix": "arXiv",
    }
    try:
        response = requests.get(_OAI_URL, params=params, timeout=settings.http_timeout_seconds)
    except requests.RequestException as exc:
        raise ManualIngestError(f"arXiv could not be reached: {exc}") from exc
    if response.status_code != 200:
        raise ManualIngestError(f"arXiv answered HTTP {response.status_code}.")
    root = _parse_xml_safely(response.content, "arxiv")
    if root.find(f"{_OAI_NS}error") is not None:
        raise ManualIngestError(f"arXiv has no paper {arxiv_id}.")
    record_el = root.find(f"{_OAI_NS}GetRecord/{_OAI_NS}record")
    if record_el is None:
        raise ManualIngestError(f"arXiv has no paper {arxiv_id}.")
    source = ArxivSource(settings.contact_email, settings.http_timeout_seconds, 1)
    record = source._parse_record(record_el)
    if record is None:
        raise ManualIngestError(f"arXiv's record for {arxiv_id} could not be read.")
    return record


def lookup_doi(doi: str, settings: Settings) -> PaperRecord:
    """Fetch one paper's metadata and open-access PDF link from OpenAlex.

    Args:
        doi: The bare DOI.
        settings: Application settings.

    Returns:
        The paper record. Its ``pdf_url`` is empty when OpenAlex knows no
        open-access copy.

    Raises:
        ManualIngestError: If OpenAlex cannot be reached or does not know it.
    """
    try:
        response = requests.get(
            _OPENALEX_WORK_URL.format(doi=doi),
            params={"mailto": settings.contact_email},
            timeout=settings.http_timeout_seconds,
        )
    except requests.RequestException as exc:
        raise ManualIngestError(f"OpenAlex could not be reached: {exc}") from exc
    if response.status_code == 404:
        raise ManualIngestError(f"OpenAlex does not know the DOI {doi}.")
    if response.status_code != 200:
        raise ManualIngestError(f"OpenAlex answered HTTP {response.status_code}.")
    try:
        raw = response.json()
    except ValueError as exc:
        raise ManualIngestError("OpenAlex returned something unreadable.") from exc
    source = OpenAlexSource(settings.contact_email, settings.http_timeout_seconds, 1)
    record = source._parse_record(raw)
    if record is None:
        raise ManualIngestError(f"OpenAlex's record for {doi} could not be read.")
    return record


def upload_record(title: str, pdf_bytes: bytes, authors: str = "") -> PaperRecord:
    """Build the record for an uploaded PDF.

    The identifier is a hash of the file, so uploading the same file twice
    finds the first copy instead of adding a second.

    Args:
        title: The title the person typed.
        pdf_bytes: The file.
        authors: Optional authors, separated by commas.

    Returns:
        The paper record.

    Raises:
        ManualIngestError: If the title is blank or the file is not a PDF.
    """
    if not title.strip():
        raise ManualIngestError("Give the paper a title.")
    if not pdf_bytes.startswith(b"%PDF"):
        raise ManualIngestError("That file is not a PDF.")
    if len(pdf_bytes) > MAX_UPLOAD_BYTES:
        raise ManualIngestError("That file is larger than 100 MB.")
    digest = hashlib.sha256(pdf_bytes).hexdigest()[:24]
    return PaperRecord(
        title=title.strip(),
        authors=[a.strip() for a in authors.split(",") if a.strip()],
        source=PaperSource.MANUAL,
        source_id=f"manual:{digest}",
    )


def add_paper(
    repo: PaperRepository,
    settings: Settings,
    record: PaperRecord,
    grade: RelevanceClass = RelevanceClass.CORE_SE,
    pdf_bytes: bytes | None = None,
    added_by: str = "dashboard",
    parser: ParserAgent | None = None,
) -> AddResult:
    """Store a paper a person chose and send it on, ahead of the backlog.

    Args:
        repo: The repository.
        settings: Application settings.
        record: The paper's metadata.
        grade: The person's Software Engineering grade for it.
        pdf_bytes: The uploaded file, for an upload.
        added_by: Recorded as who made the decision.
        parser: The parser to use; built from ``settings`` when omitted.

    Returns:
        What happened.

    Raises:
        ManualIngestError: If the paper cannot be stored.
    """
    try:
        created = repo.insert_paper(record)
        found = repo.find_paper(record.source_id, record.doi, record.title)
    except RepositoryError as exc:
        raise ManualIngestError(f"The database refused the paper: {exc}") from exc
    if found is None:
        raise ManualIngestError("The paper could not be stored.")

    paper_id = found["id"]
    status = found["status"]
    has_text = bool(found["full_text_path"])

    if not has_text and status in _BEFORE_SELECTION:
        parser = parser or ParserAgent(repo, settings)
        if pdf_bytes is not None:
            outcome = parser.parse_upload(paper_id, pdf_bytes)
        else:
            outcome = parser.parse_one(paper_id, found["pdf_url"] or record.pdf_url or "")
        has_text = outcome == "parsed"
        logger.info("Added paper %d: parse %s", paper_id, outcome)

    try:
        repo.save_selection_decision(
            paper_id=paper_id,
            stage=SelectionStage.HUMAN,
            model="operator",
            decision=SelectionDecision(
                relevance_class=grade,
                reason="Added by a person from the dashboard.",
                confidence=1.0,
            ),
            human_override=True,
            overridden_by=added_by,
        )
        if status in _BEFORE_SELECTION:
            repo.update_status(paper_id, PaperStatus.SELECTED)
            status = PaperStatus.SELECTED.value
    except RepositoryError as exc:
        raise ManualIngestError(f"The decision could not be recorded: {exc}") from exc

    if created:
        message = f"Added as paper {paper_id}."
    else:
        message = f"Already stored as paper {paper_id}; moved ahead of the backlog."
    if not has_text:
        message += (
            " No full text could be read, so it will be summarised from its "
            "abstract and gets no detailed summary. Upload the PDF to fix that."
        )
    return AddResult(paper_id, created, status, has_text, message)


__all__ = [
    "MAX_UPLOAD_BYTES",
    "AddResult",
    "ManualIngestError",
    "Reference",
    "add_paper",
    "lookup_arxiv",
    "lookup_doi",
    "parse_reference",
    "upload_record",
]

"""Data-access layer for the DIPT system.

The :class:`PaperRepository` encapsulates every SQL statement the application
issues. Keeping SQL in one place (rather than scattered through agents) means
the schema can evolve without touching business logic, and every query is
parameterised, eliminating SQL-injection risk.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING

import psycopg2

from dipt.database.connection import ConnectionPool
from dipt.exceptions import RepositoryError
from dipt.models.schemas import (
    Category,
    CategoryAssignment,
    PaperRecord,
    PaperStatus,
    SelectionDecision,
    SelectionStage,
    TRLAssessment,
)

if TYPE_CHECKING:
    from datetime import datetime

    from dipt.feedback import CleanFeedback

logger = logging.getLogger(__name__)

#: A normalised title shorter than this is too generic to treat two papers as
#: the same one on title alone.
_MIN_DEDUP_TITLE_CHARS = 20


def normalise_title(title: str | None) -> str:
    """Return a title as lower-case letters and digits separated by spaces.

    The Python twin of the normalisation in :meth:`PaperRepository.insert_paper`, used where duplicates
    are found outside SQL.

    Args:
        title: A paper title.

    Returns:
        The normalised title.
    """
    lowered = (title or "").lower()
    out = []
    previous_space = True
    for ch in lowered:
        if ("a" <= ch <= "z") or ("0" <= ch <= "9"):
            out.append(ch)
            previous_space = False
        elif not previous_space:
            out.append(" ")
            previous_space = True
    return "".join(out).strip()


class PaperRepository:
    """Repository for all paper- and category-related persistence.

    Args:
        pool: A configured :class:`ConnectionPool`.
    """

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    # ── Writes: papers ──────────────────────────────────────────────────
    def insert_paper(self, record: PaperRecord) -> bool:
        """Insert a paper unless the same paper is already stored.

        Three things count as "already stored": the same ``source_id``, the
        same DOI, or the same normalised title. The title rule catches the
        common case of an arXiv preprint and the journal version of one paper
        arriving from different sources, which would otherwise cost a full
        run of model time and appear on the site twice. Titles shorter than
        :data:`_MIN_DEDUP_TITLE_CHARS` after normalising are exempt, so two
        different papers that share a generic title are not merged.

        The check and the insert are one statement, so nothing can be inserted
        between them.

        Args:
            record: The normalised paper to insert.

        Returns:
            ``True`` if a new row was inserted, ``False`` if the paper was
            already stored.

        Raises:
            RepositoryError: If the insert fails for any other reason.
        """
        # The three regexp_replace expressions are the SQL twin of
        # normalise_title(); keep them identical to it.
        sql = """
            INSERT INTO papers
                (title, abstract, authors, doi, source, source_id,
                 pdf_url, published_date, status)
            SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s
            WHERE NOT EXISTS (
                SELECT 1 FROM papers
                WHERE (%s::text IS NOT NULL AND doi = %s)
                   OR (
                       length(btrim(regexp_replace(lower(%s), '[^a-z0-9]+', ' ', 'g'))) >= %s
                       AND btrim(regexp_replace(lower(title), '[^a-z0-9]+', ' ', 'g'))
                           = btrim(regexp_replace(lower(%s), '[^a-z0-9]+', ' ', 'g'))
                   )
            )
            ON CONFLICT (source_id) DO NOTHING
            RETURNING id
        """
        params = (
            record.title,
            record.abstract,
            record.authors,
            record.doi,
            record.source.value,
            record.source_id,
            record.pdf_url,
            record.published_date,
            PaperStatus.FETCHED.value,
            record.doi,
            record.doi,
            record.title,
            _MIN_DEDUP_TITLE_CHARS,
            record.title,
        )
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                    inserted = cur.fetchone() is not None
            return inserted
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to insert paper '{record.source_id}': {exc}"
            ) from exc

    def find_paper(
        self, source_id: str, doi: str | None, title: str
    ) -> dict | None:
        """Find a stored paper by the same rules :meth:`insert_paper` dedups on.

        Used when a person adds a paper that is already stored, so the
        existing row is moved forward instead of a second copy being made.

        Args:
            source_id: The source identifier.
            doi: The DOI, if any.
            title: The title.

        Returns:
            ``{"id", "status", "pdf_url", "full_text_path"}``, or ``None``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT id, status, pdf_url, full_text_path
            FROM papers
            WHERE source_id = %s
               OR (%s::text IS NOT NULL AND doi = %s)
               OR (
                   length(btrim(regexp_replace(lower(%s), '[^a-z0-9]+', ' ', 'g'))) >= %s
                   AND btrim(regexp_replace(lower(title), '[^a-z0-9]+', ' ', 'g'))
                       = btrim(regexp_replace(lower(%s), '[^a-z0-9]+', ' ', 'g'))
               )
            ORDER BY (status = 'duplicate') ASC, id ASC
            LIMIT 1
        """
        params = (source_id, doi, doi, title, _MIN_DEDUP_TITLE_CHARS, title)
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                    row = cur.fetchone()
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to look up the paper: {exc}") from exc
        if row is None:
            return None
        return {
            "id": row[0],
            "status": row[1],
            "pdf_url": row[2],
            "full_text_path": row[3],
        }

    def update_status(
        self,
        paper_id: int,
        status: PaperStatus,
        full_text_path: str | None = None,
    ) -> None:
        """Update a paper's status and optionally its text-file path.

        Args:
            paper_id: Primary key of the paper.
            status: New lifecycle status.
            full_text_path: Path to the extracted text file, if applicable.

        Raises:
            RepositoryError: If the update fails.
        """
        if full_text_path is not None:
            sql = "UPDATE papers SET status = %s, full_text_path = %s WHERE id = %s"
            params: tuple = (status.value, full_text_path, paper_id)
        else:
            sql = "UPDATE papers SET status = %s WHERE id = %s"
            params = (status.value, paper_id)

        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to update status for paper {paper_id}: {exc}"
            ) from exc

    # ── Reads: papers ───────────────────────────────────────────────────
    def fetch_papers_by_status(
        self,
        statuses: Sequence[PaperStatus],
        limit: int | None = None,
    ) -> list[dict]:
        """Return papers whose status is in ``statuses``.

        Every stage takes papers in this order and caps how many it takes, so
        the order decides what readers see first:

        1. papers a person added or restored, which somebody is waiting for;
        2. OpenAlex papers, which come only from 14 verified, peer-reviewed
           Software Engineering journals;
        3. arXiv cs.SE preprints, then the old prototype sources;
        4. within each, the most recently published first.

        arXiv used to come first. With hundreds of arXiv papers waiting, no
        journal paper ever reached the front: all 190 approved papers were
        arXiv preprints while 198 journal papers waited.

        Args:
            statuses: Statuses to match.
            limit: Optional maximum number of rows to return.

        Returns:
            A list of dict rows with keys: ``id``, ``title``, ``abstract``,
            ``status``, ``full_text_path``, ``source``, ``pdf_url``.

            ``pdf_url`` is required by :class:`~dipt.agents.parser_agent.ParserAgent`:
            without it every paper looks like it has no PDF and is skipped.

        Raises:
            RepositoryError: If the query fails.
        """
        if not statuses:
            raise ValueError("statuses must not be empty")

        status_values = [s.value for s in statuses]
        # A paper a person added or restored goes ahead of the backlog: it is
        # the one somebody is waiting for.
        sql = """
            SELECT id, title, abstract, status, full_text_path, source, pdf_url
            FROM papers
            WHERE status = ANY(%s)
            ORDER BY
                EXISTS (
                    SELECT 1 FROM dipt_app.selection_decisions h
                    WHERE h.paper_id = papers.id AND h.stage = 'human'
                ) DESC,
                CASE source
                    WHEN 'openalex' THEN 1
                    WHEN 'arxiv'    THEN 2
                    WHEN 'core'     THEN 3
                    WHEN 'dblp'     THEN 4
                    ELSE 5
                END,
                published_date DESC NULLS LAST,
                id ASC
        """
        params: list = [status_values]
        if limit is not None:
            sql += " LIMIT %s"
            params.append(limit)

        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(params))
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to fetch papers by status: {exc}") from exc

    # ── Batches ─────────────────────────────────────────────────────────
    def max_paper_id(self) -> int:
        """Return the highest paper id, or 0 for an empty table.

        Used to tell which papers a fetch added: only one run executes at a
        time, so every id above the value read before a fetch belongs to it.

        Raises:
            RepositoryError: If the query fails.
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT COALESCE(MAX(id), 0) FROM papers")
                    return int(cur.fetchone()[0])
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to read the highest paper id: {exc}") from exc

    def create_batch(
        self,
        label: str,
        target_size: int | None,
        from_date,
        to_date,
        notes: str | None = None,
    ) -> int:
        """Create a batch row and return its id.

        Args:
            label: Unique human-readable label.
            target_size: How many new papers were asked for.
            from_date: Start of the fetch window.
            to_date: End of the fetch window.
            notes: Optional free text.

        Raises:
            RepositoryError: If the insert fails, including a duplicate label.
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO dipt_app.batches
                            (label, target_size, from_date, to_date, notes)
                        VALUES (%s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (label, target_size, from_date, to_date, notes),
                    )
                    return cur.fetchone()[0]
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to create batch {label!r}: {exc}") from exc

    def tag_new_papers(self, batch_id: int, above_id: int) -> int:
        """Add every paper with an id above ``above_id`` to a batch.

        Args:
            batch_id: The batch.
            above_id: The highest paper id before the fetch began.

        Returns:
            How many papers were tagged.

        Raises:
            RepositoryError: If the insert fails.
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO dipt_app.batch_papers (batch_id, paper_id)
                        SELECT %s, id FROM papers WHERE id > %s
                        ON CONFLICT DO NOTHING
                        """,
                        (batch_id, above_id),
                    )
                    return cur.rowcount
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to tag batch {batch_id}: {exc}") from exc

    def batch_progress(self) -> list[dict]:
        """Return every batch with its papers counted by status.

        Returns:
            Dict rows with ``id``, ``label``, ``created_at``, ``target_size``,
            ``total`` and ``by_status`` (a mapping of status to count).

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT b.id, b.label, b.created_at, b.target_size, b.from_date,
                   b.to_date, p.status, COUNT(bp.paper_id)
            FROM dipt_app.batches b
            LEFT JOIN dipt_app.batch_papers bp ON bp.batch_id = b.id
            LEFT JOIN papers p ON p.id = bp.paper_id
            GROUP BY b.id, b.label, b.created_at, b.target_size, b.from_date,
                     b.to_date, p.status
            ORDER BY b.created_at DESC
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    raw = cur.fetchall()
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to read batch progress: {exc}") from exc

        batches: dict[int, dict] = {}
        for bid, label, created, target, start, end, status, count in raw:
            batch = batches.setdefault(
                bid,
                {
                    "id": bid,
                    "label": label,
                    "created_at": created,
                    "target_size": target,
                    "from_date": start,
                    "to_date": end,
                    "total": 0,
                    "by_status": {},
                },
            )
            if status is not None:
                batch["by_status"][status] = count
                batch["total"] += count
        return list(batches.values())

    def batch_ranking(self, batch_id: int, limit: int = 20) -> list[dict]:
        """Rank a batch's scored papers against each other.

        This is the point of ingesting in batches: a paper can only be called
        one of the best of the month once the month's papers are in one pool.

        Args:
            batch_id: The batch.
            limit: How many to return.

        Returns:
            Dict rows ordered by relevance, then TRL.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT p.id, p.title, p.status, s.relevance_score, t.trl
            FROM dipt_app.batch_papers bp
            JOIN papers p ON p.id = bp.paper_id
            JOIN scores s ON s.paper_id = p.id
            LEFT JOIN LATERAL (
                SELECT trl FROM dipt_app.trl_assessments
                WHERE paper_id = p.id ORDER BY assessed_at DESC LIMIT 1
            ) t ON TRUE
            WHERE bp.batch_id = %s
            ORDER BY s.relevance_score DESC, t.trl DESC NULLS LAST, p.id
            LIMIT %s
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (batch_id, limit))
                    columns = [desc[0] for desc in cur.description]
                    return [dict(zip(columns, row, strict=True)) for row in cur.fetchall()]
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to rank batch {batch_id}: {exc}") from exc

    def backlog_count(self) -> int:
        """Return how many papers are still waiting for a processing stage.

        The schedule daemon uses this to decide whether to run another
        process-only cycle after a short rest, or to wait for the next fetch.

        Raises:
            RepositoryError: If the query fails.
        """
        waiting = [
            PaperStatus.FETCHED.value,
            PaperStatus.PARSED.value,
            PaperStatus.NO_PDF.value,
            PaperStatus.SELECTED.value,
            PaperStatus.CATEGORISED.value,
            PaperStatus.SUMMARISED.value,
            PaperStatus.SCORED.value,
        ]
        # A scored paper with an open QA flag is held back from QA until a
        # person resolves the flag, so no stage can pick it up. Counting it
        # would make the backlog look stuck whenever only flagged papers are
        # left, and the daemon would mistake waiting for a human for failure.
        sql = """
            SELECT COUNT(*) FROM papers p
            WHERE p.status = ANY(%s)
              AND NOT (
                  p.status = %s
                  AND EXISTS (
                      SELECT 1 FROM qa_flags q
                      WHERE q.paper_id = p.id AND q.resolved = FALSE
                  )
              )
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (waiting, PaperStatus.SCORED.value))
                    return int(cur.fetchone()[0])
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to count the backlog: {exc}") from exc

    # ── Reader feedback ─────────────────────────────────────────────────
    def known_paper_ids(self) -> set[int]:
        """Return every paper id, so imported feedback can be checked cheaply.

        Returns:
            The set of ids in ``papers``.

        Raises:
            RepositoryError: If the query fails.
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT id FROM papers")
                    return {row[0] for row in cur.fetchall()}
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to list paper ids: {exc}") from exc

    def save_feedback(
        self,
        record: CleanFeedback,
        source: str = "dashboard",
        external_id: str | None = None,
    ) -> int | None:
        """Store one validated feedback record.

        Takes a :class:`~dipt.feedback.CleanFeedback` rather than loose
        fields, so nothing reaches this table without passing validation.

        Args:
            record: The cleaned feedback.
            source: ``dashboard``, ``public`` or ``import``.
            external_id: The Netlify submission id, for imported feedback.

        Returns:
            The new row id, or ``None`` if this external id was imported
            before.

        Raises:
            RepositoryError: If the insert fails.
        """
        sql = """
            INSERT INTO dipt_app.paper_feedback
                (paper_id, source, rating, comment, submitter_name, external_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (external_id) WHERE external_id IS NOT NULL DO NOTHING
            RETURNING id
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql,
                        (
                            record.paper_id,
                            source,
                            record.rating,
                            record.comment or None,
                            record.submitter_name,
                            external_id,
                        ),
                    )
                    row = cur.fetchone()
                    return row[0] if row else None
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to save feedback: {exc}") from exc

    def list_feedback(
        self,
        status: str | None = None,
        limit: int = 200,
    ) -> list[dict]:
        """Return feedback with its paper title and latest review, newest first.

        Args:
            status: Restrict to one status, or ``None`` for all.
            limit: Maximum rows.

        Returns:
            Dict rows.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT f.id, f.paper_id, p.title, f.source, f.rating, f.comment,
                   f.submitter_name, f.status, f.submitted_at,
                   r.classification, r.summary AS review_summary,
                   r.model AS review_model
            FROM dipt_app.paper_feedback f
            JOIN papers p ON p.id = f.paper_id
            LEFT JOIN LATERAL (
                SELECT classification, summary, model
                FROM dipt_app.feedback_reviews
                WHERE feedback_id = f.id
                ORDER BY reviewed_at DESC LIMIT 1
            ) r ON TRUE
            WHERE (%s::text IS NULL OR f.status = %s)
            ORDER BY f.submitted_at DESC
            LIMIT %s
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (status, status, limit))
                    columns = [desc[0] for desc in cur.description]
                    return [
                        dict(zip(columns, row, strict=True))
                        for row in cur.fetchall()
                    ]
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to list feedback: {exc}") from exc

    def pending_feedback(self, limit: int | None = None) -> list[dict]:
        """Return feedback not yet reviewed, with the paper's title.

        Args:
            limit: Maximum rows.

        Returns:
            Dict rows with ``id``, ``paper_id``, ``title``, ``rating`` and
            ``comment``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT f.id, f.paper_id, p.title, f.rating, f.comment
            FROM dipt_app.paper_feedback f
            JOIN papers p ON p.id = f.paper_id
            WHERE f.status = 'new'
            ORDER BY f.submitted_at ASC
        """
        params: list = []
        if limit is not None:
            sql += " LIMIT %s"
            params.append(limit)
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(params))
                    columns = [desc[0] for desc in cur.description]
                    return [
                        dict(zip(columns, row, strict=True))
                        for row in cur.fetchall()
                    ]
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to list pending feedback: {exc}") from exc

    def record_feedback_review(
        self,
        feedback_id: int,
        classification: str,
        summary: str,
        model: str,
    ) -> None:
        """Store a review and mark the feedback reviewed, in one transaction.

        This writes to the feedback tables only. It is the review agent's
        entire write path, which is what keeps that agent unable to touch a
        paper, a summary or a score however a comment is worded.

        Args:
            feedback_id: The feedback reviewed.
            classification: The proposed category.
            summary: The proposed one-line reading.
            model: Model tag that produced it.

        Raises:
            RepositoryError: If the write fails.
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO dipt_app.feedback_reviews
                            (feedback_id, classification, summary, model)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (feedback_id, classification, summary, model),
                    )
                    cur.execute(
                        """
                        UPDATE dipt_app.paper_feedback SET status = 'reviewed'
                        WHERE id = %s AND status = 'new'
                        """,
                        (feedback_id,),
                    )
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to record the review of feedback {feedback_id}: {exc}"
            ) from exc

    def set_feedback_status(self, feedback_id: int, status: str) -> None:
        """Set a feedback record's status, as an operator.

        Args:
            feedback_id: The record.
            status: ``new``, ``reviewed``, ``actioned`` or ``dismissed``.

        Raises:
            RepositoryError: If the update fails, including an unknown status.
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE dipt_app.paper_feedback SET status = %s WHERE id = %s",
                        (status, feedback_id),
                    )
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to update feedback {feedback_id}: {exc}"
            ) from exc

    def start_stage_run(self, stage: str, model: str | None = None) -> int | None:
        """Record that a stage has started, returning the row id.

        Bookkeeping must never be the reason a stage does not run, so a write
        failure is logged and reported as ``None`` instead of raised.

        Args:
            stage: The stage name.
            model: The model tag it uses, if it uses one.

        Returns:
            The new row id, or ``None`` if it could not be written.
        """
        sql = """
            INSERT INTO dipt_app.stage_runs (stage, model)
            VALUES (%s, %s)
            RETURNING id
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (stage, model))
                    return cur.fetchone()[0]
        except psycopg2.Error:
            logger.warning("Could not record the start of stage %s", stage)
            return None

    def finish_stage_run(
        self,
        run_id: int | None,
        outcome: str,
        attempted: int = 0,
        succeeded: int = 0,
        error_class: str | None = None,
        error_detail: str | None = None,
    ) -> None:
        """Record how a stage ended. Never raises.

        Args:
            run_id: The id from :meth:`start_stage_run`, or ``None``.
            outcome: ``ok``, ``failed``, ``timeout`` or ``empty``.
            attempted: Papers the stage picked up.
            succeeded: Papers it finished.
            error_class: Exception class name, when it failed.
            error_detail: Exception message, truncated, when it failed.
        """
        if run_id is None:
            return
        sql = """
            UPDATE dipt_app.stage_runs
            SET finished_at = now(), outcome = %s, papers_attempted = %s,
                papers_succeeded = %s, error_class = %s, error_detail = %s
            WHERE id = %s
        """
        detail = (error_detail or "")[:2000] or None
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql,
                        (
                            outcome,
                            attempted,
                            succeeded,
                            error_class,
                            detail,
                            run_id,
                        ),
                    )
        except psycopg2.Error:
            logger.warning("Could not record the end of stage run %s", run_id)

    def last_stage_run_at(self, stage: str, outcome: str) -> datetime | None:
        """Return when a stage last started with a given outcome.

        Args:
            stage: The stage name, such as ``publish``.
            outcome: The outcome to look for, such as ``ok`` or ``failed``.

        Returns:
            The start time, or ``None`` if there is no such run or it could not
            be read. A read failure is logged, not raised, so bookkeeping never
            stops a stage.
        """
        sql = """
            SELECT max(started_at)
            FROM dipt_app.stage_runs
            WHERE stage = %s AND outcome = %s
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (stage, outcome))
                    return cur.fetchone()[0]
        except psycopg2.Error:
            logger.warning("Could not read the last %s run of stage %s", outcome, stage)
            return None

    def recent_stage_runs(self, limit: int = 50) -> list[dict]:
        """Return the most recent stage executions, newest first.

        Args:
            limit: Maximum rows to return.

        Returns:
            Dict rows from ``dipt_app.stage_runs`` with a computed
            ``duration_s``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT id, stage, model, started_at, finished_at, outcome,
                   papers_attempted, papers_succeeded, error_class,
                   error_detail,
                   EXTRACT(EPOCH FROM (COALESCE(finished_at, now())
                                       - started_at)) AS duration_s
            FROM dipt_app.stage_runs
            ORDER BY started_at DESC
            LIMIT %s
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (limit,))
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to list stage runs: {exc}") from exc

    def stage_throughput(self) -> dict[str, float]:
        """Return measured seconds per paper for each stage.

        Computed from completed runs that finished at least one paper, so an
        estimated time remaining on the dashboard is based on this machine's
        real behaviour rather than a guess.

        Returns:
            A mapping of stage name to median seconds per finished paper.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT stage,
                   PERCENTILE_CONT(0.5) WITHIN GROUP (
                       ORDER BY EXTRACT(EPOCH FROM (finished_at - started_at))
                                / papers_succeeded
                   ) AS seconds_per_paper
            FROM dipt_app.stage_runs
            WHERE finished_at IS NOT NULL AND papers_succeeded > 0
            GROUP BY stage
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    return {row[0]: float(row[1]) for row in cur.fetchall()}
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to read stage throughput: {exc}") from exc

    def save_trl_assessment(
        self,
        paper_id: int,
        assessment: TRLAssessment,
        model: str,
        rubric_version: str,
    ) -> int:
        """Store a Technology Readiness Level judgement.

        Written to its own table, never onto ``scores``. The relevance score
        and the readiness level are independent readings and must stay
        independently auditable: a malformed TRL answer cannot damage a
        relevance score it never shares a row with.

        ``rubric_version`` is stored because assessments made under different
        level definitions are not comparable.

        Args:
            paper_id: The paper assessed.
            assessment: The judgement.
            model: Model tag that produced it.
            rubric_version: Version of the rubric in force.

        Returns:
            The id of the inserted row.

        Raises:
            RepositoryError: If the insert fails.
        """
        sql = """
            INSERT INTO dipt_app.trl_assessments
                (paper_id, trl, evidence, confidence, model, rubric_version)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql,
                        (
                            paper_id,
                            assessment.trl,
                            assessment.evidence,
                            assessment.confidence,
                            model,
                            rubric_version,
                        ),
                    )
                    return cur.fetchone()[0]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to save the TRL for paper {paper_id}: {exc}"
            ) from exc

    def fetch_papers_without_trl(self, limit: int | None = None) -> list[dict]:
        """Return summarised papers that have no readiness level yet.

        Args:
            limit: Maximum rows to return.

        Returns:
            Dict rows with ``id`` and ``title``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT p.id, p.title
            FROM papers p
            JOIN summaries s ON s.paper_id = p.id
            WHERE NOT EXISTS (
                SELECT 1 FROM dipt_app.trl_assessments t
                WHERE t.paper_id = p.id
            )
            ORDER BY
                EXISTS (
                    SELECT 1 FROM dipt_app.selection_decisions h
                    WHERE h.paper_id = p.id AND h.stage = 'human'
                ) DESC,
                p.id ASC
        """
        params: list = []
        if limit is not None:
            sql += " LIMIT %s"
            params.append(limit)

        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(params))
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to list papers without a TRL: {exc}"
            ) from exc

    # ── Detailed summaries ──────────────────────────────────────────────
    def save_detailed_summary(
        self,
        paper_id: int,
        parts: Sequence[tuple[str, str]],
        body: str,
        word_count: int,
        strategy: str,
        chars_total: int,
        chars_read: int,
        rounds: int,
        model_notes: str | None,
        model_write: str,
    ) -> int:
        """Store a one-page detailed summary. Append-only; the latest is shown.

        Args:
            paper_id: The paper summarised.
            parts: ``(heading, text)`` pairs in reading order.
            body: The same text as plain text with headings.
            word_count: Words in the summary.
            strategy: ``single`` or ``sectioned``.
            chars_total: Length of the paper's body.
            chars_read: Characters of the body read.
            rounds: Condensing rounds needed.
            model_notes: Model that took section notes, if any.
            model_write: Model that wrote the page.

        Returns:
            The id of the inserted row.

        Raises:
            RepositoryError: If the insert fails.
        """
        sql = """
            INSERT INTO dipt_app.detailed_summaries
                (paper_id, parts, body, word_count, strategy, chars_total,
                 chars_read, rounds, model_notes, model_write)
            VALUES (%s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """
        payload = json.dumps([{"heading": h, "text": t} for h, t in parts])
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql,
                        (
                            paper_id,
                            payload,
                            body,
                            word_count,
                            strategy,
                            chars_total,
                            chars_read,
                            rounds,
                            model_notes,
                            model_write,
                        ),
                    )
                    return cur.fetchone()[0]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to save the detailed summary for paper {paper_id}: {exc}"
            ) from exc

    def fetch_papers_without_detailed_summary(
        self, limit: int | None = None
    ) -> list[dict]:
        """Return summarised papers with extracted text and no detailed summary.

        Papers a person added or restored come first, then approved papers,
        because those are the ones readers are looking at.

        Args:
            limit: Maximum rows to return.

        Returns:
            Dict rows with ``id``, ``title`` and ``full_text_path``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT p.id, p.title, p.full_text_path
            FROM papers p
            JOIN summaries s ON s.paper_id = p.id
            WHERE p.full_text_path IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM dipt_app.detailed_summaries d
                  WHERE d.paper_id = p.id
              )
            ORDER BY
                EXISTS (
                    SELECT 1 FROM dipt_app.selection_decisions h
                    WHERE h.paper_id = p.id AND h.stage = 'human'
                ) DESC,
                (p.status = 'approved') DESC,
                p.id ASC
        """
        params: list = []
        if limit is not None:
            sql += " LIMIT %s"
            params.append(limit)
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(params))
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to list papers without a detailed summary: {exc}"
            ) from exc

    def latest_detailed_summaries(self) -> dict[int, dict]:
        """Return the latest detailed summary of every paper that has one.

        Returns:
            ``{paper_id: {"parts": [...], "word_count": int, "strategy": str,
            "chars_total": int, "chars_read": int, "model": str,
            "created_at": datetime}}``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT DISTINCT ON (paper_id)
                   paper_id, parts, word_count, strategy, chars_total,
                   chars_read, model_write, created_at
            FROM dipt_app.detailed_summaries
            ORDER BY paper_id, created_at DESC, id DESC
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    rows = cur.fetchall()
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to read detailed summaries: {exc}"
            ) from exc
        return {
            row[0]: {
                "parts": row[1] if isinstance(row[1], list) else json.loads(row[1]),
                "word_count": row[2],
                "strategy": row[3],
                "chars_total": row[4],
                "chars_read": row[5],
                "model": row[6],
                "created_at": row[7],
            }
            for row in rows
        }

    def get_detailed_summary(self, paper_id: int) -> dict | None:
        """Return the latest detailed summary of one paper, or ``None``.

        Args:
            paper_id: The paper.

        Returns:
            The same shape as one value of :meth:`latest_detailed_summaries`.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT parts, word_count, strategy, chars_total, chars_read,
                   model_write, created_at
            FROM dipt_app.detailed_summaries
            WHERE paper_id = %s
            ORDER BY created_at DESC, id DESC
            LIMIT 1
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (paper_id,))
                    row = cur.fetchone()
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to read the detailed summary for paper {paper_id}: {exc}"
            ) from exc
        if row is None:
            return None
        return {
            "parts": row[0] if isinstance(row[0], list) else json.loads(row[0]),
            "word_count": row[1],
            "strategy": row[2],
            "chars_total": row[3],
            "chars_read": row[4],
            "model": row[5],
            "created_at": row[6],
        }

    def two_score_comparison(self) -> list[dict]:
        """Return both scores side by side for every paper that has both.

        This is what makes carrying two scores worth the model time: the rows
        where they disagree. A paper with high industrial relevance at TRL 2
        matters to practitioners but is nowhere near deployable, and a single
        unvalidated score cannot express that.

        Uses the most recent assessment per paper.

        Returns:
            Dict rows with ``paper_id``, ``title``, ``relevance_score``,
            ``trl``, ``trl_evidence`` and ``status``, ordered by the widest
            disagreement first.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT p.id AS paper_id,
                   p.title,
                   p.status,
                   sc.relevance_score,
                   t.trl,
                   t.evidence AS trl_evidence,
                   ABS((sc.relevance_score / 10.0) - (t.trl / 9.0))
                       AS normalised_gap
            FROM papers p
            JOIN scores sc ON sc.paper_id = p.id
            JOIN (
                SELECT DISTINCT ON (paper_id) paper_id, trl, evidence
                FROM dipt_app.trl_assessments
                ORDER BY paper_id, assessed_at DESC
            ) t ON t.paper_id = p.id
            ORDER BY normalised_gap DESC
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to compare the two scores: {exc}"
            ) from exc

    def save_summary_run(
        self,
        paper_id: int,
        strategy: str,
        chars_total: int,
        chars_read: int,
        model_section: str | None,
        model_combine: str | None,
        sections: Sequence[tuple[int, str, int, int, str]] = (),
        superseded_summary_text: str | None = None,
    ) -> int:
        """Record how a summary was produced, and from how much of the paper.

        Coverage is stored rather than recomputed so the improvement over the
        old head-and-tail excerpt is a fact in the database instead of a claim
        in a commit message. The previous summary is kept verbatim, so
        re-summarising a paper never destroys what was there before.

        The run and its sections are written in one transaction: a half
        recorded run would misreport coverage.

        Args:
            paper_id: The paper summarised.
            strategy: ``head_tail``, ``sectioned`` or ``abstract_only``.
            chars_total: Length of the paper's extracted text.
            chars_read: Characters actually sent to a model.
            model_section: Model used for the per-section pass, if any.
            model_combine: Model used to combine the parts.
            sections: Tuples of
                ``(index, label, char_start, char_end, partial_summary)``.
            superseded_summary_text: The summary this run replaces, if any.

        Returns:
            The id of the inserted run.

        Raises:
            RepositoryError: If the insert fails.
        """
        coverage = min(chars_read / chars_total, 1.0) if chars_total else None
        run_sql = """
            INSERT INTO dipt_app.summary_runs
                (paper_id, strategy, sections_count, chars_total, chars_read,
                 coverage, model_section, model_combine,
                 superseded_summary_text)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """
        section_sql = """
            INSERT INTO dipt_app.summary_sections
                (summary_run_id, section_index, section_label,
                 char_start, char_end, partial_summary)
            VALUES (%s, %s, %s, %s, %s, %s)
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        run_sql,
                        (
                            paper_id,
                            strategy,
                            len(sections),
                            chars_total,
                            chars_read,
                            coverage,
                            model_section,
                            model_combine,
                            superseded_summary_text,
                        ),
                    )
                    run_id = cur.fetchone()[0]
                    for index, label, start, end, partial in sections:
                        cur.execute(
                            section_sql,
                            (run_id, index, label, start, end, partial),
                        )
            return run_id
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to save the summary run for paper {paper_id}: {exc}"
            ) from exc

    def summary_coverage_stats(self) -> list[dict]:
        """Return coverage figures per summarisation strategy.

        Returns:
            One row per strategy with the run count and the mean, median and
            lowest coverage it achieved.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT strategy,
                   COUNT(*) AS runs,
                   AVG(coverage) AS mean_coverage,
                   PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY coverage)
                       AS median_coverage,
                   MIN(coverage) AS min_coverage,
                   AVG(sections_count) AS mean_sections
            FROM dipt_app.summary_runs
            GROUP BY strategy
            ORDER BY strategy
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to read summary coverage stats: {exc}"
            ) from exc

    def approved_relevance_scores(self) -> list[dict]:
        """Return every approved paper's relevance score.

        Returns:
            Dict rows with ``id``, ``title`` and ``relevance_score``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT p.id, p.title, s.relevance_score
            FROM papers p
            JOIN scores s ON s.paper_id = p.id
            WHERE p.status = 'approved' AND s.relevance_score IS NOT NULL
            ORDER BY p.id
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to read relevance scores: {exc}") from exc

    def latest_selection_by_status(
        self, statuses: Sequence[PaperStatus]
    ) -> list[dict]:
        """Return each paper's latest selection decision, for given statuses.

        Args:
            statuses: Paper statuses to include.

        Returns:
            Dict rows with ``id``, ``title``, ``status``, ``stage``,
            ``relevance_class``, ``se_extent``, ``reason``, ordered by id.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT p.id, p.title, p.status, d.stage, d.relevance_class,
                   d.se_extent, d.reason
            FROM papers p
            JOIN (
                SELECT DISTINCT ON (paper_id)
                       paper_id, stage, relevance_class, se_extent, reason
                FROM dipt_app.selection_decisions
                ORDER BY paper_id, decided_at DESC, id DESC
            ) d ON d.paper_id = p.id
            WHERE p.status = ANY(%s)
            ORDER BY p.id
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, ([s.value for s in statuses],))
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to read the latest selection decisions: {exc}"
            ) from exc

    def save_selection_decision(
        self,
        paper_id: int,
        stage: SelectionStage,
        model: str,
        decision: SelectionDecision,
        run_label: str | None = None,
        human_override: bool = False,
        overridden_by: str | None = None,
    ) -> int:
        """Append a selection judgement for a paper.

        Decisions accumulate rather than replace. Keeping the disagreements is
        the point: it is what lets the before and after comparison be a query
        over recorded evidence instead of a remembered number.

        Args:
            paper_id: The paper judged.
            stage: Which step produced the judgement.
            model: Model tag that produced it, or the operator's name for a
                human override.
            decision: The judgement itself.
            run_label: Groups decisions made in one pass.
            human_override: Whether an operator set this by hand.
            overridden_by: Who set it, when ``human_override`` is true.

        Returns:
            The id of the inserted row.

        Raises:
            RepositoryError: If the insert fails.
        """
        sql = """
            INSERT INTO dipt_app.selection_decisions
                (paper_id, stage, model, relevance_class, se_extent,
                 se_topics, reason, confidence, run_label,
                 human_override, overridden_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql,
                        (
                            paper_id,
                            stage.value,
                            model,
                            decision.relevance_class.value,
                            decision.se_extent.value,
                            decision.se_topics,
                            decision.reason,
                            decision.confidence,
                            run_label,
                            human_override,
                            overridden_by,
                        ),
                    )
                    return cur.fetchone()[0]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to save a selection decision for paper {paper_id}: {exc}"
            ) from exc

    def selection_distribution(
        self,
        run_label: str | None = None,
        stage: SelectionStage | None = None,
    ) -> dict[str, int]:
        """Return a count of papers per relevance grade.

        Counts the most recent decision per paper within the matching set, so
        a paper re-graded twice is counted once.

        Args:
            run_label: Restrict to one run, or ``None`` for all of them.
            stage: Restrict to one stage, or ``None`` for all of them.

        Returns:
            A mapping of relevance grade to paper count.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT relevance_class, COUNT(*)
            FROM (
                SELECT DISTINCT ON (paper_id) paper_id, relevance_class
                FROM dipt_app.selection_decisions
                WHERE (%s::text IS NULL OR run_label = %s)
                  AND (%s::text IS NULL OR stage = %s)
                ORDER BY paper_id, decided_at DESC
            ) AS latest
            GROUP BY relevance_class
        """
        stage_value = stage.value if stage else None
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql,
                        (run_label, run_label, stage_value, stage_value),
                    )
                    return {row[0]: row[1] for row in cur.fetchall()}
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to read the selection distribution: {exc}"
            ) from exc

    def latest_selection_decisions(
        self,
        limit: int | None = None,
        relevance_class: str | None = None,
    ) -> list[dict]:
        """Return the most recent decision for each paper.

        Args:
            limit: Maximum rows to return.
            relevance_class: Restrict to one grade, or ``None`` for all.

        Returns:
            A list of dict rows carrying the paper title alongside the grade.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT latest.paper_id, p.title, p.status, latest.relevance_class,
                   latest.se_extent, latest.se_topics, latest.reason,
                   latest.confidence, latest.model, latest.stage,
                   latest.decided_at
            FROM (
                SELECT DISTINCT ON (paper_id) *
                FROM dipt_app.selection_decisions
                ORDER BY paper_id, decided_at DESC
            ) AS latest
            JOIN papers p ON p.id = latest.paper_id
            WHERE (%s::text IS NULL OR latest.relevance_class = %s)
            ORDER BY latest.decided_at DESC
        """
        params: list = [relevance_class, relevance_class]
        if limit is not None:
            sql += " LIMIT %s"
            params.append(limit)

        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(params))
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to list selection decisions: {exc}"
            ) from exc

    def fetch_papers_missing_pdf_url(
        self,
        source: str,
        limit: int | None = None,
    ) -> list[dict]:
        """Return papers from ``source`` that hold no PDF link.

        These are papers the fetcher admitted but the parser could never
        download, because no usable link was ever stored. They sit at
        ``no_pdf`` forever: the parser cannot retry what it has no address
        for. Recovering them means asking the source again for a better link,
        which is what :mod:`scripts.backfill_openalex_pdfs` does.

        Args:
            source: Source name to match, for example ``"openalex"``.
            limit: Optional maximum number of rows to return.

        Returns:
            A list of dict rows with keys ``id``, ``source_id``, ``title``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT id, source_id, title
            FROM papers
            WHERE source = %s
              AND status = %s
              AND (pdf_url IS NULL OR btrim(pdf_url) = '')
            ORDER BY id ASC
        """
        params: list = [source, PaperStatus.NO_PDF.value]
        if limit is not None:
            sql += " LIMIT %s"
            params.append(limit)

        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(params))
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to fetch papers missing a PDF url: {exc}"
            ) from exc

    def set_pdf_url_and_status(
        self,
        paper_id: int,
        pdf_url: str,
        status: PaperStatus,
    ) -> None:
        """Store a recovered PDF link and move the paper back into the flow.

        Only these two columns change. Nothing already extracted or judged
        about the paper is touched.

        Args:
            paper_id: The paper to update.
            pdf_url: The recovered link.
            status: The status to set, normally
                :attr:`~dipt.models.schemas.PaperStatus.FETCHED` so the parser
                picks the paper up on its next run.

        Raises:
            RepositoryError: If the update fails.
        """
        sql = "UPDATE papers SET pdf_url = %s, status = %s WHERE id = %s"
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (pdf_url, status.value, paper_id))
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to set the pdf url for paper {paper_id}: {exc}"
            ) from exc

    def count_by_status(self) -> dict[str, int]:
        """Return a mapping of status to paper count.

        Returns:
            Dict mapping each status string to its count.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = "SELECT status, COUNT(*) FROM papers GROUP BY status"
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    return {row[0]: row[1] for row in cur.fetchall()}
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to count papers by status: {exc}") from exc

    # ── Categories ──────────────────────────────────────────────────────
    def load_active_categories(self) -> list[Category]:
        """Load all active categories ordered by id.

        Returns:
            A list of :class:`Category` objects.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT id, name, COALESCE(description, '')
            FROM categories
            WHERE is_active = TRUE
            ORDER BY id ASC
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    rows = cur.fetchall()
            return [
                Category(id=row[0], name=row[1], description=row[2])
                for row in rows
            ]
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to load categories: {exc}") from exc

    def save_category_assignments(
        self,
        paper_id: int,
        assignments: Sequence[CategoryAssignment],
    ) -> int:
        """Persist category assignments for a paper.

        Existing assignments for the same (paper, category) pair have their
        confidence updated.

        Args:
            paper_id: The paper receiving the assignments.
            assignments: Category assignments to persist.

        Returns:
            The number of assignment rows written.

        Raises:
            RepositoryError: If the write fails.
        """
        if not assignments:
            return 0

        sql = """
            INSERT INTO paper_categories (paper_id, category_id, confidence)
            VALUES (%s, %s, %s)
            ON CONFLICT (paper_id, category_id)
            DO UPDATE SET confidence = EXCLUDED.confidence
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    for assignment in assignments:
                        cur.execute(
                            sql,
                            (paper_id, assignment.category_id, assignment.confidence),
                        )
            return len(assignments)
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to save category assignments for paper {paper_id}: {exc}"
            ) from exc

    # ── Summaries ───────────────────────────────────────────────────────
    def save_summary(
        self, paper_id: int, summary_text: str, model_used: str
    ) -> None:
        """Persist (or replace) a paper's summary.

        Each paper has at most one summary; re-running the summarisation stage
        overwrites the previous text and records the model used.

        Args:
            paper_id: The paper being summarised.
            summary_text: The rendered summary to store.
            model_used: Tag of the model that produced the summary.

        Raises:
            RepositoryError: If the write fails.
        """
        sql = """
            INSERT INTO summaries (paper_id, summary_text, model_used)
            VALUES (%s, %s, %s)
            ON CONFLICT (paper_id)
            DO UPDATE SET
                summary_text = EXCLUDED.summary_text,
                model_used = EXCLUDED.model_used,
                generated_at = now()
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (paper_id, summary_text, model_used))
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to save summary for paper {paper_id}: {exc}"
            ) from exc

    def get_summary(self, paper_id: int) -> str | None:
        """Return the stored summary text for a paper, if any.

        Args:
            paper_id: The paper to look up.

        Returns:
            The summary text, or ``None`` if the paper has no summary.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = "SELECT summary_text FROM summaries WHERE paper_id = %s"
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (paper_id,))
                    row = cur.fetchone()
            return row[0] if row else None
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to load summary for paper {paper_id}: {exc}"
            ) from exc

    # ── Scores ──────────────────────────────────────────────────────────
    def save_score(
        self,
        paper_id: int,
        relevance_score: float,
        rationale: str,
        model_used: str,
    ) -> None:
        """Persist (or replace) a paper's industrial-relevance score.

        Args:
            paper_id: The paper being scored.
            relevance_score: Score on the 1 to 10 scale.
            rationale: Written justification for the score.
            model_used: Tag of the model that produced the score.

        Raises:
            RepositoryError: If the write fails.
        """
        sql = """
            INSERT INTO scores (paper_id, relevance_score, score_rationale, model_used)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (paper_id)
            DO UPDATE SET
                relevance_score = EXCLUDED.relevance_score,
                score_rationale = EXCLUDED.score_rationale,
                model_used = EXCLUDED.model_used,
                scored_at = now()
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql, (paper_id, relevance_score, rationale, model_used)
                    )
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to save score for paper {paper_id}: {exc}"
            ) from exc

    def get_score(self, paper_id: int) -> dict | None:
        """Return the stored score for a paper, if any.

        Args:
            paper_id: The paper to look up.

        Returns:
            A dict with keys ``relevance_score`` and ``score_rationale``, or
            ``None`` if the paper has not been scored.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = (
            "SELECT relevance_score, score_rationale FROM scores "
            "WHERE paper_id = %s"
        )
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (paper_id,))
                    row = cur.fetchone()
            if row is None:
                return None
            return {"relevance_score": row[0], "score_rationale": row[1]}
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to load score for paper {paper_id}: {exc}"
            ) from exc

    # ── QA flags ────────────────────────────────────────────────────────
    def save_qa_flag(
        self, paper_id: int, flag_type: str, description: str
    ) -> None:
        """Record an unresolved QA flag for human review.

        Args:
            paper_id: The paper being flagged.
            flag_type: Short machine-readable category of the problem.
            description: Human-readable explanation of the problem.

        Raises:
            RepositoryError: If the write fails.
        """
        sql = """
            INSERT INTO qa_flags (paper_id, flag_type, description)
            VALUES (%s, %s, %s)
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (paper_id, flag_type, description))
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to save QA flag for paper {paper_id}: {exc}"
            ) from exc

    def fetch_papers_for_qa(self, limit: int | None = None) -> list[dict]:
        """Return scored papers that have no outstanding QA flag.

        Papers already carrying an unresolved flag are excluded so a failed
        paper is not reprocessed on every run; a human must clear the flag
        first.

        Args:
            limit: Optional maximum number of rows to return.

        Returns:
            A list of dict rows with keys: ``id``, ``title``, ``abstract``,
            ``status``, ``full_text_path``, ``source``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT id, title, abstract, status, full_text_path, source
            FROM papers p
            WHERE p.status = %s
              AND NOT EXISTS (
                  SELECT 1 FROM qa_flags q
                  WHERE q.paper_id = p.id AND q.resolved = FALSE
              )
            ORDER BY
                EXISTS (
                    SELECT 1 FROM dipt_app.selection_decisions h
                    WHERE h.paper_id = p.id AND h.stage = 'human'
                ) DESC,
                id ASC
        """
        params: list = [PaperStatus.SCORED.value]
        if limit is not None:
            sql += " LIMIT %s"
            params.append(limit)

        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(params))
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to fetch papers for QA: {exc}"
            ) from exc

    def list_open_qa_flags(self) -> list[dict]:
        """Return unresolved QA flags joined to their paper title.

        Returns:
            A list of dict rows with keys: ``id``, ``paper_id``, ``title``,
            ``flag_type``, ``description``, ``flagged_at``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT q.id, q.paper_id, p.title, q.flag_type, q.description,
                   q.flagged_at
            FROM qa_flags q
            JOIN papers p ON p.id = q.paper_id
            WHERE q.resolved = FALSE
            ORDER BY q.flagged_at ASC
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(f"Failed to list QA flags: {exc}") from exc

    def resolve_qa_flag(self, flag_id: int) -> None:
        """Mark a single QA flag as resolved.

        Args:
            flag_id: Primary key of the flag row.

        Raises:
            RepositoryError: If the update fails.
        """
        sql = "UPDATE qa_flags SET resolved = TRUE WHERE id = %s"
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (flag_id,))
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to resolve QA flag {flag_id}: {exc}"
            ) from exc

    # ── Dashboard reads ─────────────────────────────────────────────────
    def list_papers_overview(
        self,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        """Return a page of papers with their score and category names.

        Args:
            status: Optional exact status to filter by.
            limit: Maximum rows to return.
            offset: Row offset for pagination.

        Returns:
            A list of dict rows with keys: ``id``, ``title``, ``status``,
            ``source``, ``published_date``, ``relevance_score``,
            ``categories`` (comma-separated names or ``None``).

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT
                p.id, p.title, p.status, p.source, p.published_date,
                s.relevance_score,
                (
                    SELECT string_agg(c.name, ', ' ORDER BY c.name)
                    FROM paper_categories pc
                    JOIN categories c ON c.id = pc.category_id
                    WHERE pc.paper_id = p.id
                ) AS categories
            FROM papers p
            LEFT JOIN scores s ON s.paper_id = p.id
        """
        params: list = []
        if status:
            sql += " WHERE p.status = %s"
            params.append(status)
        sql += " ORDER BY s.relevance_score DESC NULLS LAST, p.id DESC"
        sql += " LIMIT %s OFFSET %s"
        params.extend([limit, offset])

        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, tuple(params))
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to list papers overview: {exc}"
            ) from exc

    def get_paper_detail(self, paper_id: int) -> dict | None:
        """Return a single paper with its categories, summary, and score.

        Args:
            paper_id: The paper to look up.

        Returns:
            A dict with keys: ``id``, ``title``, ``abstract``, ``authors``,
            ``doi``, ``source``, ``status``, ``published_date``, ``pdf_url``,
            ``categories`` (list of ``(name, confidence)`` tuples), ``summary``
            (text or ``None``), ``score`` (float or ``None``), ``rationale``
            (text or ``None``). Returns ``None`` if the paper does not exist.

        Raises:
            RepositoryError: If the query fails.
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT id, title, abstract, authors, doi, source,
                               status, published_date, pdf_url
                        FROM papers WHERE id = %s
                        """,
                        (paper_id,),
                    )
                    row = cur.fetchone()
                    if row is None:
                        return None
                    detail = {
                        "id": row[0],
                        "title": row[1],
                        "abstract": row[2],
                        "authors": row[3] or [],
                        "doi": row[4],
                        "source": row[5],
                        "status": row[6],
                        "published_date": row[7],
                        "pdf_url": row[8],
                    }

                    cur.execute(
                        """
                        SELECT c.name, pc.confidence
                        FROM paper_categories pc
                        JOIN categories c ON c.id = pc.category_id
                        WHERE pc.paper_id = %s
                        ORDER BY pc.confidence DESC
                        """,
                        (paper_id,),
                    )
                    detail["categories"] = [
                        (name, conf) for name, conf in cur.fetchall()
                    ]

                    cur.execute(
                        "SELECT summary_text FROM summaries WHERE paper_id = %s",
                        (paper_id,),
                    )
                    summary_row = cur.fetchone()
                    detail["summary"] = summary_row[0] if summary_row else None

                    cur.execute(
                        """
                        SELECT relevance_score, score_rationale
                        FROM scores WHERE paper_id = %s
                        """,
                        (paper_id,),
                    )
                    score_row = cur.fetchone()
                    detail["score"] = score_row[0] if score_row else None
                    detail["rationale"] = score_row[1] if score_row else None
            return detail
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to load paper detail for {paper_id}: {exc}"
            ) from exc

    def list_approved_papers(self) -> list[dict]:
        """Return every approved paper with everything the public site needs.

        Returns:
            A list of dict rows, one per ``approved`` paper, ordered by score
            then recency, with keys: ``id``, ``title``, ``abstract``,
            ``authors``, ``doi``, ``source``, ``published_date``,
            ``relevance_score``, ``score_rationale``, ``summary``,
            ``categories`` (list of category-name strings).

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT
                p.id, p.title, p.abstract, p.authors, p.doi, p.source,
                p.published_date,
                s.relevance_score, s.score_rationale,
                su.summary_text,
                (
                    SELECT array_agg(c.name ORDER BY pc.confidence DESC)
                    FROM paper_categories pc
                    JOIN categories c ON c.id = pc.category_id
                    WHERE pc.paper_id = p.id
                ) AS categories
            FROM papers p
            LEFT JOIN scores s ON s.paper_id = p.id
            LEFT JOIN summaries su ON su.paper_id = p.id
            WHERE p.status = %s
            ORDER BY s.relevance_score DESC NULLS LAST, p.published_date DESC NULLS LAST,
                     p.id DESC
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (PaperStatus.APPROVED.value,))
                    rows = cur.fetchall()
            return [
                {
                    "id": row[0],
                    "title": row[1],
                    "abstract": row[2] or "",
                    "authors": list(row[3]) if row[3] else [],
                    "doi": row[4],
                    "source": row[5],
                    "published_date": (
                        row[6].isoformat() if row[6] is not None else None
                    ),
                    "relevance_score": row[7],
                    "score_rationale": row[8] or "",
                    "summary": row[9] or "",
                    "categories": list(row[10]) if row[10] else [],
                }
                for row in rows
            ]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to list approved papers: {exc}"
            ) from exc

    def list_published_papers(self) -> list[dict]:
        """Return every summarised paper with everything the public site shows.

        The site used to publish approved papers only. The review asked for
        every paper with its summary and both scores, so this returns each
        paper that has a summary, whatever stage it has reached, and its status
        travels with it: a reader can tell an approved paper from one still
        awaiting QA, and from one QA flagged.

        Excluded and rejected papers are not here; they have no summary and
        are published separately by :meth:`list_excluded_papers`.

        TRL and selection keep their full history, so the most recent of each
        is taken.

        Returns:
            Dict rows ordered by relevance score, then recency.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT
                p.id, p.title, p.abstract, p.authors, p.doi, p.source,
                p.published_date, p.status, p.pdf_url, p.source_id,
                s.relevance_score, s.score_rationale,
                su.summary_text,
                (
                    SELECT array_agg(c.name ORDER BY pc.confidence DESC)
                    FROM paper_categories pc
                    JOIN categories c ON c.id = pc.category_id
                    WHERE pc.paper_id = p.id
                ) AS categories,
                t.trl, t.evidence AS trl_evidence,
                t.confidence AS trl_confidence, t.rubric_version,
                sd.relevance_class, sd.se_extent, sd.se_topics,
                sd.reason AS selection_reason,
                sr.strategy AS summary_strategy, sr.coverage AS summary_coverage,
                (
                    SELECT COUNT(*) FROM qa_flags q
                    WHERE q.paper_id = p.id AND NOT q.resolved
                ) AS open_flags
            FROM papers p
            JOIN summaries su ON su.paper_id = p.id
            LEFT JOIN scores s ON s.paper_id = p.id
            LEFT JOIN LATERAL (
                SELECT trl, evidence, confidence, rubric_version
                FROM dipt_app.trl_assessments
                WHERE paper_id = p.id
                ORDER BY assessed_at DESC LIMIT 1
            ) t ON TRUE
            LEFT JOIN LATERAL (
                SELECT relevance_class, se_extent, se_topics, reason
                FROM dipt_app.selection_decisions
                WHERE paper_id = p.id
                ORDER BY decided_at DESC LIMIT 1
            ) sd ON TRUE
            LEFT JOIN LATERAL (
                SELECT strategy, coverage
                FROM dipt_app.summary_runs
                WHERE paper_id = p.id
                ORDER BY created_at DESC LIMIT 1
            ) sr ON TRUE
            WHERE p.status NOT IN (%s, %s, %s)
            ORDER BY s.relevance_score DESC NULLS LAST,
                     p.published_date DESC NULLS LAST, p.id DESC
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql,
                        (
                            PaperStatus.EXCLUDED.value,
                            PaperStatus.REJECTED.value,
                            PaperStatus.DUPLICATE.value,
                        ),
                    )
                    columns = [desc[0] for desc in cur.description]
                    rows = [
                        dict(zip(columns, row, strict=True))
                        for row in cur.fetchall()
                    ]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to list published papers: {exc}"
            ) from exc

        for row in rows:
            row["abstract"] = row["abstract"] or ""
            row["authors"] = list(row["authors"]) if row["authors"] else []
            row["categories"] = list(row["categories"]) if row["categories"] else []
            row["se_topics"] = list(row["se_topics"]) if row["se_topics"] else []
            row["summary"] = row.pop("summary_text") or ""
            row["score_rationale"] = row["score_rationale"] or ""
            if row["published_date"] is not None:
                row["published_date"] = row["published_date"].isoformat()
        return rows

    def list_excluded_papers(self) -> list[dict]:
        """Return every excluded paper with the reason it was excluded.

        Published so a reader can judge the selection itself, not only its
        output: the review asked to see what was left out and why.

        Returns:
            Dict rows, most recently judged first.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT p.id, p.title, p.abstract, p.authors, p.source,
                   p.published_date, p.source_id,
                   sd.relevance_class, sd.se_extent, sd.se_topics,
                   sd.reason, sd.confidence, sd.model, sd.decided_at
            FROM papers p
            JOIN LATERAL (
                SELECT relevance_class, se_extent, se_topics, reason,
                       confidence, model, decided_at
                FROM dipt_app.selection_decisions
                WHERE paper_id = p.id
                ORDER BY decided_at DESC LIMIT 1
            ) sd ON TRUE
            WHERE p.status = %s
            ORDER BY sd.decided_at DESC, p.id DESC
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (PaperStatus.EXCLUDED.value,))
                    columns = [desc[0] for desc in cur.description]
                    rows = [
                        dict(zip(columns, row, strict=True))
                        for row in cur.fetchall()
                    ]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to list excluded papers: {exc}"
            ) from exc

        for row in rows:
            row["abstract"] = row["abstract"] or ""
            row["authors"] = list(row["authors"]) if row["authors"] else []
            row["se_topics"] = list(row["se_topics"]) if row["se_topics"] else []
            if row["published_date"] is not None:
                row["published_date"] = row["published_date"].isoformat()
            if row["decided_at"] is not None:
                row["decided_at"] = row["decided_at"].isoformat()
        return rows

    # ── Category administration ─────────────────────────────────────────
    def list_all_categories(self) -> list[dict]:
        """Return every category, active or not, with its paper count.

        Returns:
            A list of dict rows with keys: ``id``, ``name``, ``description``,
            ``is_active``, ``paper_count``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT c.id, c.name, COALESCE(c.description, '') AS description,
                   c.is_active,
                   (SELECT COUNT(*) FROM paper_categories pc
                    WHERE pc.category_id = c.id) AS paper_count
            FROM categories c
            ORDER BY c.id ASC
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to list all categories: {exc}"
            ) from exc

    def add_category(self, name: str, description: str = "") -> int:
        """Insert a new category.

        Args:
            name: Unique category name.
            description: Optional description used in LLM prompts.

        Returns:
            The new category's primary key.

        Raises:
            RepositoryError: If the insert fails (including a duplicate name).
        """
        sql = """
            INSERT INTO categories (name, description, is_active)
            VALUES (%s, %s, TRUE)
            RETURNING id
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (name.strip(), description.strip()))
                    return int(cur.fetchone()[0])
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to add category '{name}': {exc}"
            ) from exc

    def update_category(
        self, category_id: int, name: str, description: str
    ) -> None:
        """Update a category's name and description.

        Args:
            category_id: Primary key of the category.
            name: New name.
            description: New description.

        Raises:
            RepositoryError: If the update fails.
        """
        sql = "UPDATE categories SET name = %s, description = %s WHERE id = %s"
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql, (name.strip(), description.strip(), category_id)
                    )
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to update category {category_id}: {exc}"
            ) from exc

    def set_category_active(self, category_id: int, is_active: bool) -> None:
        """Activate or deactivate a category without deleting it.

        Deactivating keeps historical assignments intact but removes the
        category from the list the categorisation agent offers the model.

        Args:
            category_id: Primary key of the category.
            is_active: New active flag.

        Raises:
            RepositoryError: If the update fails.
        """
        sql = "UPDATE categories SET is_active = %s WHERE id = %s"
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (is_active, category_id))
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to set category {category_id} active={is_active}: {exc}"
            ) from exc

    # ── Fetch log (scheduler support table) ────────────────────────────
    _SUPPORT_TABLES: Sequence[str] = ("fetch_log",)

    def support_tables_present(self) -> bool:
        """Return whether the ``fetch_log`` scheduler table exists.

        Returns:
            ``True`` if ``fetch_log`` is present.

        Raises:
            RepositoryError: If the catalogue query fails.
        """
        sql = """
            SELECT COUNT(*) FROM unnest(%s::text[]) AS t(name)
            WHERE to_regclass(t.name) IS NOT NULL
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (list(self._SUPPORT_TABLES),))
                    return cur.fetchone()[0] == len(self._SUPPORT_TABLES)
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to check for support tables: {exc}"
            ) from exc

    def ensure_support_tables(self) -> bool:
        """Ensure the ``fetch_log`` scheduler table exists.

        ``fetch_log`` holds one row per pipeline run so the scheduler can fetch
        only papers newer than the last successful run. It lives in schema
        ``dipt_app`` and is created by
        ``migrations/002_dipt_app_schema.sql``, which the application role can
        apply itself.

        This only reports presence. It deliberately issues no DDL: schema
        changes belong in a migration that can be reviewed, not in a start-up
        side effect. A missing table is not fatal either, it just costs
        incremental fetch and run history.

        (Agent prompt overrides do **not** need this table - they live in
        ``config/agent_prompts/`` via :mod:`dipt.prompt_store`.)

        Returns:
            ``True`` if the table is present, ``False`` otherwise.
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT COUNT(*) FROM unnest(%s::text[]) AS t(name)
                        WHERE to_regclass(t.name) IS NOT NULL
                        """,
                        (list(self._SUPPORT_TABLES),),
                    )
                    if cur.fetchone()[0] == len(self._SUPPORT_TABLES):
                        return True
            logger.warning(
                "fetch_log is missing. Apply "
                "migrations/002_dipt_app_schema.sql to enable incremental "
                "fetch and run history."
            )
            return False
        except psycopg2.Error as exc:
            logger.warning("Could not check for the fetch_log table: %s", exc)
            return False

    # ── Fetch log (scheduler) ──────────────────────────────────────────
    def get_last_successful_fetch(self):
        """Return the ``started_at`` of the most recent successful fetch run.

        Returns:
            A ``datetime`` for the last successful run, or ``None`` if no run
            has succeeded yet.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT started_at FROM fetch_log
            WHERE status = 'success'
            ORDER BY started_at DESC
            LIMIT 1
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    row = cur.fetchone()
            return row[0] if row else None
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to read last fetch run: {exc}"
            ) from exc

    def start_fetch_run(self, started_at) -> int:
        """Record the start of a pipeline run.

        Args:
            started_at: When the run began.

        Returns:
            The new ``fetch_log`` row id, to be passed to
            :meth:`finish_fetch_run`.

        Raises:
            RepositoryError: If the insert fails.
        """
        sql = """
            INSERT INTO fetch_log (started_at, status)
            VALUES (%s, 'running')
            RETURNING id
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (started_at,))
                    return int(cur.fetchone()[0])
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to record fetch-run start: {exc}"
            ) from exc

    def finish_fetch_run(
        self, run_id: int, finished_at, papers_saved: int, status: str
    ) -> None:
        """Record the outcome of a pipeline run.

        Args:
            run_id: Id returned by :meth:`start_fetch_run`.
            finished_at: When the run ended.
            papers_saved: Number of new papers the fetch stage saved.
            status: ``"success"`` or ``"failed"``.

        Raises:
            RepositoryError: If the update fails.
        """
        sql = """
            UPDATE fetch_log
            SET finished_at = %s, papers_saved = %s, status = %s
            WHERE id = %s
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        sql, (finished_at, papers_saved, status, run_id)
                    )
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to record fetch-run finish: {exc}"
            ) from exc

    def recent_fetch_runs(self, limit: int = 20) -> list[dict]:
        """Return recent pipeline runs, newest first.

        Args:
            limit: Maximum rows to return.

        Returns:
            A list of dict rows with keys: ``id``, ``started_at``,
            ``finished_at``, ``papers_saved``, ``status``.

        Raises:
            RepositoryError: If the query fails.
        """
        sql = """
            SELECT id, started_at, finished_at, papers_saved, status
            FROM fetch_log
            ORDER BY started_at DESC
            LIMIT %s
        """
        try:
            with self._pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (limit,))
                    columns = [desc[0] for desc in cur.description]
                    rows = cur.fetchall()
            return [dict(zip(columns, row, strict=True)) for row in rows]
        except psycopg2.Error as exc:
            raise RepositoryError(
                f"Failed to list fetch runs: {exc}"
            ) from exc

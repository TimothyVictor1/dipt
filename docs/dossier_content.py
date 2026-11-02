"""Content for the DIPT technical dossier.

A flat list of blocks consumed by ``build_dossier.py``. Block forms:

    ("h1", text) ("h2", text) ("h3", text) ("p", html) ("caption", html)
    ("ul", [html, ...]) ("ol", [html, ...]) ("code", text)
    ("table", [[header...], [row...], ...], [col weights])
    ("callout", label, [html, ...], "note"|"warn"|"good")
    ("q", number, question, [answer paragraphs])
    ("spacer", points)

Paragraph text may use ReportLab inline markup: <b>, <i>, <font>, <br/>.
"""

from __future__ import annotations

DOC_TITLE = "DIPT Technical Dossier"
DOC_SUBTITLE = (
    "Automated Software Engineering research monitoring at SERL Sweden.<br/>"
    "The problem, the brief, the implementation in full, the evidence behind "
    "every technical decision, and the defence.<br/><br/>"
    "Timothy Victor Rachuri &nbsp;|&nbsp; Blekinge Institute of Technology"
)

BLOCKS: list = []
B = BLOCKS.append

# =====================================================================
# FRONT MATTER
# =====================================================================
B(("h1", "Contents"))
B(("p",
   "This dossier is written to be read end to end, and also to be searched during "
   "questioning. Part I states the problem and the brief. Part II describes the "
   "system as built, down to individual modules and prompts. Part III presents the "
   "measurements that justify every model decision. Part IV is the defect record, "
   "the limitations, and forty anticipated questions with answers."))

B(("table", [
    ["Part", "Chapter", "Subject"],
    ["I",  "1",  "The problem: why literature monitoring fails at volume"],
    ["",   "2",  "The brief: nine requirements from Professor Gorschek"],
    ["",   "3",  "Solution overview and the lifecycle model"],
    ["II", "4",  "Stage-by-stage walkthrough of a paper's journey"],
    ["",   "5",  "Module reference: every file, what it does and why"],
    ["",   "6",  "The prompts, in full, with commentary"],
    ["",   "7",  "Data model, constraints and corpus state"],
    ["",   "8",  "Operations: dashboard, background runs, scheduler"],
    ["",   "9",  "The public site and the operator-mode boundary"],
    ["III","10", "Hardware and the memory-bandwidth law"],
    ["",   "11", "Model evaluation: eight models, seven vendors"],
    ["",   "12", "Final stage assignment and its justification"],
    ["IV", "13", "Defect catalogue: thirteen faults, root causes and fixes"],
    ["",   "14", "Testing strategy and coverage"],
    ["",   "15", "Limitations and threats to validity"],
    ["",   "16", "Forty questions"],
    ["",   "17", "Appendices: inventory, commands, configuration, glossary"],
], [1, 1.1, 9]))

B(("callout", "How to read the evidence in this document", [
    "Every performance figure was measured on the machine described in Chapter 10. "
    "No number is quoted from a published benchmark or a vendor claim.",
    "Where a conclusion was later overturned by a better measurement, the correction "
    "is recorded rather than the original. Three such corrections appear in Chapter 11 "
    "and are marked.",
    "Quality comparisons rest on three to six papers per model. They are sufficient to "
    "establish reliability and latency, and are explicitly <b>not</b> sufficient to "
    "support a claim that one model summarises better than another. That distinction is "
    "maintained throughout.",
], "note"))

# =====================================================================
# CHAPTER 1 - THE PROBLEM
# =====================================================================
B(("h1", "1 &nbsp; The problem"))

B(("h2", "1.1 &nbsp; Volume has outrun attention"))
B(("p",
   "Software Engineering research is published faster than any individual can read it. "
   "The arXiv <font face='Courier'>cs.SE</font> category alone receives several hundred "
   "new preprints every month, and that is only the preprint channel: OpenAlex indexes "
   "the peer-reviewed literature on top of it, across journals and the major conferences "
   "(ICSE, FSE, ASE, ISSTA, MSR, EMSE and others). A researcher who wants to remain "
   "current in their own field faces a stream that is structurally impossible to consume."))
B(("p",
   "The usual coping strategy is to skim titles and abstracts. This is a poor strategy, "
   "and it is poor for a specific and under-appreciated reason: <b>an abstract states "
   "intent, not outcome</b>. It is written before the results are fully known, it is "
   "optimised to attract readers, and it systematically omits the negative results, the "
   "threats to validity, and the magnitude of effects. The information that determines "
   "whether a paper matters in practice - what was actually found, how large the effect "
   "was, under what conditions it held - lives in the results and discussion sections, "
   "which a skim never reaches."))

B(("h2", "1.2 &nbsp; Relevance is not the same thing as quality"))
B(("p",
   "The second difficulty is that the question a practising researcher asks is not the "
   "question the literature is organised to answer. Venue prestige, citation count and "
   "h-index all measure <i>academic</i> impact. None of them measures whether a finding "
   "could change how an industrial team builds, tests or maintains software within the "
   "next two to three years."))
B(("p",
   "These two axes genuinely diverge. A technically excellent paper advancing formal "
   "verification may have no realistic path to industrial adoption for a decade. A "
   "modest empirical study of code-review latency may change a team's process next "
   "quarter. A tool that sorts by citations will rank the first above the second, and "
   "for an industry-facing research group that ordering is actively unhelpful."))
B(("p",
   "This matters particularly at SERL, where industry-academia collaboration and "
   "technology transfer are central concerns rather than peripheral ones. The research "
   "group's value to its industrial partners depends on identifying work that is "
   "<i>transferable</i>, which is a judgement no bibliometric proxy makes."))

B(("h2", "1.3 &nbsp; Why existing tools do not answer this"))
B(("table", [
    ["Tool class", "What it optimises for", "Why it does not solve this"],
    ["Keyword alerts (arXiv, Google Scholar)",
     "Lexical match on a saved query",
     "No reading, no judgement. Returns everything matching a term, including work "
     "whose findings are irrelevant. Recall is high, precision is poor, and the "
     "filtering burden stays with the reader."],
    ["Recommender feeds (Semantic Scholar, Connected Papers)",
     "Topical and citation-graph similarity to papers you already read",
     "Optimises for similarity, which entrenches an existing reading pattern. Cannot "
     "answer 'is this worth my engineering leadership's time', because that is not a "
     "similarity question."],
    ["Systematic review tooling (Rayyan, Covidence)",
     "Rigorous, auditable screening of a fixed corpus",
     "Designed for a bounded review with human screeners, not a continuous stream. "
     "Correct instrument, wrong cadence."],
    ["General LLM assistants",
     "Answering a question about a document you supply",
     "Requires the researcher to already have selected the paper, which is the step "
     "that is actually expensive. Also sends the document to a third party."],
], [2.2, 3, 5.5]))

B(("h2", "1.4 &nbsp; Confidentiality, cost and reproducibility"))
B(("p",
   "A research group's reading list is not neutral information. It reveals what the "
   "group is working on, which proposals it is preparing, and which industrial problems "
   "its partners have brought to it. Routing every paper through a commercial API "
   "exposes that signal to a third party, and does so continuously."))
B(("ul", [
    "<b>Confidentiality.</b> Sending the full text of papers, together with the pattern "
    "of which papers are examined, to an external service is a disclosure the group has "
    "not consented to and cannot audit.",
    "<b>Cost.</b> A per-token model makes reprocessing expensive. If a stage is improved "
    "- a better prompt, a better model, a wider excerpt - the correct response is to "
    "re-run the whole corpus. Under a metered API that decision becomes a budget "
    "question rather than a quality question.",
    "<b>Reproducibility.</b> Commercial model endpoints are versioned opaquely and "
    "deprecated on the vendor's schedule. A result produced in March may not be "
    "reproducible in September, and the researcher will not be told. For work that "
    "might be written up, that is disqualifying.",
    "<b>Rate limits.</b> A batch of several hundred papers runs into throughput limits "
    "that have nothing to do with the research and everything to do with the vendor's "
    "capacity planning.",
]))

B(("callout", "The problem in one sentence", [
    "Turn a high-volume stream of Software Engineering literature into a short, ordered, "
    "justified reading list - by actually reading the papers rather than their abstracts - "
    "on hardware the laboratory already owns, with nothing leaving the building.",
], "note"))

B(("h2", "1.5 &nbsp; What the system is, and what it is not"))
B(("p",
   "It is worth stating the scope precisely, because several of the questions in "
   "Chapter 16 turn on it. DIPT is a <b>triage instrument</b>. Its output is a ranked, "
   "annotated shortlist intended for an expert reader who will then read the papers "
   "themselves. It is explicitly not a replacement for reading, not a systematic "
   "literature review tool, and not a measurement instrument for research quality."))
B(("table", [
    ["DIPT is", "DIPT is not"],
    ["A continuous monitor over a defined source set",
     "A systematic literature review, which requires exhaustive search and documented "
     "inclusion criteria applied by humans"],
    ["A triage signal that orders a reading list",
     "A measurement of research quality or scientific merit"],
    ["A reader of full text, where full text is obtainable",
     "A guarantee that every relevant paper is captured; the gate trades recall for "
     "precision and preprints are not peer reviewed"],
    ["Fully local, auditable and reproducible given the same model and seed",
     "Validated against expert judgement; that work is outstanding and is stated as "
     "such throughout"],
], [1, 1]))

# =====================================================================
# CHAPTER 2 - THE BRIEF
# =====================================================================
B(("h1", "2 &nbsp; The brief"))
B(("p",
   "The requirements below were set by Professor Tony Gorschek. They are reproduced "
   "with the implementation that satisfies each, so that any requirement can be traced "
   "to running code. Where a requirement constrained the design in a way that is not "
   "obvious, that constraint is discussed."))

B(("h2", "R1 &nbsp; Entirely local execution"))
B(("p",
   "<b>Requirement.</b> The system runs on one HP Z2 Mini workstation using local models "
   "served by Ollama. No cloud service, no API key, no per-token cost. No paper text "
   "leaves the machine."))
B(("p",
   "<b>Implementation.</b> Every model call is issued to "
   "<font face='Courier'>http://localhost:11434</font> through a single client class. "
   "The only outbound network traffic in the entire system is paper acquisition: HTTPS "
   "requests to the arXiv OAI-PMH endpoint, the OpenAlex REST API, and publisher sites "
   "for PDF downloads. There is no telemetry and no third-party analytics."))
B(("p",
   "<b>Consequence for the design.</b> This requirement is the origin of most of the "
   "engineering difficulty in the project. It fixes the compute budget at whatever one "
   "workstation can deliver, which turns out to be a memory-bandwidth constraint rather "
   "than a compute constraint (Chapter 10). It is the reason model selection had to be "
   "measured rather than assumed, and the reason a 70-billion-parameter model takes "
   "three minutes per paper rather than three seconds."))

B(("h2", "R2 &nbsp; A pipeline of separate agents, one job each"))
B(("p",
   "<b>Requirement.</b> Fetch, parse, categorise, summarise, score and QA are separate "
   "agents. Each is a small class with a <font face='Courier'>run(limit)</font> method, "
   "holds no global state, and receives its collaborators by dependency injection."))
B(("p",
   "<b>Implementation.</b> Eight agent classes in "
   "<font face='Courier'>dipt/agents/</font>. Every one takes its repository, LLM client "
   "and configuration as constructor arguments. No agent imports a module-level singleton "
   "and none opens its own database connection."))
B(("p",
   "<b>Why this matters more than it appears to.</b> This is the requirement that makes "
   "the system testable. Because an agent's collaborators are arguments, a test can pass "
   "a mock repository and a mock LLM client and exercise the agent's full logic with no "
   "database, no GPU and no network. The suite of 242 tests runs in about 1.5 seconds. "
   "Had the agents constructed their own dependencies, none of that would be possible, "
   "and the project would have no meaningful automated testing at all."))

B(("h2", "R3 &nbsp; The QA agent must have both modes"))
B(("p",
   "<b>Requirement.</b> On detecting a defect the QA agent must first <i>auto-fix</i> - "
   "regenerate the affected output and re-check it - and escalate to a human queue only "
   "if the regenerated output still fails. Both paths must work and must be "
   "demonstrable. This was identified as the requirement most often skipped in similar "
   "systems, where the escalation path is implemented and the repair path is not."))
B(("p",
   "<b>Implementation.</b> <font face='Courier'>QAAgent.check_paper()</font> returns one "
   "of three outcomes: <font face='Courier'>passed</font>, "
   "<font face='Courier'>auto_fixed</font>, or <font face='Courier'>flagged</font>. The "
   "auto-fix path calls back into the summariser or the scorer - the same agent objects "
   "the pipeline wired - to regenerate the named artefact, then re-runs the review. Only "
   "a second failure writes a row to <font face='Courier'>qa_flags</font>."))
B(("p",
   "<b>Demonstrability.</b> <font face='Courier'>scripts/qa_demo.py</font> exists for "
   "this requirement alone. <font face='Courier'>--autofix &lt;id&gt;</font> drives the "
   "repair path on a real paper. <font face='Courier'>--escalate &lt;id&gt;</font> "
   "injects a deliberately failing summariser subclass so the escalation path executes "
   "end to end and writes a real flag. Both can be run in front of an audience."))

B(("h2", "R4 &nbsp; A fixed four-part summary"))
B(("p",
   "<b>Requirement.</b> Every paper receives the same four sections - research problem, "
   "methodology, key findings, industrial implications - so that papers can be compared "
   "rather than merely read."))
B(("p",
   "<b>Implementation.</b> The structure is enforced in three places: the prompt names "
   "the four keys explicitly; Ollama JSON mode constrains the response shape; and the "
   "<font face='Courier'>PaperSummary</font> dataclass validates and renders them to a "
   "canonical headed text form for storage. The site export parses that text back into "
   "its four parts for display, which is why the public paper page can lead with the "
   "summary rather than the abstract."))
B(("p",
   "<b>Why a fixed structure.</b> Free-form summaries are not comparable. A reader "
   "scanning twenty of them cannot tell whether the absence of a finding means the paper "
   "had none or the summariser omitted it. A fixed schema makes omission visible, which "
   "is also what allows the QA stage to check for missing sections mechanically."))

B(("h2", "R5 &nbsp; An industrial-relevance score with a written rationale"))
B(("p",
   "<b>Requirement.</b> A reasoning model acts as a 'virtual CTO' and assigns a score "
   "from 1 to 10 plus a rationale written for a technical executive."))
B(("p",
   "<b>Implementation.</b> The scoring prompt casts the model explicitly as the Chief "
   "Technology Officer of a large software company and supplies a five-band rubric with "
   "written anchors. The score is parsed from XML, clamped to the 1-10 range, and stored "
   "with its rationale and the model that produced it. Generation runs at temperature 0 "
   "with a fixed seed so a stored score can be regenerated and checked."))
B(("p",
   "<b>The honest position on this requirement.</b> It is implemented as specified, and "
   "it is the part of the system with the weakest validity evidence. The score is "
   "reliable - five consecutive runs on one paper return an identical value - but it has "
   "not been validated against expert judgement. Chapter 15 treats this as the principal "
   "threat to validity and Chapter 16 answers it directly."))

B(("h2", "R6 &nbsp; An operator dashboard"))
B(("p",
   "<b>Requirement.</b> Run stages, watch logs, browse papers, work the QA queue, edit "
   "agent prompts, manage the category taxonomy. Swap the model used by any stage when a "
   "better one is released, without editing configuration files. Download a model "
   "automatically if it is not present."))
B(("p",
   "<b>Implementation.</b> A six-view Streamlit application. Model and prompt overrides "
   "are file-backed stores rather than database tables, because the application database "
   "role has no <font face='Courier'>CREATE</font> privilege. A model named in the "
   "dashboard that is not installed is downloaded with a live progress bar; the LLM "
   "client also pulls on demand if a call fails because a model is absent."))

B(("h2", "R7 &nbsp; Automated scheduling"))
B(("p",
   "<b>Requirement.</b> The whole chain runs unattended on an interval, fetching only "
   "material that is new since the last successful run."))
B(("p",
   "<b>Implementation.</b> <font face='Courier'>dipt/scheduler.py</font> runs the full "
   "chain and derives its fetch window from the last recorded successful run rather than "
   "a fixed look-back. Two recurrence mechanisms are offered: a dashboard-controlled "
   "daemon for convenience, and OS-level scheduling for reboot-proof operation. The "
   "daemon does not survive a reboot, and that is documented rather than concealed."))

B(("h2", "R8 &nbsp; A public site, and shareable posts"))
B(("p",
   "<b>Requirement.</b> Approved papers are published as a static site. A short "
   "first-person post is drafted for each so the professor can share it with one click. "
   "Critically: a visitor arriving from a shared post must see <b>no</b> posting controls "
   "of any kind. They should land on the paper's summary and be able to browse related "
   "work. The interface should resemble OpenAlex."))
B(("p",
   "<b>Implementation.</b> A Next.js static export. The share panel is gated behind an "
   "operator flag held in browser local storage, which an ordinary visitor never sets - "
   "the component returns null rather than rendering hidden markup. The design is ported "
   "from the real OpenAlex design system: their own token file, their search-results page "
   "template and their entity-detail page template."))
B(("p",
   "<b>Why the gate is a render gate.</b> Hiding controls with CSS would leave them in "
   "the DOM, discoverable by anyone who opens developer tools and misleading about the "
   "system's intent. Returning null means the markup does not exist for a public visitor."))

B(("h2", "R9 &nbsp; House style"))
B(("p",
   "<b>Requirement.</b> Type hints throughout. Google-style docstrings. A custom "
   "exception hierarchy rather than built-in exceptions. No bare "
   "<font face='Courier'>except</font>. Explicit timeouts on every network call. All SQL "
   "confined to the repository layer."))
B(("p",
   "<b>Implementation and enforcement.</b> All of these hold, and since this engagement "
   "they are enforced rather than merely intended: <font face='Courier'>pyproject.toml</font> "
   "configures a ruff gate selecting the rule families that cover them, with documented "
   "per-file exemptions. The gate currently passes clean across 69 modules. Before this "
   "work the project had no lint configuration at all, so the style was a convention "
   "rather than a constraint."))

B(("callout", "One requirement was found to be unimplemented", [
    "R9 requires explicit timeouts on network calls. The LLM client's module docstring "
    "claimed it centralised 'retry logic, timeouts, error translation' - but no timeout "
    "was ever set on the Ollama client, so a wedged model load blocked indefinitely. "
    "This was found during live testing when a run hung for eighteen minutes with no log "
    "output. It is defect D5 in Chapter 13.",
], "warn"))

# =====================================================================
# CHAPTER 3 - SOLUTION OVERVIEW
# =====================================================================
B(("h1", "3 &nbsp; Solution overview"))

B(("h2", "3.1 &nbsp; The lifecycle model"))
B(("p",
   "The system is a seven-stage pipeline. Every paper carries a "
   "<font face='Courier'>status</font> column, and each stage advances that status only "
   "after its output has been durably stored. This single mechanism provides "
   "restartability, idempotence and crash safety without any additional coordination "
   "machinery - no queue, no job table, no distributed lock."))

B(("code",
   "fetch -----> parse -----> categorise -----> summarise -----> score -----> QA -----> approved\n"
   "  |            |                                                           |           |\n"
   "  |            +--> no_pdf                                                 |           +--> promote --> site\n"
   "  |            +--> no_text                                                |\n"
   "  |                                                       auto-fix once ---+\n"
   "  +-- quality gate (fails closed)                                          |\n"
   "                                                                           +--> qa_flags (human queue)"))

B(("table", [
    ["Status", "Meaning", "Set by", "Next stage reads it?"],
    ["`fetched`", "Passed the quality gate, stored, no text yet", "fetch", "parse"],
    ["`parsed`", "PDF downloaded and text extracted above the floor", "parse", "categorise"],
    ["`no_pdf`", "No usable PDF URL, or download failed", "parse", "categorise (abstract only)"],
    ["`no_text`", "PDF downloaded but yielded under 500 characters", "parse", "categorise (abstract only)"],
    ["`categorised`", "One to three taxonomy categories assigned", "categorise", "summarise"],
    ["`summarised`", "Four-part summary stored", "summarise", "score"],
    ["`scored`", "Relevance score and rationale stored", "score", "QA"],
    ["`approved`", "Passed QA, or passed after one auto-fix", "QA", "promote, site export"],
    ["`rejected`", "Reserved; not currently written by any stage", "-", "-"],
], [1.4, 4, 1.3, 2.3]))

B(("h2", "3.2 &nbsp; The four ideas that make it work"))
B(("h3", "Read the paper, not the abstract"))
B(("p",
   "The summariser receives 24,000 characters taken from <b>both ends</b> of the "
   "extracted text. This is the difference between summarising a paper and summarising "
   "its introduction. Before this change the agent took a leading slice and stopped, "
   "which on the live corpus meant it saw 7 to 24 percent of each paper and never "
   "reached a results section - so 'key findings' was being inferred from the framing "
   "rather than read from the evidence. Chapter 13, defect D2."))

B(("h3", "Structure forces comparability"))
B(("p",
   "The same four sections and the same 1-10 scale for every paper mean a reading list "
   "can be ordered and scanned rather than re-read. It also means a missing section is "
   "visible rather than ambiguous, which is what makes mechanical QA checks possible."))

B(("h3", "An independent checker"))
B(("p",
   "QA runs a different vendor's model from the summariser, so the checker does not "
   "share the training distribution, tokeniser or failure modes of the thing it checks. "
   "Chapter 12 presents direct evidence that this is not a theoretical concern: the "
   "independent checker found a factual error that the same-family alternative "
   "misdiagnosed."))

B(("h3", "Everything is resumable"))
B(("p",
   "Status is the only coordination mechanism. A run can be killed at any point and the "
   "next one resumes from the last completed stage. Combined with "
   "<font face='Courier'>ON CONFLICT DO NOTHING</font> on insert and unique constraints "
   "on summaries and scores, re-running any stage is safe and non-duplicating."))

B(("h2", "3.3 &nbsp; Two execution modes"))
B(("table", [
    ["Mode", "Behaviour", "When to use"],
    ["`all`",
     "Drains each stage across the whole backlog before the next stage begins. Fetch, "
     "then parse everything, then categorise everything, and so on.",
     "Bulk processing. Fewer model swaps, so less time lost to loading weights, which "
     "matters when a 42 GB model takes 70 seconds to load."],
    ["`stream`",
     "Carries one paper through summarise, score and QA before moving to the next. Fetch, "
     "parse and categorise remain batch stages because they are network-bound or cheap.",
     "Demonstrations and incremental work. Approved papers appear from the first paper "
     "onward rather than only after the last stage completes."],
], [1, 4.5, 4]))


# ---------------------------------------------------------------
# Remaining chapters live in part modules to keep each file small.
# ---------------------------------------------------------------
from dossier_part2 import add as _p2  # noqa: E402
from dossier_part3 import add as _p3  # noqa: E402
from dossier_part4 import add as _p4  # noqa: E402
from dossier_part5 import add as _p5  # noqa: E402
from dossier_part6 import add as _p6  # noqa: E402
from dossier_part7 import add as _p7  # noqa: E402

_p2(B)
_p3(B)
_p5(B)
_p7(B)
_p6(B)
_p4(B)

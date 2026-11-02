"""Dossier part 2: chapters 4-7 (walkthrough, modules, prompts, data model)."""

from __future__ import annotations


def add(B):
    # =================================================================
    # CHAPTER 4 - WALKTHROUGH
    # =================================================================
    B(("h1", "4 &nbsp; Walkthrough: a paper's journey"))
    B(("p",
       "This chapter follows one paper from acquisition to publication, describing what "
       "each stage does, the decisions embedded in it, and the failure modes it guards "
       "against. Module-level detail follows in Chapter 5; this chapter is about behaviour."))

    B(("h2", "4.1 &nbsp; Fetch"))
    B(("p",
       "<b>Modules.</b> <font face='Courier'>fetch_agent.py</font> (147 lines), "
       "<font face='Courier'>quality_gate.py</font> (98), "
       "<font face='Courier'>sources/arxiv.py</font> (219), "
       "<font face='Courier'>sources/openalex.py</font> (201), "
       "<font face='Courier'>sources/base.py</font> (73)."))

    B(("h3", "arXiv via OAI-PMH, not the search API"))
    B(("p",
       "arXiv is harvested through its OAI-PMH endpoint rather than the public search "
       "API. This is deliberate. OAI-PMH is purpose-built for bulk metadata harvesting "
       "and carries far more relaxed rate limits than the search API, which is intended "
       "for interactive use and throttles batch jobs. The "
       "<font face='Courier'>cs:cs:SE</font> set restricts results to Software "
       "Engineering at the source, so the quality gate acts as a second filter rather "
       "than the only one."))
    B(("p",
       "Pagination follows resumption tokens, with three safety properties: a five-second "
       "delay between pages so the harvest is polite; a hard bound of fifty pages so a "
       "malformed or cyclic token cannot loop indefinitely; and deleted-record headers "
       "are honoured, so withdrawn papers are skipped rather than ingested."))

    B(("h3", "OpenAlex via the polite pool"))
    B(("p",
       "OpenAlex is queried through its REST API with a contact email supplied, placing "
       "requests in their 'polite pool' for more consistent latency. Abstracts arrive as "
       "an inverted index - a mapping from word to position list - rather than as text, "
       "so the source reconstructs the abstract by placing each token at its recorded "
       "positions."))

    B(("h3", "The quality gate, and why it fails closed"))
    B(("p",
       "Each candidate's title and abstract go to the quality gate, which answers a "
       "single question with YES or NO. The prompt is deliberately asymmetric: ten "
       "inclusion criteria, eight exclusion criteria, and the closing instruction "
       "<i>Be STRICT. When in doubt, answer NO.</i>"))
    B(("p",
       "The gate <b>fails closed</b>. If the model is unreachable, or returns something "
       "unreadable as a verdict, the paper is rejected rather than admitted. The "
       "alternative would silently fill the corpus with unscreened material during any "
       "outage, and the contamination would be invisible because nothing would appear "
       "broken."))
    B(("callout", "This is the only irreversible stage", [
        "A paper rejected by the gate is never reconsidered. There is no quarantine and "
        "no re-screening pass. Every other stage can be re-run, and a bad summary or "
        "score can be regenerated; a rejected paper simply never enters the corpus.",
        "This asymmetry is why gate behaviour was tested harder than any other stage, and "
        "why a model with poor gate judgement is disqualified outright rather than merely "
        "down-ranked. In Chapter 11 one candidate rejected two of three genuine Software "
        "Engineering papers.",
    ], "warn"))

    B(("h3", "Idempotent insertion"))
    B(("p",
       "Papers are inserted with <font face='Courier'>ON CONFLICT (source_id) DO NOTHING "
       "RETURNING id</font>. The <font face='Courier'>RETURNING</font> clause is what "
       "distinguishes a genuine insert from a duplicate: a row comes back only if the "
       "paper was new. Re-running fetch is therefore safe, and the count reported is the "
       "count of genuinely new papers rather than of rows attempted."))

    B(("h2", "4.2 &nbsp; Parse"))
    B(("p", "<b>Module.</b> <font face='Courier'>parser_agent.py</font> (241 lines)."))
    B(("p",
       "The parser downloads the PDF, verifies it, extracts text, and records where that "
       "text was written. It has three possible outcomes and each is a distinct status, "
       "so the reason a paper lacks full text is always recoverable later."))
    B(("table", [
        ["Check", "Threshold", "Rationale"],
        ["PDF URL present", "Non-empty after strip",
         "No URL means nothing to download; marked no_pdf with no network call."],
        ["HTTP response", "200, redirects followed",
         "A 403 from a publisher paywall is common, is recorded rather than retried "
         "indefinitely, and is a legitimate no_pdf outcome."],
        ["Magic bytes", "Starts with `%PDF`",
         "Publishers frequently return an HTML interstitial carrying a PDF content-type. "
         "Checking the first four bytes catches that before PyMuPDF is handed something "
         "it will misparse into plausible-looking noise."],
        ["Extracted length", "At least 500 characters",
         "Catches scanned image-only PDFs, cover-page-only responses and extraction "
         "failures. A paper below the floor is marked no_text rather than summarised "
         "from fragments."],
    ], [1.6, 2.1, 6]))
    B(("p",
       "Extraction uses PyMuPDF. The result is normalised: runs of three or more blank "
       "lines collapse to two, runs of three or more spaces collapse to one. This matters "
       "because the character budget downstream is finite and PDF extraction produces a "
       "great deal of layout whitespace that would otherwise consume it."))
    B(("p",
       "The text is written to a file and the path recorded on the paper row. Later "
       "stages read the file rather than the database, which keeps large text out of the "
       "row and means a summariser can be re-run without re-downloading anything."))

    B(("h2", "4.3 &nbsp; Categorise"))
    B(("p", "<b>Module.</b> <font face='Courier'>categorisation_agent.py</font> (350 lines)."))
    B(("p",
       "The agent loads the 47 active categories with their descriptions, renders them "
       "into the prompt, and asks for between one and three assignments, each with a "
       "confidence between 0 and 1. Input is 12,000 characters of paper text at "
       "<font face='Courier'>num_ctx=8192</font>."))

    B(("h3", "Why the response is parsed with regular expressions"))
    B(("p",
       "The model is asked for XML, and the response is parsed with explicit regular "
       "expressions rather than an XML parser. This looks like a shortcut and is not. "
       "Models frequently emit <i>almost</i>-valid XML: an unescaped ampersand inside a "
       "category name, a stray closing tag, a preamble sentence before the first element, "
       "a trailing code fence. A strict parser rejects the whole response and the paper "
       "fails; a tolerant regular expression extracts the three or four fields that "
       "matter and discards the rest. For a stage whose output is then validated against "
       "a closed vocabulary, tolerance at the parse step costs nothing and buys "
       "robustness."))

    B(("h3", "Three validation layers"))
    B(("ol", [
        "<b>Name matching against the real taxonomy.</b> Returned names are matched "
        "case-insensitively against the 47 loaded categories. Anything unrecognised is "
        "<i>rejected and logged</i>, not silently dropped. This fired during model "
        "evaluation when a candidate invented 'Software Engineering for Robotics "
        "(RoSE)' - a plausible-sounding name that does not exist in the taxonomy.",
        "<b>Confidence floor.</b> Assignments below 0.5 are discarded. A model that is "
        "genuinely unsure about a secondary category should not have that uncertainty "
        "promoted into published data.",
        "<b>Cardinality cap.</b> At most three categories are kept. Without a cap a model "
        "will assign eight, which makes the taxonomy useless for filtering.",
    ]))
    B(("p",
       "Assignments are written with <font face='Courier'>ON CONFLICT (paper_id, "
       "category_id) DO UPDATE SET confidence = EXCLUDED.confidence</font>, so re-running "
       "categorisation updates confidences rather than accumulating duplicate rows."))

    B(("h2", "4.4 &nbsp; Summarise"))
    B(("p",
       "<b>Modules.</b> <font face='Courier'>summarisation_agent.py</font> (290 lines), "
       "<font face='Courier'>text_excerpt.py</font> (73)."))

    B(("h3", "Content selection"))
    B(("p",
       "The agent builds a content block in strict preference order: extracted full text "
       "if a path is recorded and the file exists; otherwise the abstract; otherwise the "
       "title alone. The fallback chain matters because 190 papers currently have no "
       "extracted text, and a summary built from an abstract is materially weaker than "
       "one built from full text. The stored model name and the paper's status together "
       "make it possible to identify which summaries fall in that weaker class."))

    B(("h3", "The excerpt: both ends, not the front"))
    B(("p",
       "Where full text exists, 24,000 characters are taken from <b>both ends</b> of the "
       "document, weighted 42 percent to the opening and 58 percent to the close, joined "
       "by an explicit omission marker so the model is told material is missing rather "
       "than left to infer a non-sequitur."))
    B(("p",
       "The weighting is deliberate. The opening carries the problem statement and the "
       "method; the close carries results, discussion, threats to validity and "
       "conclusions. Two of the four required summary sections - key findings and "
       "industrial implications - are answerable <i>only</i> from closing material. A "
       "leading slice, which is what the agent used before this engagement, could not "
       "answer them from evidence and necessarily inferred them from framing."))

    B(("callout", "Why section headings are not parsed", [
        "The obvious alternative is to locate the Results and Conclusions sections by "
        "heading and extract those. It was considered and rejected.",
        "PDF-extracted text has inconsistent and frequently corrupted headings: "
        "ligatures, hyphenation across line breaks, two-column layouts interleaved, "
        "headings rendered as images, and non-standard section naming across venues. A "
        "heading parser would fail on exactly the papers whose formatting is unusual - "
        "and it would fail <i>silently</i>, returning a plausible excerpt from the wrong "
        "part of the document.",
        "A positional split always works, is trivially auditable, and its failure mode is "
        "uniform across the corpus rather than correlated with formatting. For an "
        "automated stage with no human in the loop, that is the better trade.",
    ], "note"))

    B(("h3", "Generation settings, and why each is explicit"))
    B(("table", [
        ["Setting", "Value", "Reason"],
        ["Excerpt", "24,000 chars",
         "About 6,000 tokens. Large enough to include a results section on a typical "
         "paper; small enough that prompt processing stays tractable at 4.9 tok/s."],
        ["`num_ctx`", "16,384",
         "Must exceed excerpt plus scaffold plus output. Ollama's server default is "
         "smaller, and a prompt that overruns the window is silently truncated <i>from "
         "the front</i> - discarding the very tail the wider excerpt exists to capture."],
        ["Temperature", "0",
         "A summary is a reading of the paper, not a creative act. Determinism is "
         "required for the provenance record to have any value."],
        ["Seed", "20260101",
         "With temperature 0, fixes the sampling path so a stored summary can be "
         "regenerated and compared."],
        ["Output cap", "800 tokens",
         "Four sections of two to three sentences need roughly 350-500 tokens. The cap is "
         "headroom plus a guard against a model that never emits a stop token."],
        ["JSON mode", "on",
         "Constrains the response to a parseable object. The prompt still has to describe "
         "the shape; JSON mode guarantees only syntactic validity."],
    ], [1.5, 1.4, 6.5]))

    B(("h3", "Parsing"))
    B(("p",
       "The response is parsed with <font face='Courier'>json.loads</font> followed by "
       "lenient key extraction: the four expected keys are looked up case-insensitively "
       "and with underscore and space variants, because models occasionally return "
       "'Key Findings' where the prompt asked for 'key_findings'. A response wrapped in a "
       "code fence has the fence stripped first. If parsing fails the paper is left at "
       "its current status and counted as a failure, so a later run retries it."))

    B(("h2", "4.5 &nbsp; Score"))
    B(("p", "<b>Module.</b> <font face='Courier'>scoring_agent.py</font> (299 lines)."))
    B(("p",
       "The scorer reads the <i>stored</i> summary from the database rather than any "
       "in-memory record. This has a specific consequence: the score is always a "
       "judgement about what was actually persisted and published, not about a transient "
       "value that existed only inside one run. The same property holds for QA, and it is "
       "what makes the stored artefacts mutually consistent."))

    B(("h3", "The rubric"))
    B(("p",
       "The prompt casts the model as the Chief Technology Officer of a large software "
       "company and asks one question: could these findings change how real teams build, "
       "test or maintain software in the next two to three years? Five bands carry "
       "written anchors, reproduced in full in Chapter 6."))
    B(("p",
       "Two instructions are countermeasures against a known failure mode. Models asked "
       "to score on a 1-10 scale cluster heavily on the midpoint. The prompt therefore "
       "states that <i>most papers land at 4 to 6 and a 7 or above must be earned</i>, "
       "establishing the midpoint as a real band rather than a refuge; and it requires "
       "the rationale to say <i>why the score is not one point higher and not one point "
       "lower</i>, which forces a commitment a hedged rationale cannot satisfy. Chapter "
       "11 shows these mitigate the clustering without eliminating it."))

    B(("h3", "Parsing, and the reasoning-model guard"))
    B(("p",
       "The response is XML with score and rationale elements. Before parsing, any "
       "<font face='Courier'>&lt;think&gt;...&lt;/think&gt;</font> block is stripped. "
       "This is a guard for reasoning models that inline their reasoning into the response "
       "body rather than returning it in a separate field; without it the score "
       "expression could match a number the model was considering and discarded "
       "mid-reasoning rather than the one it committed to. The parsed score is clamped "
       "to 1-10."))
    B(("p",
       "The output ceiling is 2,500 tokens, deliberately generous because "
       "<font face='Courier'>num_predict</font> is a ceiling rather than a target: a "
       "model that answers in 150 tokens and stops costs nothing extra under a high cap, "
       "whereas a reasoning model that spends budget thinking before answering needs the "
       "room. Lowering this to 800 during this engagement caused a reasoning model to "
       "exhaust its budget mid-reasoning and return no score at all. It was reverted. "
       "See defect D13."))

    B(("h2", "4.6 &nbsp; Quality assurance"))
    B(("p", "<b>Module.</b> <font face='Courier'>qa_agent.py</font> (379 lines)."))
    B(("p",
       "QA selects papers at <font face='Courier'>scored</font> carrying no unresolved "
       "flag, re-reads both the stored summary and the stored score from the database, "
       "and asks for a JSON verdict with three fields: "
       "<font face='Courier'>passed</font>, <font face='Courier'>target</font> (which "
       "artefact to regenerate) and <font face='Courier'>reason</font>."))

    B(("h3", "The failure conditions are mechanical, not aesthetic"))
    B(("p",
       "The prompt lists four conditions under which the review must fail: the summary is "
       "empty, truncated mid-sentence or missing whole sections; the summary contradicts "
       "itself or is clearly not about the title's topic; the score is outside 1-10 or "
       "missing; the rationale is empty or plainly inconsistent with the score. It "
       "explicitly says the reviewer is looking for <i>clear defects, not stylistic "
       "preferences</i>."))
    B(("p",
       "This framing matters. A model asked 'is this a good summary?' produces taste, "
       "which is unfalsifiable and varies between runs. A model asked 'is this empty, "
       "truncated, self-contradictory or out of range?' produces a claim a human can "
       "check in seconds. When the QA stage is wrong you can see that it is wrong - which "
       "is precisely what happened during evaluation and is documented in Chapter 12."))

    B(("h3", "Mode one: auto-fix"))
    B(("p",
       "On a failed verdict the agent calls back into the summariser or the scorer - the "
       "same agent objects the pipeline constructed - to regenerate the named artefact "
       "<i>once</i>, then re-runs the review against the regenerated artefact. If the "
       "re-review passes, the paper advances to <font face='Courier'>approved</font> and "
       "the outcome is recorded as <font face='Courier'>auto_fixed</font> rather than "
       "<font face='Courier'>passed</font>, so the distinction survives into the run "
       "summary and is visible in the dashboard."))

    B(("h3", "Mode two: escalate"))
    B(("p",
       "If the re-review also fails, a row is written to "
       "<font face='Courier'>qa_flags</font> with a machine-readable type - for example "
       "<font face='Courier'>summary_still_failing</font> - and a human-readable "
       "description carrying the reviewer's stated reason. The paper stays at "
       "<font face='Courier'>scored</font>."))
    B(("p",
       "Flagged papers are then <i>excluded from subsequent QA runs</i> by a "
       "<font face='Courier'>NOT EXISTS</font> clause in the selection query. This stops "
       "a persistently failing paper being reprocessed every night, burning model time "
       "and refilling the queue with duplicates of a problem a human has already been "
       "told about."))

    B(("h2", "4.7 &nbsp; Promote"))
    B(("p", "<b>Module.</b> <font face='Courier'>share_agent.py</font> (239 lines)."))
    B(("p",
       "For each approved paper without an existing draft, the agent splits the stored "
       "four-part summary back into its sections and asks for a two-to-four sentence "
       "first-person post. Temperature is 0.6 - the one stage where variation is wanted "
       "rather than suppressed, because twenty-eight posts in an identical register would "
       "read as automated."))
    B(("p",
       "Output is tidied before storage: wrapping quotation marks removed, leading labels "
       "such as 'Post:' or 'LinkedIn:' stripped, internal whitespace collapsed, and the "
       "whole capped at 600 characters. The result is written to "
       "<font face='Courier'>config/share_posts/&lt;paper_id&gt;.txt</font>. Deleting "
       "that file causes the next promote run to regenerate it, which is the intended way "
       "to redraft a post."))

    # =================================================================
    # CHAPTER 5 - MODULE REFERENCE
    # =================================================================
    B(("h1", "5 &nbsp; Module reference"))
    B(("p",
       "Every module in the system, grouped by role, with its size, responsibility and "
       "the decisions embedded in it."))

    B(("table", [
        ["Area", "Files", "Lines", "Contents"],
        ["`dipt/`", "32", "6,067", "pipeline, 8 agents, 2 sources, repository, config, "
         "4 file-backed stores, schemas, logging"],
        ["`dashboard/`", "5", "1,645", "Streamlit UI, background runner, schedule control, "
         "data access helpers"],
        ["`scripts/`", "7", "726", "stage wrappers, scheduler daemon, demo and QA "
         "demonstration tools"],
        ["`tests/`", "25", "3,006", "242 tests, 64 percent statement coverage"],
        ["`website/`", "11 JS", "-", "Next.js static export, OpenAlex-derived design"],
    ], [1.2, 0.8, 0.9, 6]))

    B(("h2", "5.1 &nbsp; Orchestration"))
    B(("h3", "pipeline.py - 516 lines"))
    B(("p",
       "The only module in the system that performs dependency wiring. It constructs the "
       "connection pool, the repository, the LLM client, the sources and every agent, and "
       "exposes a nine-stage command-line interface."))
    B(("p",
       "Because this is the <i>only</i> place wiring happens, every agent remains free of "
       "global state and is therefore testable in isolation. This is not an incidental "
       "property; it is the single architectural decision that makes 242 fast tests "
       "possible."))
    B(("ul", [
        "<b>Per-stage model resolution.</b> One helper returns a dashboard override if "
        "one is set, otherwise the environment default. Every agent construction routes "
        "through it, so a model change is a settings change.",
        "<b>Per-stage prompt resolution.</b> The same pattern for prompt overrides, "
        "falling back to the module-level default built into each agent.",
        "<b>Total-failure detection.</b> A stage that completed nothing and failed "
        "something raises <font face='Courier'>StageFailed</font>, so a run with the "
        "model server down exits non-zero instead of reporting success. Defect D6.",
        "<b>Clean construction failure.</b> Pipeline construction sits inside the "
        "top-level try block, so an unreachable database produces a logged error and "
        "exit code 1 rather than a traceback.",
    ]))

    B(("h3", "scheduler.py - 190 lines"))
    B(("p",
       "Runs the full chain and derives its fetch window from the last recorded "
       "successful run rather than a fixed look-back, so a cycle fetches only genuinely "
       "new material. Records the run in the optional "
       "<font face='Courier'>fetch_log</font> table when it is installed, and refreshes "
       "the static site data at the end of every successful cycle."))

    B(("h2", "5.2 &nbsp; Data access"))
    B(("h3", "database/repository.py - 1,014 lines, 27 methods"))
    B(("p",
       "Every SQL statement in the system lives here. All are parameterised; no business "
       "logic anywhere constructs SQL. The methods group into five families."))
    B(("table", [
        ["Family", "Methods", "Notes"],
        ["Paper writes", "`insert_paper`, `update_status`",
         "Insert is idempotent on source_id. Status update optionally carries the "
         "full-text path in the same statement."],
        ["Paper reads", "`fetch_papers_by_status`, `fetch_papers_for_qa`, `count_by_status`",
         "The QA query excludes papers with unresolved flags via NOT EXISTS. Ordering "
         "prioritises arXiv then OpenAlex, which matters when a limit is applied."],
        ["Artefacts", "`save_summary`, `get_summary`, `save_score`, `get_score`, "
         "`save_category_assignments`",
         "Summaries and scores are unique per paper, so regeneration overwrites rather "
         "than accumulating."],
        ["QA", "`save_qa_flag`, `list_open_qa_flags`, `resolve_qa_flag`",
         "Flags carry a machine type and a human description."],
        ["Dashboard and site", "`list_papers_overview`, `get_paper_detail`, "
         "`list_approved_papers`, `list_all_categories`, `add_category`, "
         "`update_category`, `set_category_active`",
         "Overview aggregates category names with string_agg in a correlated subquery, so "
         "one row comes back per paper rather than one per category."],
    ], [1.3, 3.2, 5]))
    B(("p",
       "A sixth family handles the optional <font face='Courier'>fetch_log</font> table "
       "(<font face='Courier'>support_tables_present</font>, "
       "<font face='Courier'>ensure_support_tables</font>, "
       "<font face='Courier'>start_fetch_run</font>, "
       "<font face='Courier'>finish_fetch_run</font>, "
       "<font face='Courier'>recent_fetch_runs</font>, "
       "<font face='Courier'>get_last_successful_fetch</font>). Because the application "
       "role cannot create tables, callers check presence first and the dashboard shows "
       "an explanatory caption when the table is absent rather than erroring."))

    B(("h3", "database/connection.py - 96 lines"))
    B(("p",
       "A thread-safe pool wrapper exposing one context manager that yields a connection, "
       "commits on clean exit and rolls back on any exception. Centralising this is what "
       "makes transaction handling uniform across 27 repository methods."))
    B(("p",
       "One subtlety: the rollback is itself wrapped. A rollback on an already-broken "
       "connection raises in turn, and letting that escape would replace the real error "
       "with a confusing one. The original exception is always the one that propagates."))

    B(("h2", "5.3 &nbsp; The model boundary"))
    B(("h3", "agents/llm_client.py - 198 lines"))
    B(("p",
       "Every model call in the system goes through one "
       "<font face='Courier'>chat()</font> method, so retries, timeouts, error "
       "translation and on-demand downloads exist once rather than being duplicated "
       "across eight agents."))
    B(("table", [
        ["Parameter", "Default", "Purpose"],
        ["`temperature`", "0.1", "Per-call; agents override explicitly."],
        ["`max_tokens`", "None", "Maps to num_predict. A ceiling, not a target."],
        ["`json_mode`", "False", "Sets format=json. The prompt must still describe shape."],
        ["`think`", "False", "Controls hybrid-reasoning models. See below."],
        ["`num_ctx`", "None", "Context window. Set explicitly by stages sending long "
         "excerpts, because the server default silently truncates from the front."],
        ["`seed`", "None", "With temperature 0, makes a call reproducible."],
    ], [1.3, 1, 5.5]))
    B(("ul", [
        "<b>Retries.</b> Three attempts with exponential backoff of 2 then 4 seconds, on "
        "response errors, key errors and connection errors.",
        "<b>Timeout.</b> A 900-second per-request ceiling. Generous enough for a cold 70B "
        "load, which takes about 70 seconds, while still bounding a genuine hang. Added "
        "after defect D5.",
        "<b>Auto-download.</b> If a call fails with a message indicating the model is not "
        "present, the client pulls it once and retries without counting a failed attempt. "
        "Each model is attempted at most once per client instance.",
        "<b>Empty-content warning.</b> If a model returns empty content but non-empty "
        "reasoning, an explicit warning names the likely cause. Added after a "
        "hybrid-reasoning model returned blank summaries with nothing in the logs to "
        "explain why. See defect D8.",
    ]))

    B(("h2", "5.4 &nbsp; The excerpt builder"))
    B(("h3", "text_excerpt.py - 73 lines"))
    B(("p",
       "Small, and consequential. Two public functions: "
       "<font face='Courier'>head_tail_excerpt(text, budget)</font> returns the whole text "
       "when it fits and otherwise an opening slice plus a closing slice joined by an "
       "omission marker; <font face='Courier'>coverage(length, budget)</font> reports the "
       "fraction of a document a given budget covers, which is how the figures in "
       "Chapter 13 were produced."))
    B(("p",
       "A non-positive budget raises <font face='Courier'>ValueError</font> rather than "
       "silently returning nothing, because a zero budget is a programming error and a "
       "silent empty excerpt would produce confidently hallucinated summaries."))

    B(("h2", "5.5 &nbsp; File-backed stores"))
    B(("p",
       "The application database role has no <font face='Courier'>CREATE</font> privilege "
       "on the public schema. Four categories of state are therefore files rather than "
       "tables. All four validate their keys against an allowlist, so none can be induced "
       "to write outside its own directory."))
    B(("table", [
        ["Store", "Location", "Shape", "Behaviour"],
        ["`prompt_store`", "`config/agent_prompts/<agent>.txt`", "plain text",
         "Six permitted agent keys. Deleting a file reverts that agent to its built-in "
         "default; there is no 'reset' state to corrupt."],
        ["`share_store`", "`config/share_posts/<id>.txt`", "plain text",
         "Paper id coerced to int, so no traversal. Deleting a file causes regeneration "
         "on the next promote run."],
        ["`model_store`", "`config/model_overrides.json`", "JSON object",
         "Six permitted stage keys; tag validated against a regular expression. Written "
         "atomically via temp file and rename."],
        ["`provenance`", "`config/provenance/<stage>.jsonl`", "JSON Lines",
         "Append-only. A re-run keeps the earlier record; a torn final line costs one "
         "record rather than the file."],
    ], [1.3, 2.6, 1.1, 5]))
    B(("callout", "Why the model store is written atomically", [
        "A torn write leaves unparseable JSON. The reader treats unparseable JSON as "
        "'no overrides', which would silently revert every stage to its environment "
        "default - a configuration change nobody requested and nobody would notice until "
        "outputs changed.",
        "Writing to a temporary file and renaming makes the swap all-or-nothing. This was "
        "defect D11.",
    ], "note"))

    B(("h2", "5.6 &nbsp; Sources"))
    B(("p",
       "<font face='Courier'>sources/base.py</font> defines an abstract "
       "<font face='Courier'>PaperSourceFetcher</font> with a single method, "
       "<font face='Courier'>fetch()</font>, yielding normalised records. The fetch agent "
       "depends only on this interface, so adding a source requires no change to the "
       "agent. This is the Dependency Inversion Principle applied where it genuinely "
       "earns its place rather than as ceremony."))
    B(("p",
       "The contract is explicit in the docstring: implementations must not raise on a "
       "single bad record - they log and skip - but may raise a typed "
       "<font face='Courier'>SourceError</font> for whole-source failures such as the API "
       "being unreachable. This distinction is what allows one malformed record in a "
       "thousand-record harvest to be dropped without losing the harvest."))
    B(("p",
       "<font face='Courier'>from_date</font> is computed in UTC rather than local time, "
       "because both upstream APIs filter on UTC dates and a local-time window would "
       "shift by a day for runs near midnight. That was defect D13d."))

    B(("h2", "5.7 &nbsp; Configuration and schemas"))
    B(("h3", "config.py - 175 lines"))
    B(("p",
       "Pydantic settings loaded from <font face='Courier'>.env</font>, with range "
       "validation on the port, pool bounds and fetch window, a cross-field check that "
       "the pool maximum is not below the minimum, and normalisation of the log level."))
    B(("p",
       "The DSN builder quotes and escapes every value per the libpq keyword/value rules. "
       "Without this a password containing a space is rejected outright and one "
       "containing a backslash is silently mis-read as a different password - both of "
       "which surface as baffling authentication failures. Defect D3."))

    B(("h3", "models/schemas.py - 189 lines"))
    B(("p",
       "Dataclasses and enumerations shared across the system: "
       "<font face='Courier'>PaperRecord</font>, <font face='Courier'>PaperStatus</font>, "
       "<font face='Courier'>PaperSource</font>, <font face='Courier'>Category</font>, "
       "<font face='Courier'>CategoryAssignment</font>, "
       "<font face='Courier'>PaperSummary</font>, <font face='Courier'>PaperScore</font>, "
       "<font face='Courier'>QAReview</font>. "
       "<font face='Courier'>PaperSummary.to_text()</font> renders the canonical headed "
       "form that is stored and later re-parsed by the site exporter."))

    B(("h3", "exceptions.py - 89 lines"))
    B(("p",
       "A typed hierarchy rooted at <font face='Courier'>DIPTError</font>, so a caller can "
       "catch the whole family or one specific failure. Configuration, database "
       "(connection pool, repository), source (request, rate limit, parse), LLM (request, "
       "response, model pull) and parser (PDF download, text extraction) families. This "
       "is what makes the 'no bare except' rule practical: there is always a specific "
       "type to name."))

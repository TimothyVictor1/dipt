"""Dossier part 6: error handling, performance budget, runbook, risk, future work."""

from __future__ import annotations


def add(B):
    # =================================================================
    # ERROR HANDLING
    # =================================================================
    B(("h1", "E &nbsp; Error handling and failure semantics"))
    B(("p",
       "A pipeline that calls language models over a network against external APIs has "
       "many ways to fail. This chapter sets out what the system does in each case, "
       "because 'what happens when it breaks' is a question that separates a prototype "
       "from something an institution can run unattended."))

    B(("h2", "E.1 &nbsp; The exception hierarchy"))
    B(("p",
       "Requirement R9 forbids bare <font face='Courier'>except</font>. That rule is only "
       "practical if there is always a specific type to name, which is why the system "
       "defines its own hierarchy rather than reusing built-ins."))
    B(("code",
       "DIPTError\n"
       "  ConfigurationError            missing or invalid settings\n"
       "  DatabaseError\n"
       "    ConnectionPoolError         pool cannot be created or is exhausted\n"
       "    RepositoryError             a specific query failed\n"
       "  SourceError\n"
       "    SourceRequestError          HTTP failure, carries the source name\n"
       "    SourceRateLimitError        upstream signalled 429\n"
       "    SourceParseError            unparseable payload, carries the source name\n"
       "  LLMError\n"
       "    LLMRequestError             inference failed after all retries\n"
       "    LLMResponseError            response present but unusable\n"
       "    ModelPullError              model cannot be downloaded\n"
       "  ParserError\n"
       "    PDFDownloadError            not retrievable or not a PDF\n"
       "    TextExtractionError         extraction produced nothing usable"))
    B(("p",
       "The practical consequence: a caller can catch <font face='Courier'>DIPTError</font> "
       "to mean 'anything this system raises deliberately', while still being able to "
       "distinguish a rate limit from a parse failure where that matters. Anything not in "
       "this tree is a genuine bug and is allowed to propagate rather than being "
       "swallowed."))

    B(("h2", "E.2 &nbsp; Failure semantics by layer"))
    B(("table", [
        ["Failure", "Behaviour", "Observable as"],
        ["Database unreachable at startup",
         "Pipeline construction raises inside the top-level handler; the error is logged "
         "and the process exits 1 with no traceback.",
         "Exit code 1; a single logged line naming the cause."],
        ["A single query fails mid-run",
         "RepositoryError propagates to the agent, which logs it, counts the paper as "
         "failed, and continues with the next paper.",
         "Failure count in the run summary; the paper stays at its previous status and is "
         "retried next run."],
        ["Model server unreachable",
         "Three retries with 2s then 4s backoff, then LLMRequestError. The agent counts "
         "the paper as failed. If every paper failed and none succeeded, the stage raises "
         "StageFailed.",
         "Exit code 1 for a wholly failed stage; previously this exited 0 and was recorded "
         "as a successful run."],
        ["Model present but hangs",
         "The request is bounded at 900 seconds, after which it raises and is handled as "
         "an ordinary failure.",
         "A logged timeout rather than an indefinitely 'running' job."],
        ["Model not downloaded",
         "The client pulls it once, then retries the call without counting a failed "
         "attempt. One pull attempt per model per client instance.",
         "A log line announcing the fetch; the call then proceeds normally."],
        ["Model returns unparseable output",
         "The agent's parser returns None; the paper is counted as failed and left at its "
         "current status.",
         "Failure count; the paper is retried on the next run."],
        ["Model returns only reasoning, no answer",
         "Content is empty, so parsing fails - but an explicit warning names the likely "
         "cause and reports how many characters of reasoning were returned.",
         "A diagnostic log line instead of a silent empty result."],
        ["Source API unreachable",
         "The source logs a warning and stops yielding. Other sources continue; the fetch "
         "run completes with whatever was gathered.",
         "A warning naming the source and the page number."],
        ["Source returns a malformed record",
         "The record is logged at debug level and skipped. The harvest continues.",
         "No visible failure; the record simply does not appear."],
        ["Source returns hostile XML",
         "A DOCTYPE declaration causes outright refusal before parsing.",
         "SourceParseError naming the refusal reason."],
        ["PDF is a paywall page",
         "The magic-byte check fails; the paper is marked no_pdf.",
         "Status no_pdf, distinguishable from no_text."],
        ["Child run process is killed",
         "No completion sentinel is written. The dashboard observes the pid is gone and "
         "reports the run as died rather than finished.",
         "Status 'died' in the run listing."],
        ["Torn write to a state file",
         "Model overrides are written atomically so a partial file cannot be read. "
         "Provenance is append-only, so a torn final line is skipped and earlier records "
         "survive. Run metadata is validated on read and skipped if incomplete.",
         "No user-visible effect; at most one provenance record lost."],
    ], [2.2, 4.4, 3.2]))

    B(("h2", "E.3 &nbsp; Transaction discipline"))
    B(("p",
       "Every repository method acquires its connection through one context manager that "
       "commits on clean exit and rolls back on any exception. Because all 27 methods use "
       "it, there is no path in the system that writes outside a transaction."))
    B(("p",
       "One subtlety is worth describing because it is easy to get wrong. A rollback "
       "issued on a connection that is already broken - because the server went away "
       "mid-statement - will itself raise. If that second exception is allowed to "
       "propagate it replaces the original, and the operator is shown a confusing error "
       "about rollback rather than the real failure. The rollback is therefore wrapped, "
       "and the original exception is always the one that reaches the caller."))

    # =================================================================
    # PERFORMANCE BUDGET
    # =================================================================
    B(("h1", "P &nbsp; Performance budget"))
    B(("p",
       "What the pipeline costs in wall-clock time under the final model assignment, and "
       "where that time goes. This matters because the constraint on this project is time "
       "rather than money, and because a reviewer will ask whether it scales."))

    B(("h2", "P.1 &nbsp; Per-paper cost by stage"))
    B(("table", [
        ["Stage", "Model", "Size", "Measured per paper", "Share"],
        ["quality_gate", "`qwen3.6:35b-a3b`", "22.6 GB", "~2 s", "under 1%"],
        ["parse", "- (network and PyMuPDF)", "-", "~3-8 s", "~2%"],
        ["categorisation", "`qwen3.6:35b-a3b`", "22.6 GB", "~3.6 s", "~1%"],
        ["summarisation", "`llama3.1:70b`", "42.5 GB", "~180 s", "~50%"],
        ["scoring", "`deepseek-r1:70b`", "42.5 GB", "~145 s", "~40%"],
        ["qa", "`gemma3:27b`", "17.4 GB", "~30 s", "~8%"],
        ["promote", "`qwen3.6:35b-a3b`", "22.6 GB", "~6 s", "~2%"],
    ], [1.5, 2.2, 1, 1.8, 1]))
    B(("p",
       "A paper takes roughly <b>six minutes</b> of model time end to end. Summarisation "
       "and scoring together account for about ninety percent of it, which is the direct "
       "consequence of assigning both to dense 42.5 GB models in preference to faster "
       "alternatives."))

    B(("h2", "P.2 &nbsp; Model switching cost"))
    B(("p",
       "The assignment spans four vendors and five distinct models. Ollama keeps a model "
       "resident for thirty minutes after use, but the machine cannot hold two 42.5 GB "
       "models simultaneously alongside their KV caches, so a batch run that moves from "
       "summarisation to scoring must evict and load."))
    B(("table", [
        ["Model", "Size", "Measured cold load"],
        ["`qwen3.6:35b-a3b`", "22.6 GB", "16 s"],
        ["`gemma3:27b`", "17.4 GB", "~15 s"],
        ["`llama3.1:70b`", "42.5 GB", "47 s"],
        ["`deepseek-r1:70b`", "42.5 GB", "~70 s"],
        ["`nemotron` (rejected)", "42.5 GB", "70 s"],
        ["`command-a` (rejected)", "67.1 GB", "never completes"],
    ], [2.2, 1, 2]))
    B(("p",
       "In batch mode each model loads once per stage, so switching costs a few minutes "
       "across an entire run and is negligible. In streaming mode, where each paper passes "
       "through summarise, score and QA in turn, the three models cycle continuously and "
       "loading can exceed the inference time. <b>This is the practical argument for using "
       "batch mode for bulk work and streaming only for demonstrations</b>, and it is a "
       "direct cost of the vendor-diversity decision."))

    B(("h2", "P.3 &nbsp; Throughput at the current corpus size"))
    B(("table", [
        ["Workload", "Papers", "Estimated time"],
        ["Clear the summarise-to-approved backlog", "25", "~2.5 hours"],
        ["Process all currently parsed papers", "490", "~49 hours"],
        ["Re-parse and process the no_pdf residue", "190", "~20 hours plus downloads"],
        ["Re-score the published corpus for comparability", "28", "~70 minutes"],
        ["A typical daily scheduled cycle", "10-30 new", "1-3 hours"],
    ], [3.5, 1, 2]))
    B(("p",
       "The daily cycle is comfortably within an overnight window, which is the operating "
       "mode the scheduler is designed for. The full backlog is a multi-day run, which is "
       "feasible precisely because there is no per-token cost to clearing it."))

    B(("h2", "P.4 &nbsp; Where time could be recovered if needed"))
    B(("ol", [
        "<b>Reassign summarisation to a mixture-of-experts model.</b> Measured at 18 "
        "seconds against 180, this alone would cut per-paper cost by about half. It was "
        "not done because the instruction was to prefer the best-suited model over the "
        "fastest, and the evidence does not establish that the faster model summarises "
        "worse - only that it summarises faster.",
        "<b>Reduce the scoring output ceiling.</b> Tempting and already tried; it broke "
        "the reasoning model. The ceiling is not the cost - the reasoning tokens are, and "
        "they are the point of using a reasoning model.",
        "<b>Run stages in batch rather than streaming.</b> Already the default for "
        "unattended cycles.",
        "<b>Narrow the summarisation excerpt.</b> Would reduce prompt-processing time, at "
        "the cost of the coverage improvement that was the single largest quality fix in "
        "this engagement. Not recommended.",
    ]))

    # =================================================================
    # RUNBOOK
    # =================================================================
    B(("h1", "R &nbsp; Operational runbook"))
    B(("p",
       "Procedures for the situations an operator will actually encounter, written so "
       "that someone who did not build the system can follow them."))

    B(("h2", "R.1 &nbsp; Routine operation"))
    B(("table", [
        ["Task", "Procedure"],
        ["Start the dashboard", "`python -m streamlit run dashboard/app.py`"],
        ["Run one stage", "Dashboard, Run pipeline view. Choose the stage, set a cap, "
         "press Start. The run continues if the browser is closed."],
        ["Run the full chain once", "`python -m dipt.scheduler 25`"],
        ["Enable the daily schedule", "Dashboard, Schedule view. Set the interval and an "
         "optional per-cycle cap, then enable."],
        ["Refresh the public site", "`python -m dipt.site_export`. The scheduler does this "
         "automatically after every successful cycle."],
        ["Work the QA queue", "Dashboard, QA queue view. Each flag shows its type, its "
         "description and the paper. Resolving a flag returns the paper to the QA "
         "selection set."],
    ], [2, 6.5]))

    B(("h2", "R.2 &nbsp; Changing a model"))
    B(("ol", [
        "Dashboard, Settings, Models. Choose the stage and enter the model tag.",
        "If the model is not installed it is downloaded on save, with a progress bar. "
        "Nothing else is required; the next run of that stage uses it.",
        "For a permanent change, also update the default in "
        "<font face='Courier'>.env</font> and <font face='Courier'>config.py</font> so a "
        "clean clone reproduces it. The override store is deliberately gitignored, so an "
        "override alone does not travel with the repository.",
        "<b>If the stage is scoring, re-score the corpus.</b> Scores from different models "
        "are not comparable and should not be mixed in one table. "
        "<font face='Courier'>scripts/rescore.py</font> rewinds approved papers so scoring "
        "and QA re-run.",
    ]))

    B(("h2", "R.3 &nbsp; Diagnosis"))
    B(("table", [
        ["Symptom", "Likely cause", "Action"],
        ["A run sits on 'running' and the log stops growing",
         "A wedged model load. Historically this hung indefinitely; it now times out at "
         "900 seconds.",
         "Check `ollama ps` - if nothing is resident while a run is active, the load has "
         "failed. Restart Ollama, then re-run. The run will fail cleanly rather than "
         "hanging."],
        ["Every paper in a stage fails",
         "Model server down, or the configured model is missing and cannot be pulled.",
         "The stage now exits non-zero. Check the log for the specific error; "
         "`python -m scripts.demo check` verifies both database and Ollama reachability."],
        ["The dashboard shows every model as not installed",
         "An ollama-python version whose list response shape is not recognised.",
         "This was defect D4 and is fixed for three known shapes. If a future client "
         "changes it again, `model_pull._tag_of` is the single function to extend."],
        ["Summaries are thin and generic",
         "The paper has no extracted text, so the abstract was used.",
         "Check the paper's status. 190 papers sit at no_pdf as residue of defect D1; "
         "re-running parse on them now attempts a real download."],
        ["A model returns nothing and the run logs a reasoning warning",
         "A hybrid-reasoning model ignored the suppression flag, or the output ceiling is "
         "too low for it to reach an answer.",
         "Either raise the stage's output ceiling or use a non-reasoning model for that "
         "stage. The warning names both options."],
        ["Pipeline status shows no run history",
         "The optional fetch_log table is not installed.",
         "Apply `migrations/001_support_tables.sql` as the database owner. Everything else "
         "works without it."],
    ], [2.4, 2.8, 4.5]))

    B(("h2", "R.4 &nbsp; Recovery"))
    B(("ul", [
        "<b>A killed run.</b> No action needed. Papers sit at their last completed stage "
        "and the next run resumes from there.",
        "<b>A bad summary or score.</b> Re-run the stage; unique constraints mean "
        "regeneration overwrites rather than duplicating.",
        "<b>A bad share post.</b> Delete "
        "<font face='Courier'>config/share_posts/&lt;id&gt;.txt</font> and re-run promote.",
        "<b>A prompt edit that made things worse.</b> Delete the override file in "
        "<font face='Courier'>config/agent_prompts/</font>; the agent reverts to its "
        "built-in default.",
        "<b>A model override to undo.</b> Dashboard, Settings, Reset to default.",
        "<b>Corrupted state files.</b> All four stores tolerate loss: deleting any of them "
        "costs editable overrides or audit history, never pipeline data, which lives in "
        "PostgreSQL.",
    ]))

    # =================================================================
    # RISK REGISTER
    # =================================================================
    B(("h1", "K &nbsp; Risk register"))
    B(("p",
       "Risks to the system as an operating concern, distinct from the threats to "
       "validity in Chapter 15, which concern the research claims."))
    B(("table", [
        ["Risk", "Likelihood", "Impact", "Mitigation and residual exposure"],
        ["Upstream API changes its response shape",
         "Medium", "High",
         "Sources are isolated behind one interface, so a change touches one module. "
         "Residual: no contract tests against live APIs, so a change is discovered when a "
         "harvest returns nothing."],
        ["Ollama client changes its response shape again",
         "Medium", "Medium",
         "Defect D4 was exactly this. The reader now tolerates three shapes and is pinned "
         "by a parametrised test. Residual: a fourth shape would still break detection, "
         "though now in one known function."],
        ["A model is withdrawn from the Ollama registry",
         "Low", "Medium",
         "Models are already downloaded locally and work offline. Residual: a clean "
         "install on a new machine could not reproduce the exact configuration."],
        ["The single workstation fails",
         "Low", "High",
         "Code and configuration are in version control. Residual: the corpus lives in "
         "one PostgreSQL instance and the extracted text in one directory; neither has a "
         "documented backup procedure. <b>This is the most serious unmitigated "
         "operational risk.</b>"],
        ["Prompt drift through dashboard edits",
         "Medium", "Medium",
         "Every artefact records the fingerprint of the prompt that produced it, so drift "
         "is detectable after the fact. Residual: nothing prevents an edit, and overrides "
         "are gitignored so they are not reviewed."],
        ["Scores become incomparable after a model change",
         "High", "Medium",
         "Model is recorded per score, so mixed provenance is detectable. Residual: "
         "nothing enforces a re-score, and the corpus currently holds scores from one "
         "model while the configuration names another."],
        ["Disk exhaustion from PDFs and model weights",
         "Low", "Medium",
         "195 GB of model weights plus accumulating PDFs. Residual: no retention policy "
         "and no monitoring; 978 GB free at the time of writing."],
        ["The gate silently degrades after a model change",
         "Medium", "High",
         "Gate decisions are irreversible and uncounted, so a degradation would be "
         "invisible. Residual: this is unmitigated, and is the reason gate observability "
         "appears in future work."],
    ], [2.4, 0.9, 0.8, 5.4]))

    # =================================================================
    # FUTURE WORK
    # =================================================================
    B(("h1", "F &nbsp; Future work"))
    B(("p",
       "Ordered by the value each would add to the defensibility of the work, which is "
       "not the same as the order of implementation difficulty."))

    B(("h2", "F.1 &nbsp; Establish validity for the relevance score"))
    B(("p",
       "<b>The single highest-value piece of outstanding work.</b> It converts the score "
       "from a signal into a measurement and closes the largest gap in the project."))
    B(("ol", [
        "Draw a stratified sample of about 40 approved papers spanning the observed score "
        "range.",
        "Have Professor Gorschek score each independently against the same rubric, blind "
        "to the model's score.",
        "Report agreement as Krippendorff's alpha, which handles ordinal data and partial "
        "disagreement properly. Report the confusion structure as well as the headline "
        "figure - systematic optimism or pessimism is more actionable than a single "
        "coefficient.",
        "If agreement is poor, the remedy is the rubric or the input, not the sampler. "
        "Chapter 13 records what happens when randomness is mistaken for discrimination.",
    ]))

    B(("h2", "F.2 &nbsp; Process the backlog"))
    B(("p",
       "490 parsed papers await the LLM stages and 190 sit at no_pdf as residue of defect "
       "D1. Re-running parse on the latter now attempts a real download for the first "
       "time. At roughly six minutes per paper this is a multi-day run, which is feasible "
       "because the only cost is time."))
    B(("p",
       "The published 28 should also be re-scored, because their scores and their "
       "summaries were produced by different model generations and are not internally "
       "comparable."))

    B(("h2", "F.3 &nbsp; Make the quality gate observable"))
    B(("p",
       "The gate discards irreversibly and counts nothing, so its recall cannot be "
       "computed. Recording accept and reject counts, with the title of each rejected "
       "paper, would permit a periodic human audit of a sample of rejections - the only "
       "way to put a number on the recall the gate trades away. The counter can follow the "
       "existing file-store pattern and needs no database privileges."))

    B(("h2", "F.4 &nbsp; Strengthen QA with grounding checks"))
    B(("p",
       "The QA stage currently asks a model whether a summary looks defective. A stronger "
       "check asks whether each claim in the summary is <i>supported by</i> the source "
       "text - an entailment question rather than a plausibility one. That would catch "
       "fabrication, which the present check cannot, and would be far less dependent on "
       "the reviewing model's judgement."))
    B(("p",
       "It should be added alongside the existing check rather than replacing it, because "
       "the two-mode control flow is an explicit requirement and the existing check "
       "catches a different class of defect."))

    B(("h2", "F.5 &nbsp; Extend the model evaluation"))
    B(("p",
       "Three to six papers per model establishes reliability and latency. A proper "
       "evaluation would use a stratified sample of perhaps thirty papers, report "
       "schema-validity rate with confidence intervals, and include inter-model agreement "
       "on scores. The harness built for this engagement already runs trials through the "
       "production agents, so the extension is a matter of sample size rather than new "
       "machinery."))

    B(("h2", "F.6 &nbsp; Operational hardening"))
    B(("ul", [
        "A documented backup and restore procedure for the database and the extracted-text "
        "directory. This is currently the most serious unmitigated operational risk.",
        "A retention policy for downloaded PDFs, which accumulate without bound.",
        "Contract tests against the two source APIs, so a response-shape change is caught "
        "by a test rather than by an empty harvest.",
        "Running the Next.js production build at least once, which requires installing "
        "Node on the build machine.",
    ]))

    B(("callout", "What would make this publishable", [
        "The engineering is sound and the evaluation method is defensible. What stands "
        "between the present state and a paper is <b>F.1</b>: a measured agreement figure "
        "between the model's relevance judgement and an expert's.",
        "With that number - whatever it turns out to be - the work has a result. Without "
        "it, it has a system. The distinction is exactly the one a reviewer will draw, and "
        "it is worth drawing first.",
    ], "note"))

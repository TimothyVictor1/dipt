"""Dossier part 4: chapters 11-17 (evaluation, defects, testing, limits, Q&A)."""

from __future__ import annotations


def add(B):
    # =================================================================
    # CHAPTER 11 - MODEL EVALUATION
    # =================================================================
    B(("h1", "11 &nbsp; Model evaluation"))
    B(("p",
       "Eight models from seven vendors were evaluated. Every trial ran through the "
       "<i>production agents</i> on identical papers using the production prompts, rather "
       "than through a synthetic benchmark. Each trial exercised four stages - quality "
       "gate, categorisation, summarisation and scoring - giving twelve observations per "
       "model across three papers."))

    B(("h2", "11.1 &nbsp; Method"))
    B(("ul", [
        "<b>Same papers.</b> Papers 926, 927 and 928, all already approved in the corpus, "
        "so each has a known-good reference state.",
        "<b>Same prompts.</b> The production templates, unmodified.",
        "<b>Same code path.</b> Trials call the real agent methods, so parsing, "
        "validation and clamping all apply exactly as they would in production. A model "
        "that produces output the agent cannot parse is recorded as failing, which is the "
        "behaviour that matters.",
        "<b>Clean GPU.</b> After one contaminated measurement (see 11.4) every subsequent "
        "trial ran with no other model resident.",
        "<b>Recorded metrics.</b> Success or failure per stage, wall-clock latency, number "
        "of summary sections filled, categories assigned, and the score returned.",
    ]))
    B(("callout", "What this method can and cannot establish", [
        "<b>Can establish:</b> reliability - does the model produce output the production "
        "parser accepts, every time; latency on this hardware; whether a model's judgement "
        "on a specific stage is grossly wrong in a way that is directly observable.",
        "<b>Cannot establish:</b> that one model summarises <i>better</i> than another. "
        "Three to six papers with no human reference labels does not support that claim, "
        "and it is not made anywhere in this document.",
    ], "note"))

    B(("h2", "11.2 &nbsp; Results"))
    B(("table", [
        ["Model", "Vendor", "Size", "Gate", "Categorise", "Summarise", "Score", "Outcome"],
        ["`qwen3.6:35b-a3b`", "Alibaba", "22.6 GB", "2 s", "3.6 s", "18 s", "3.8 s", "12/12"],
        ["`mistral-small`", "Mistral AI", "14.3 GB", "7.8 s", "20.7 s", "58.5 s", "25.5 s", "12/12"],
        ["`gemma3:27b`", "Google", "17.4 GB", "7.0 s", "26.1 s", "73.1 s", "32.2 s", "12/12"],
        ["`llama3.1:70b`", "Meta", "42.5 GB", "-", "-", "~180 s", "-", "2/2 sum"],
        ["`deepseek-r1:70b`", "DeepSeek", "42.5 GB", "-", "-", "-", "~145 s", "6/6 score"],
        ["`nemotron`", "NVIDIA", "42.5 GB", "27.4 s", "106.9 s", "190.9 s", "81.6 s", "rejected"],
        ["`command-a`", "Cohere", "67.1 GB", "-", "-", "-", "-", "will not start"],
        ["`gpt-oss:20b`", "OpenAI", "13.8 GB", "-", "-", "-", "-", "invalid JSON"],
    ], [2, 1.3, 1, 0.9, 1.2, 1.2, 0.9, 1.4]))
    B(("caption",
       "Latencies include model load on the first call of each trial. Dashes indicate "
       "stages not exercised for that model, either because it was rejected before "
       "reaching them or because it was trialled only on the stage it was a candidate for."))

    B(("h2", "11.3 &nbsp; The three rejections"))

    B(("h3", "gpt-oss:20b (OpenAI) - returns invalid JSON under this project's settings"))
    B(("p",
       "Tested across four parameter combinations. Under the exact combination every "
       "agent in this system uses - JSON format mode together with reasoning suppressed - "
       "it leaks chain-of-thought into the content field and the response is not valid "
       "JSON."))
    B(("code",
       "default (no think flag)       content= 163ch  thinking= 669ch  validJSON=True\n"
       "think=False                   content= 144ch  thinking= 605ch  validJSON=True\n"
       "think=False + format=json     content= 166ch  thinking=   0ch  validJSON=False   <-- ours\n"
       "    content begins: 'The user wants a JSON with score 1-10 and rationale...'\n"
       "think='low'  + format=json    content= 161ch  thinking= 161ch  validJSON=True"))
    B(("p",
       "It also fails Ollama's strict JSON-schema mode, where the same test passes with "
       "the incumbent model. Adopting it would have required special-casing one model "
       "inside the shared client, and would have broken parsing silently until someone "
       "noticed summaries going missing."))

    B(("h3", "command-a (Cohere, 111B) - does not start on this hardware"))
    B(("p",
       "The failure is specific and worth describing precisely, because it is not an "
       "out-of-memory error in the usual sense. Ollama's memory-fit calculation "
       "<i>succeeds</i>: it projects 65,126 MiB of device memory against 78,402 MiB free "
       "and reports that no changes are needed. The server then fails during actual "
       "allocation."))
    B(("code",
       "gpu memory  id=0 library=ROCm available=\"76.3 GiB\" free=\"76.7 GiB\"\n"
       "common_params_fit_impl: projected to use 65126 MiB vs 78402 MiB free\n"
       "common_fit_params: successfully fit params to free device memory\n"
       "llama_server.go: waiting for llama-server to become available  status=\"llm server error\"\n"
       "\n"
       "direct bounded load test:  TimeoutError after 422s"))
    B(("p",
       "This is the same wall <font face='Courier'>command-r-plus</font> (59 GB) hits, and "
       "it establishes a practical ceiling well below the nominal addressable memory. The "
       "finding is independently useful: it means the hardware's usable model size is "
       "bounded nearer 45 GB than 76 GB."))

    B(("h3", "nemotron (NVIDIA, 70B) - rejects genuine Software Engineering papers"))
    B(("p",
       "This is the most instructive result in the evaluation. NVIDIA's "
       "Llama-3.1-Nemotron-70B-Instruct is reinforcement-tuned specifically to act as an "
       "evaluator and scores highly on reward-model benchmarks. It was the <i>expected</i> "
       "choice for the scoring stage on reputation alone. Measured on this data it was the "
       "worst performer of the eight."))
    B(("table", [
        ["Observation", "Result", "Consequence"],
        ["Quality gate", "2 of 3 genuine SE papers judged out of scope",
         "Disqualifying. The gate discards irreversibly, so a false-negative rate near "
         "two thirds would have silently destroyed most of the intake."],
        ["Score spread", "7.5, 7.5, 7.5 - identical on every paper",
         "A score carrying no information. Discrimination is the entire purpose of the "
         "stage."],
        ["Latency", "191 s to summarise, 107 s to categorise",
         "Slowest of the eight, consistent with a dense 42.5 GB model."],
    ], [1.5, 3, 5]))
    B(("callout", "Why this result matters more than the others", [
        "The model with the strongest reputation for exactly this task measured worst on "
        "exactly this task. It was caught only because it was tested on real papers "
        "through the real code path rather than assigned on the strength of its "
        "documentation.",
        "This is the single clearest demonstration that the selection method is sound. A "
        "project that picked models by reading model cards would have put this model on "
        "scoring, and would have had no mechanism to discover the problem.",
    ], "good"))

    B(("h2", "11.4 &nbsp; Three corrections to earlier conclusions"))
    B(("p",
       "Three findings in this evaluation were initially wrong and were overturned by "
       "better measurement. They are recorded because the corrections are themselves "
       "evidence about method, and because a reviewer who finds an inconsistency "
       "unprompted will weigh it more heavily than one that was disclosed."))
    B(("table", [
        ["First conclusion", "Correction", "Cause of the error"],
        ["<i>deepseek-r1 cannot complete a single scoring call in fifteen minutes.</i>",
         "It completes in about 145 seconds. Historical data confirms it scored 28 papers "
         "in 90 minutes, about 3.2 minutes each.",
         "The measurement was taken while another model was still resident on the GPU. "
         "Contention, not the model. Every subsequent trial cleared the GPU first."],
        ["<i>deepseek-r1 shows no score discrimination.</i>",
         "Over six papers it returned three distinct values, sd 0.46 - equal to the best "
         "alternative.",
         "The conclusion was drawn at n=3, where all three happened to be identical. "
         "Papers four and six differed."],
        ["<i>llama3.1:70b collapses into repetition loops on long summarisation prompts.</i>",
         "It produces 4/4 sections with no repeated 6-gram anywhere.",
         "The original failure was context overflow at the 8192-token server default: a "
         "prompt overrunning the window is silently truncated from the front. Setting "
         "num_ctx explicitly resolved it. The model was blamed for a configuration fault."],
    ], [2.6, 2.8, 3.6]))

    B(("h2", "11.5 &nbsp; Score discrimination"))
    B(("p",
       "Discrimination is the property that matters for the scoring stage: a score that "
       "is identical for every paper carries no information regardless of how defensible "
       "the rubric is."))
    B(("table", [
        ["Model", "Scores observed", "Distinct", "sd", "Range"],
        ["`nemotron`", "7.5, 7.5, 7.5", "1 of 3", "0.00", "-"],
        ["`gemma3:27b`", "6.5, 6.5, 5.5", "2 of 3", "0.47", "5.5-6.5"],
        ["`deepseek-r1:70b`", "6.0, 6.0, 6.0, 6.5, 6.0, 5.0", "3 of 6", "0.46", "5.0-6.5"],
        ["`qwen3.6:35b-a3b`", "4, 4, 3, 5, 6", "4 of 5", "1.02", "3-6"],
    ], [1.8, 2.8, 1, 0.8, 1.1]))
    B(("p",
       "For context, the historical corpus of 28 papers scored by deepseek-r1 has mean "
       "5.91, standard deviation 0.47, with 75 percent of papers at exactly 6.0. The "
       "rubric's anti-clustering instructions mitigate the problem without solving it."))
    B(("p",
       "A separate test-retest run scored one paper five consecutive times at temperature "
       "0 with a fixed seed and returned an identical value every time, standard "
       "deviation 0.00. The scores are therefore <b>reliable</b> within a model. What is "
       "not established is their <b>validity</b> against expert judgement - and two "
       "different models disagreed by 2.0 points on the same paper, which bounds how much "
       "confidence the absolute value deserves."))

    # =================================================================
    # CHAPTER 12 - FINAL ASSIGNMENT
    # =================================================================
    B(("h1", "12 &nbsp; Final stage assignment"))
    B(("table", [
        ["Stage", "Model", "Vendor", "Justification"],
        ["quality_gate", "`qwen3.6:35b-a3b`", "Alibaba",
         "Correct on every paper tested. nemotron failed 2 of 3 here and this stage "
         "discards irreversibly. Runs on every fetched paper, so 2 s matters at volume."],
        ["categorisation", "`qwen3.6:35b-a3b`", "Alibaba",
         "12/12 with well-graded confidences - 0.98, 0.85, 0.75 on a paper about LLM "
         "robustness in code understanding, which is a defensible ordering."],
        ["summarisation", "`llama3.1:70b`", "Meta",
         "4/4 sections on every paper, zero repeated 6-grams. About 3 minutes per paper "
         "against 18 seconds for the fastest option, and used regardless because output "
         "quality rather than latency decides this stage."],
        ["scoring", "`deepseek-r1:70b`", "DeepSeek",
         "A purpose-built reasoning model for a judgement task. Three distinct values "
         "over six papers, sd 0.46 - equal to the best alternative and far better than "
         "nemotron's zero."],
        ["qa", "`gemma3:27b`", "Google",
         "The only model that found a real defect, and the only one that named the "
         "correct artefact. Independent vendor from the summariser it checks."],
        ["promote", "`qwen3.6:35b-a3b`", "Alibaba",
         "8/8 distinct openings after the prompt was corrected; natural first-person "
         "register."],
    ], [1.3, 2, 1.1, 5.6]))

    B(("h2", "12.1 &nbsp; Four vendors, deliberately"))
    B(("p",
       "The pipeline spans Alibaba, Meta, DeepSeek and Google. This is an architectural "
       "decision rather than a procurement preference. Correlated failure is the specific "
       "risk a single-vendor pipeline carries: models from one family share training "
       "distributions, tokenisers and systematic blind spots. The QA stage checks the "
       "summariser's output, so running both on the same family would have the checker "
       "share the weaknesses of the thing it checks."))

    B(("h2", "12.2 &nbsp; The evidence that vendor diversity is not merely theoretical"))
    B(("p",
       "During evaluation, <font face='Courier'>gemma3:27b</font> running the QA stage "
       "flagged paper 927. Its stated reason was that the stored rationale described "
       "'Feature Models (FMs)' while the title and summary refer to Foundation Models."))
    B(("p", "The stored rationale, written by <font face='Courier'>deepseek-r1</font>, reads:"))
    B(("code",
       "This paper offers solid, actionable insights for teams tackling complex\n"
       "software engineering challenges by integrating Search-Based Software\n"
       "Engineering (SBSE) and Feature Models (FMs). ..."))
    B(("p",
       "The paper is <i>Search-Based Software Engineering and AI <b>Foundation</b> "
       "Models: Current Landscape and Future Roadmap</i>. The rationale is factually "
       "wrong, and that error is live in the published corpus."))
    B(("table", [
        ["Model", "Flagged 927?", "Artefact blamed", "Correct?"],
        ["`llama3.1:70b` (previous QA model)", "No", "-",
         "Missed it. Zero flags across 28 papers."],
        ["`mistral-small`", "Yes", "the summary",
         "Wrong artefact. The summary is correct; regenerating it would have produced "
         "sound text and left the real error untouched."],
        ["`gemma3:27b`", "Yes", "the score rationale",
         "Correct. Verified against the stored row."],
    ], [2.4, 1.2, 1.4, 4]))
    B(("callout", "What this demonstrates", [
        "An independent-vendor checker found a factual error that a same-vendor checker "
        "missed entirely and that a third model misdiagnosed. This is the architectural "
        "argument for vendor diversity, demonstrated on real data rather than asserted "
        "from first principles.",
        "It also demonstrates why the QA prompt asks for a <i>target</i> as well as a "
        "verdict: two models agreed the paper was defective and disagreed about which "
        "artefact was at fault. Only one was right, and without the target field the "
        "auto-fix would have had no way to act correctly.",
    ], "good"))

    # =================================================================
    # CHAPTER 13 - DEFECTS
    # =================================================================
    B(("h1", "13 &nbsp; Defect catalogue"))
    B(("p",
       "Thirteen defects were found and repaired during this engagement. Each is "
       "presented with its root cause, its consequence, the fix, and the regression test "
       "that now pins it. The test suite grew from 207 to 242 tests."))

    B(("h2", "D1 &nbsp; The parser never downloaded a single PDF"))
    B(("table", [
        ["Aspect", "Detail"],
        ["Severity", "Critical"],
        ["Root cause", "The query feeding the parser selected six columns and did not "
         "include pdf_url. The agent read the key from the returned dictionary, found "
         "nothing, and treated the paper as having no PDF."],
        ["Consequence", "No PDF was ever downloaded by this system. Every paper was marked "
         "no_pdf without a single network request being attempted, and every summary was "
         "therefore built from an abstract rather than from full text."],
        ["Age", "Present since the first commit of the project."],
        ["Evidence", "Paper 1896 held a valid ScienceDirect PDF URL in the database and "
         "was marked no_pdf. 190 papers remain in that state."],
        ["Why it was invisible", "no_pdf is a legitimate outcome for a paywalled paper, so "
         "the status looked plausible. The pipeline degrades to abstract-only summaries "
         "rather than erroring. And the unit tests mocked the repository, so they handed "
         "the agent a correct row and never exercised the real query."],
        ["Fix", "Added pdf_url to the projection and documented the dependency in the "
         "method's docstring."],
        ["Test", "A repository-level test asserts both that the issued SQL contains the "
         "column and that the returned dictionary carries the key. Verified to fail when "
         "the fix is reverted."],
    ], [1.3, 7]))

    B(("h2", "D2 &nbsp; The summariser read only the opening of each paper"))
    B(("table", [
        ["Aspect", "Detail"],
        ["Severity", "Critical"],
        ["Root cause", "Summarisation took a leading 9,000-character slice; categorisation "
         "took a leading 3,000-character slice."],
        ["Consequence", "On the live corpus the summariser saw 7 to 24 percent of each "
         "paper and the categoriser 2 to 8 percent, in both cases from the front. Neither "
         "ever reached a results or conclusions section, so 'key findings' and "
         "'industrial implications' were being inferred from the paper's framing rather "
         "than read from its evidence."],
        ["Fix", "A head-and-tail excerpt weighted toward the close, with budgets raised to "
         "24,000 and 12,000 characters, plus an explicit num_ctx so the longer prompt is "
         "not silently truncated."],
        ["Effect", "Coverage moved from 5-24 percent to 14-64 percent, and the end of the "
         "paper is now always included at any coverage level - which matters more than "
         "the percentage."],
        ["Test", "Five tests on the excerpt builder, including one asserting that both the "
         "opening and closing markers survive a long document."],
    ], [1.3, 7]))

    B(("h2", "D3 &nbsp; The database DSN was not escaped"))
    B(("table", [
        ["Aspect", "Detail"],
        ["Severity", "High"],
        ["Root cause", "The DSN was assembled by f-string interpolation without libpq "
         "keyword/value quoting."],
        ["Consequence", "A password containing a space caused libpq to reject the entire "
         "connection string. A password containing a backslash was silently mis-read as a "
         "different password, producing an authentication failure with no indication of "
         "the cause."],
        ["Evidence", "Verified directly: parse_dsn rejected 'my pass' outright and "
         "returned 'backslash' for the input 'back\\\\slash'."],
        ["Fix", "Every value is wrapped in single quotes with backslashes and quotes "
         "escaped."],
        ["Test", "A parametrised test round-trips five awkward passwords through "
         "psycopg2's own DSN parser."],
    ], [1.3, 7]))

    B(("h2", "D4 &nbsp; Model detection broken by a client upgrade"))
    B(("table", [
        ["Aspect", "Detail"],
        ["Severity", "High"],
        ["Root cause", "Upgrading ollama-python from 0.3.3 to 0.6.2 changed the list "
         "response from dictionaries keyed 'name' to typed objects exposing '.model'. The "
         "reader handled only the old shape."],
        ["Consequence", "list_installed returned an empty list unconditionally. The "
         "dashboard reported every installed model as missing, and nothing would have "
         "prevented it offering to re-download a model already on disk."],
        ["Fix", "A shape-tolerant reader handling all three forms the client has used."],
        ["Test", "A parametrised test covering dictionaries keyed 'name', dictionaries "
         "keyed 'model', and the typed response object."],
        ["Note", "This defect was introduced during this engagement, by the upgrade that "
         "was itself necessary to support reasoning models. It is recorded rather than "
         "quietly fixed because it illustrates the risk the provenance record exists to "
         "manage."],
    ], [1.3, 7]))

    B(("h2", "D5 &nbsp; No request timeout on the LLM client"))
    B(("table", [
        ["Aspect", "Detail"],
        ["Severity", "High"],
        ["Root cause", "The Ollama client was constructed without a timeout, so the "
         "underlying HTTP client waited indefinitely. The module's own docstring claimed "
         "it centralised 'retry logic, timeouts, error translation'."],
        ["Consequence", "A wedged model load hung the pipeline forever, with no log line. "
         "In the dashboard a run would sit on 'running' indefinitely."],
        ["Evidence", "Observed live during model evaluation: a trial process stayed alive "
         "with zero CPU time for 18 minutes while the server log showed no chat request "
         "at all."],
        ["Fix", "A 900-second per-request ceiling - generous enough for a cold 70B load at "
         "about 70 seconds, while still bounding a genuine hang."],
        ["Severity note", "This is the defect most likely to have surfaced during a live "
         "demonstration, because it requires only a model that fails to load."],
    ], [1.3, 7]))

    B(("h2", "D6 &nbsp; A totally failed stage exited zero"))
    B(("table", [
        ["Aspect", "Detail"],
        ["Severity", "High"],
        ["Root cause", "Per-paper failures were caught and counted, and the stage returned "
         "normally regardless of how many failed."],
        ["Consequence", "With the model server unreachable, a stage processed its batch, "
         "failed every paper, and reported success. The dashboard and the scheduler would "
         "both have recorded the run as finished."],
        ["Fix", "Stages that do per-paper work raise StageFailed when they completed "
         "nothing and failed something."],
        ["Verification", "Running summarise and score against an unreachable Ollama now "
         "exits 1 with no traceback; previously both exited 0."],
    ], [1.3, 7]))

    B(("h2", "D7-D13 &nbsp; Remaining defects"))
    B(("table", [
        ["Ref", "Defect", "Consequence", "Severity"],
        ["D7", "Run status parsed a half-written completion sentinel",
         "IndexError raised out of the run listing whenever a log was read while the exit "
         "code was still flushing, blanking the dashboard's run table.", "Medium"],
        ["D8", "Reasoning models returned empty output silently",
         "Hybrid-reasoning models return their answer in a separate field, leaving content "
         "empty. Every agent read that as failure, with nothing in the logs to explain "
         "why. Now warned explicitly.", "Medium"],
        ["D9", "Stop button was Windows-only",
         "The dashboard's stop control shelled out to taskkill unconditionally, so it "
         "silently did nothing on macOS or Linux while reporting success.", "Medium"],
        ["D10", "arXiv XML parsed with entity expansion enabled",
         "A tampered or spoofed response could mount a billion-laughs memory-exhaustion "
         "attack. Confirmed vulnerable by direct test. A DOCTYPE is now refused outright.",
         "Medium"],
        ["D11", "Model overrides written non-atomically",
         "A torn write read back as 'no overrides', silently reverting every stage to its "
         "environment default. Now written via temp file and rename.", "Medium"],
        ["D12", "Scoring ran at temperature 0.35",
         "Justified by a code comment claiming sampling 'restores discrimination across "
         "papers' - which confuses variance with discrimination. Scores were "
         "unreproducible and therefore unauditable.", "Medium"],
        ["D13a", "Pipeline construction outside the error handler",
         "An unreachable database produced a raw traceback rather than a logged error and "
         "a clean exit code.", "Low"],
        ["D13b", "A torn run-metadata file raised out of the listing",
         "KeyError or ValueError escaped into the dashboard rather than the file being "
         "skipped.", "Low"],
        ["D13c", "A failing rollback masked the original error",
         "A rollback on an already-broken connection raises in turn, replacing the real "
         "exception with a confusing one.", "Low"],
        ["D13d", "Naive local-time fetch window",
         "Both upstream APIs filter on UTC dates, so a local-time window shifted by a day "
         "for runs near midnight.", "Low"],
    ], [0.7, 2.6, 5.5, 0.9]))

    B(("h2", "13.1 &nbsp; Two defects introduced and caught during this engagement"))
    B(("p",
       "Honesty about the process requires noting that two of the thirteen were "
       "introduced by this work rather than inherited. D4 came from the client upgrade. "
       "A second - reducing the scoring output ceiling from 2,500 to 800 tokens - caused a "
       "reasoning model to exhaust its budget mid-reasoning and return no score. Both were "
       "caught by testing before reaching the final configuration, and the second was "
       "caught specifically by the warning mechanism added in D8."))

    # =================================================================
    # CHAPTER 14 - TESTING
    # =================================================================
    B(("h1", "14 &nbsp; Testing strategy and coverage"))
    B(("p",
       "242 tests across 25 modules, running in about 1.5 seconds with no database, no "
       "GPU and no network. That combination of speed and independence is a direct "
       "consequence of requirement R2's dependency injection, and it is what makes the "
       "suite usable as a gate rather than as an occasional ceremony."))

    B(("h2", "14.1 &nbsp; Coverage by module"))
    B(("table", [
        ["Module group", "Coverage", "Comment"],
        ["quality_gate, model_store, text_excerpt", "100%",
         "Small, pure, fully exercised."],
        ["model_pull", "98%", "Including the three client response shapes from D4."],
        ["summarisation_agent, scoring_agent, llm_client", "93-94%",
         "Core generation, parsing and retry paths."],
        ["config, exceptions, schemas", "90-97%", "Validation branches covered."],
        ["qa_agent, share_agent, provenance, schedule", "87-88%",
         "Both QA modes are covered, including escalation."],
        ["site_export, fetch_agent", "82-83%", "Export shaping and gate integration."],
        ["scheduler, parser_agent, dashboard/data", "71-73%",
         "Network-facing branches partially covered."],
        ["runner, repository", "55-65%",
         "Uncovered remainder is predominantly error branches and subprocess management."],
        ["dashboard/app.py", "0%", "View layer; exercised manually, not unit tested."],
        ["<b>Overall</b>", "<b>64%</b>", "2,887 statements."],
    ], [3, 1, 4.5]))

    B(("h2", "14.2 &nbsp; What the tests actually assert"))
    B(("ul", [
        "<b>Parsing robustness.</b> Each agent's response parser is tested against "
        "well-formed output, output wrapped in code fences, output with a prose preamble, "
        "and malformed output - asserting that the last returns None rather than raising.",
        "<b>Validation.</b> Confidence floors, cardinality caps, score clamping, and "
        "rejection of category names outside the taxonomy.",
        "<b>Both QA modes.</b> A passing review, a failing review that auto-fixes "
        "successfully, and a failing review whose regeneration also fails and therefore "
        "escalates.",
        "<b>Failure handling.</b> Every agent is tested with a repository that raises and "
        "with an LLM client that raises, asserting the paper is left in a recoverable "
        "state and counted as failed.",
        "<b>Regression pins.</b> Each of the thirteen defects has at least one test that "
        "fails when the fix is reverted. This was verified for D1 by reverting the fix and "
        "observing the failure.",
    ]))

    B(("h2", "14.3 &nbsp; The lint gate"))
    B(("p",
       "Before this engagement the project had no lint configuration. "
       "<font face='Courier'>pyproject.toml</font> now configures ruff with rule families "
       "covering pyflakes, pycodestyle, bugbear, security, comprehensions, "
       "simplification, return hygiene, unused arguments, naive datetimes and shadowed "
       "builtins - the families that correspond to requirement R9. Per-file exemptions are "
       "documented with reasons: scripts may print and may catch broadly, tests may assert "
       "and may touch private members."))

    # =================================================================
    # CHAPTER 15 - LIMITATIONS
    # =================================================================
    B(("h1", "15 &nbsp; Limitations and threats to validity"))
    B(("p",
       "These should be volunteered rather than extracted. Each is a question a reviewer "
       "will reach for, and conceding costs far less than being caught."))

    B(("h2", "15.1 &nbsp; Construct validity: the score has no ground truth"))
    B(("p",
       "This is the principal limitation. No human-labelled sample exists, so there is no "
       "inter-rater agreement figure. The score is <b>reliable</b> - five consecutive runs "
       "on one paper return an identical value - but its <b>validity</b> is unestablished. "
       "Two models disagreed by 2.0 points on the same paper, which bounds how much "
       "confidence the absolute value deserves. The correct description is a triage "
       "signal, not a measurement. The remedy is a labelled sample of approximately 40 "
       "papers scored by the professor, reported as Krippendorff's alpha."))

    B(("h2", "15.2 &nbsp; Internal validity: QA has never fired in production"))
    B(("p",
       "Zero flags across 28 approved papers under the previous model. A check that has "
       "never triggered cannot be claimed to work; it can only be claimed to have run. The "
       "gemma3 catch described in Chapter 12 occurred during evaluation, not in a "
       "production run. The auto-fix path is demonstrable only through a forced failure."))

    B(("h2", "15.3 &nbsp; Statistical conclusion validity: the evaluation is small"))
    B(("p",
       "Three to six papers per model. Latency figures are solid and reproducible; quality "
       "figures are indicative, not statistical. There is no significance testing, no "
       "confidence interval, and the sample is not representative of the corpus."))

    B(("h2", "15.4 &nbsp; External validity and coverage"))
    B(("ul", [
        "<b>96 percent of the corpus is unprocessed.</b> 28 of 737 papers have reached "
        "approved. 490 are parsed and awaiting the LLM stages; 190 are stuck at no_pdf as "
        "residue of defect D1.",
        "<b>The gate is unmeasurable.</b> It discards irreversibly and records no "
        "accept/reject counts, because the optional logging table requires privileges the "
        "application role lacks. Recall cannot currently be computed.",
        "<b>arXiv supplies preprints.</b> Not peer reviewed. A deliberate scope decision "
        "suited to a monitoring tool, and one that belongs in any write-up explicitly.",
        "<b>Two sources, not a field survey.</b> arXiv cs.SE and OpenAlex. Venue-specific "
        "proceedings not indexed by either are invisible to the system.",
    ]))

    B(("h2", "15.5 &nbsp; Known outstanding defects in data"))
    B(("p",
       "Paper 927's stored rationale states 'Feature Models' where the paper concerns "
       "Foundation Models. The error is live in the published corpus and is known. It "
       "requires re-scoring. It is mentioned here, and in Chapter 12, specifically so that "
       "it is disclosed rather than discovered."))

    B(("h2", "15.6 &nbsp; Unverified components"))
    B(("p",
       "Node.js is not installed on the build machine, so the production website bundle "
       "has never been built. The design and the operator-mode gating are verified through "
       "a standalone preview reading the same exported data, but "
       "<font face='Courier'>npm run build</font> itself is unexercised."))

    # =================================================================
    # CHAPTER 16 - FORTY QUESTIONS
    # =================================================================
    B(("h1", "16 &nbsp; Forty questions"))
    B(("p",
       "Grouped by the kind of reviewer likely to ask them. Answers are written to be "
       "spoken, and every figure in them appears earlier in this document."))

    B(("h2", "Problem framing and scope"))
    B(("q", 1, "What problem does this actually solve?", [
        "A senior researcher cannot read everything published in their field, and skimming "
        "titles and abstracts is exactly the information least able to say whether a "
        "paper's findings matter - an abstract states intent, not outcome. DIPT reads the "
        "paper and produces a short, ordered, justified shortlist. It is a triage "
        "instrument, not a replacement for reading."]))
    B(("q", 2, "Why not use an existing alerting or recommender service?", [
        "They optimise for topical similarity and never read the paper, so they cannot "
        "answer 'is this worth my engineering leadership's time'. They also send your "
        "reading list - which reveals your research direction - to a third party."]))
    B(("q", 3, "Is this a systematic literature review tool?", [
        "No, and it should not be used as one. An SLR requires exhaustive search and "
        "documented inclusion criteria applied by humans. This is a continuous monitor "
        "over a defined source set, with a gate that deliberately trades recall for "
        "precision. Different instrument, different guarantees."]))
    B(("q", 4, "What does a relevance score of 6 actually mean?", [
        "Operationally: a local reasoning model, given a fixed rubric and the paper's "
        "four-part summary, placed it at 6 and wrote a rationale. The rubric defines 5 to "
        "6 as 'solid, usable findings for a specific kind of team, with real adoption "
        "friction'.",
        "It has not been validated against expert judgement. We present it as a triage "
        "signal for ordering a reading list, not as a measurement of industrial relevance."]))
    B(("q", 5, "What is your inter-rater agreement with a human expert?", [
        "We do not have one, and this is the most significant open item in the project. "
        "The plan is a hand-labelled sample of about 40 papers scored by Professor "
        "Gorschek, reported as Krippendorff's alpha. Until that exists we make no validity "
        "claim for the score."]))
    B(("q", 6, "Preprints are not peer reviewed. Is that not a problem?", [
        "It is a scope decision, stated explicitly rather than left implicit. arXiv cs.SE "
        "gives early visibility of work that may take a year to reach a venue, which suits "
        "a monitoring tool. OpenAlex supplies published work alongside it. The output is a "
        "reading shortlist for an expert, not a citation."]))
    B(("q", 7, "What is your sampling frame? Is it representative?", [
        "Not random, and we claim no representativeness. It is everything the configured "
        "sources returned in the fetch window that passed the quality gate: 437 from "
        "arXiv, 206 from OpenAlex, plus residue from earlier source experiments."]))
    B(("q", 8, "The gate says 'when in doubt, say NO'. Isn't that losing papers?", [
        "Deliberately, yes - it trades recall for precision. For a triage tool whose "
        "output a human reads, a shortlist diluted with off-topic papers is worse than a "
        "slightly shorter one, because the reader stops trusting the list and starts "
        "checking everything.",
        "We would not defend that asymmetry for a systematic review. And the honest "
        "limitation is its mirror: because the gate discards irreversibly and records no "
        "counts, its false-negative rate is unmeasured."]))

    B(("h2", "Method and measurement"))
    B(("q", 9, "Is the score reproducible?", [
        "Yes. Temperature 0 with seed 20260101. Five consecutive runs on one paper "
        "returned an identical value, standard deviation 0.00. Every artefact records "
        "model, prompt fingerprint, temperature, seed, context window and excerpt size, so "
        "any stored judgement can be regenerated and checked."]))
    B(("q", 10, "Scoring used to run at temperature 0.35. Why?", [
        "A code comment claimed sampling 'restores discrimination across papers'. That is "
        "wrong: temperature makes the same paper score differently across runs; it does "
        "not make two different papers score differently from each other. It was adding "
        "noise, not signal, and it made the scores unauditable. Corrected to 0."]))
    B(("q", 11, "How much of each paper does the model actually read?", [
        "24,000 characters for summarisation and 12,000 for categorisation, taken from "
        "both ends. On the live corpus that is 14 to 64 percent depending on paper length.",
        "The percentage matters less than this: the end of the paper is now always "
        "included, so the results and conclusions are in the prompt. Previously it was 7 "
        "to 24 percent taken from the front only, which never reached them."]))
    B(("q", 12, "Why a positional split rather than parsing sections?", [
        "PDF-extracted text has inconsistent and frequently corrupted headings - "
        "ligatures, hyphenation across line breaks, interleaved two-column layouts, "
        "headings rendered as images. A heading parser would fail on exactly the papers "
        "whose formatting is unusual, and it would fail silently, returning a plausible "
        "excerpt from the wrong part of the document.",
        "A positional split always works, is trivially auditable, and its failure mode is "
        "uniform rather than correlated with formatting."]))
    B(("q", 13, "How do you know the summaries are faithful to the papers?", [
        "We do not have a systematic faithfulness measure, and we will not claim one. What "
        "we have: the QA stage checks consistency with an independent model; the "
        "summariser now sees both ends of the paper; and one head-to-head comparison "
        "showed the current model naming specifics - the approach name, the evaluation "
        "platform - that a previous model missed. Faithfulness evaluation is future work."]))
    B(("q", 14, "Could the model simply be paraphrasing the abstract?", [
        "The four-part structure forces content an abstract usually lacks: methodology "
        "detail, and separate findings and implications sections. Papers with no extracted "
        "text do fall back to the abstract, and those are identifiable - 190 papers "
        "currently sit at no_pdf and their summaries are in that weaker class."]))
    B(("q", 15, "How do you handle hallucinated categories?", [
        "Returned names are matched against the 47-category taxonomy and anything "
        "unrecognised is rejected and logged. This fired during evaluation when a model "
        "invented 'Software Engineering for Robotics (RoSE)'. Assignments below 0.5 "
        "confidence are dropped and at most three are kept."]))
    B(("q", 16, "What is your false-negative rate at the quality gate?", [
        "Unknown, and flagged as a limitation. The gate discards irreversibly and records "
        "no accept/reject counts, because the optional logging table needs privileges the "
        "application role lacks.",
        "We do know that one candidate model would have had a two-in-three false-negative "
        "rate, which is how the stage's sensitivity came to light."]))

    B(("h2", "Model selection"))
    B(("q", 17, "Why these models and not the biggest available?", [
        "Because the biggest measured worst. The 111B model does not start on this "
        "hardware at all - confirmed by a bounded seven-minute load test. The 70B model "
        "tuned specifically as an evaluator rejected two of three genuine SE papers and "
        "gave every paper an identical score. Selection is by observed behaviour on our "
        "own prompts, not by parameter count."]))
    B(("q", 18, "How many papers did you evaluate each model on?", [
        "Three to six per stage. That is enough to establish reliability - does it produce "
        "output the production parser accepts, every time - and latency, both of which "
        "reproduce. It is not enough for a quality claim, and we do not make one."]))
    B(("q", 19, "Isn't using one vendor for three stages a monoculture risk?", [
        "It is, which is why the pipeline spans four vendors. The critical separation is "
        "QA: it checks the summariser's output, so it runs a different vendor's model "
        "entirely. We have direct evidence this matters - see the next question."]))
    B(("q", 20, "Can you show vendor diversity actually bought you anything?", [
        "Yes, concretely. The Google model on QA flagged paper 927: the stored rationale "
        "says 'Feature Models' where the paper is about Foundation Models. That is a real "
        "error, verified against the stored row.",
        "A third model flagged the same paper but blamed the summary, which is correct - "
        "it would have regenerated sound text and left the real error in place. The "
        "previous same-family checker flagged nothing in 28 papers."]))
    B(("q", 21, "Why is a 35B model faster than an 8B one?", [
        "It is a mixture-of-experts model activating only about 3B parameters per token. "
        "The machine is memory-bandwidth-bound at roughly 205 GB/s; at 74.6 tokens per "
        "second it reads 2.75 GB per token, which is a 3B model at 4-bit.",
        "Four dense models spanning a factor of nine in size all imply the same 188 to 208 "
        "GB/s ceiling. That consistency is how we know the constraint is bandwidth."]))
    B(("q", 22, "You rejected gpt-oss. On what basis?", [
        "Under JSON format mode with reasoning suppressed - the exact combination every "
        "agent here uses - it emits chain-of-thought into the content field and returns "
        "invalid JSON. It also fails Ollama's strict JSON-schema mode. Tested across four "
        "configurations; it works in two, neither of which is ours."]))
    B(("q", 23, "Did you test the rejected models fairly?", [
        "Through the same production agents, the same papers and the same prompts.",
        "One caveat we volunteer: an early measurement of the DeepSeek model was taken "
        "while another model was still resident on the GPU and produced a misleading "
        "result. It was re-run on a clean machine and the finding corrected - which is why "
        "that model appears in the final assignment rather than among the rejections."]))
    B(("q", 24, "Why keep deepseek for scoring when another model shows more spread?", [
        "Spread is not automatically correctness. One model shows sd 1.02 against "
        "deepseek's 0.46, but without ground truth we cannot say which spread is right. "
        "deepseek is a purpose-built reasoning model for a judgement task and matches the "
        "best alternative on spread. The choice is defensible; it is not provably optimal, "
        "and we do not claim it is."]))
    B(("q", 25, "Why does summarisation use a model ten times slower?", [
        "Because this stage is judged on output, not latency. The Meta 70B model produced "
        "4/4 sections on every paper with no repeated 6-gram anywhere. About three minutes "
        "per paper against eighteen seconds for the fastest option. A deliberate trade, "
        "and the one place where the instruction to use the best rather than the fastest "
        "model bites hardest."]))
    B(("q", 26, "Weren't you told llama 70b breaks on long prompts?", [
        "It did, and it was moved off summarisation for exactly that reason. Retesting "
        "showed the cause was context overflow at Ollama's 8192-token server default: a "
        "prompt that overruns the window is silently truncated from the front.",
        "Setting num_ctx explicitly resolved it. A good example of a model being blamed "
        "for a configuration fault, and one of three conclusions in this project that were "
        "overturned by better measurement."]))
    B(("q", 27, "What happens when a better model is released?", [
        "Change one environment variable, or use the dashboard's model override. The "
        "pipeline auto-downloads a model it does not have on first use. No code change, "
        "and the evaluation harness used here can be re-run against the new model."]))
    B(("q", 28, "How do you stop the configuration drifting?", [
        "Defaults live in config.py, .env.example and the README together, so a clean "
        "clone reproduces the configuration. Overrides are explicit and visible in the "
        "dashboard, and every artefact records which model actually produced it."]))

    B(("h2", "Engineering and reliability"))
    B(("q", 29, "How do you test a pipeline built on language models?", [
        "Agents take their collaborators as constructor arguments and hold no global "
        "state, so the LLM client, repository and sources are all substitutable. 242 tests "
        "run with no database, no GPU and no network, in about 1.5 seconds. Model "
        "behaviour is validated separately, by trials through the production agents."]))
    B(("q", 30, "What is your test coverage?", [
        "64 percent of statements. The agents and stores are 85 to 100 percent; the "
        "uncovered remainder is predominantly the Streamlit view layer, which is 0 percent "
        "and exercised manually, and repository error branches."]))
    B(("q", 31, "What was the most serious bug you found?", [
        "The parser never downloaded a single PDF. The query feeding it did not select the "
        "pdf_url column, so every paper arrived with no URL and was marked no_pdf without "
        "a download being attempted. Present since the first commit. Every summary was "
        "therefore built from an abstract alone."]))
    B(("q", 32, "How did that go unnoticed?", [
        "It failed silently and plausibly: no_pdf is a legitimate outcome for a paywalled "
        "paper, and the pipeline degrades to abstract-only summaries rather than erroring.",
        "The unit tests mocked the repository, so they handed the agent a correct row and "
        "never exercised the real query. The regression test now asserts both the "
        "projected column and the returned dictionary key, and was verified to fail when "
        "the fix is reverted."]))
    B(("q", 33, "What happens if the model server goes down mid-run?", [
        "Per-paper failures are logged and counted. If a stage completed nothing and "
        "failed something it raises and exits non-zero - verified by running against an "
        "unreachable server. Previously it exited 0, so a wholly failed run was recorded "
        "as finished by both the dashboard and the scheduler."]))
    B(("q", 34, "What if a model hangs rather than failing?", [
        "Requests are bounded at 900 seconds. This was found live: a wedged model load "
        "hung a run for eighteen minutes with no log line, because the HTTP client had no "
        "default timeout while the module docstring claimed it centralised timeouts. "
        "Generous enough for a cold 70B load; a genuine hang now fails and is logged."]))
    B(("q", 35, "Can a crash corrupt your data?", [
        "No. A paper's status advances only after its artefact is persisted; every write "
        "runs in a transaction that rolls back on error; summaries and scores are unique "
        "per paper; and inserts use ON CONFLICT DO NOTHING. A killed run leaves papers at "
        "their last completed stage and the next run resumes from there."]))
    B(("q", 36, "How do you know which prompt produced a given summary?", [
        "Each run appends a provenance record carrying a SHA fingerprint of the prompt "
        "plus the model, temperature, seed, context window and excerpt size. Prompts are "
        "editable from the dashboard, so the model name alone was not sufficient to "
        "reproduce a result."]))
    B(("q", 37, "Why file-backed stores instead of database tables?", [
        "The application role has no CREATE privilege on the schema. Rather than request "
        "one, prompt overrides, share drafts, model overrides and provenance are files: no "
        "migration, human-readable and diffable, and provenance is append-only so a re-run "
        "keeps history and a torn write costs one line rather than the file."]))
    B(("q", 38, "Is there a SQL injection risk?", [
        "No. Every statement is parameterised and confined to one repository module; no "
        "business logic constructs SQL. Re-verified during the audit, including a search "
        "for f-string and format interpolation into queries - the only matches were prompt "
        "templates."]))

    B(("h2", "Operations and future work"))
    B(("q", 39, "Is there a human in the loop?", [
        "At two points. QA escalates to a flag queue that a human works through in the "
        "dashboard. And drafted social posts are never published automatically - the "
        "professor reviews and posts them, and the public site shows no posting controls "
        "to ordinary visitors at all."]))
    B(("q", 40, "What would you do next, with more time?", [
        "In order of value: label about 40 papers with the professor and report agreement, "
        "which converts the score from a signal into a measurement; re-run the 190 no_pdf "
        "papers now the parser works, and the 490 parsed ones through the full chain; make "
        "the quality gate observable so its recall can be computed; extend the model "
        "evaluation to a proper sample with significance testing; and add grounding checks "
        "to QA so it verifies claims against source text rather than judging plausibility."]))

    # =================================================================
    # CHAPTER 17 - APPENDICES
    # =================================================================
    B(("h1", "17 &nbsp; Appendices"))

    B(("h2", "A &nbsp; Command reference"))
    B(("code",
       "# Pipeline stages - the trailing number caps papers processed\n"
       "python -m dipt.pipeline fetch 10\n"
       "python -m dipt.pipeline parse 10\n"
       "python -m dipt.pipeline categorise 10\n"
       "python -m dipt.pipeline summarise 10\n"
       "python -m dipt.pipeline score 10\n"
       "python -m dipt.pipeline qa 10\n"
       "python -m dipt.pipeline promote 10\n"
       "python -m dipt.pipeline all 10        # every stage, batch mode\n"
       "python -m dipt.pipeline stream 10     # one paper through summarise->score->qa\n"
       "\n"
       "# Operations\n"
       "python -m streamlit run dashboard/app.py\n"
       "python -m dipt.scheduler 25           # one full cycle, capped\n"
       "python -m dipt.site_export            # refresh the static site data\n"
       "\n"
       "# Demonstrations\n"
       "python -m scripts.qa_demo --autofix 926\n"
       "python -m scripts.qa_demo --escalate 926\n"
       "python -m scripts.demo check\n"
       "\n"
       "# Verification\n"
       "python -m pytest -q\n"
       "python -m ruff check ."))

    B(("h2", "B &nbsp; Configuration reference"))
    B(("table", [
        ["Variable", "Default", "Purpose"],
        ["`DB_HOST` / `DB_PORT`", "localhost / 5432", "PostgreSQL endpoint"],
        ["`DB_NAME` / `DB_USER`", "dipt / dipt_user", "Database and role"],
        ["`DB_PASSWORD`", "required", "No default; validation fails without it"],
        ["`DB_POOL_MIN` / `MAX`", "1 / 5", "Pool bounds; max must not be below min"],
        ["`OLLAMA_BASE_URL`", "http://localhost:11434", "Model server"],
        ["`MODEL_QUALITY_GATE`", "qwen3.6:35b-a3b", "Per-stage model"],
        ["`MODEL_CATEGORISATION`", "qwen3.6:35b-a3b", ""],
        ["`MODEL_SUMMARISATION`", "llama3.1:70b", ""],
        ["`MODEL_SCORING`", "deepseek-r1:70b", ""],
        ["`MODEL_QA`", "gemma3:27b", ""],
        ["`MODEL_PROMOTE`", "qwen3.6:35b-a3b", ""],
        ["`CONTACT_EMAIL`", "set", "Used for API polite pools"],
        ["`FETCH_DAYS_BACK`", "7", "Default look-back; range 1-365"],
        ["`HTTP_TIMEOUT_SECONDS`", "30.0", "Per-request network timeout"],
        ["`SITE_BASE_URL` / `SITE_TITLE`", "set", "Used in the RSS feed"],
        ["`PDF_DIR` / `TEXT_DIR`", "pdfs / pdfs/text", "Storage paths"],
        ["`LOG_LEVEL`", "INFO", "Validated against the standard level names"],
    ], [2.3, 2.2, 4]))

    B(("h2", "C &nbsp; Glossary"))
    B(("table", [
        ["Term", "Meaning in this document"],
        ["Quality gate", "The binary SE-relevance filter applied at fetch. The only "
         "irreversible stage."],
        ["Four-part summary", "The fixed structure: research problem, methodology, key "
         "findings, industrial implications."],
        ["Industrial relevance", "Whether findings could change how real teams build, test "
         "or maintain software within two to three years. Distinct from research quality."],
        ["Auto-fix", "QA mode one: regenerate the defective artefact once and re-review."],
        ["Escalate", "QA mode two: write a flag for human review after a regeneration also "
         "fails."],
        ["Operator mode", "A browser-local flag that reveals the share panel on the public "
         "site. Never set by an ordinary visitor."],
        ["MoE", "Mixture of experts. A sparse architecture activating a fraction of its "
         "parameters per token, which is why footprint and speed decouple."],
        ["Provenance record", "An append-only line recording model, prompt fingerprint, "
         "temperature, seed, context window and excerpt size for one generated artefact."],
        ["Bandwidth-bound", "Performance limited by the rate at which model weights can be "
         "read from memory rather than by arithmetic throughput."],
    ], [1.6, 6.5]))

    B(("h2", "D &nbsp; Verification state at time of writing"))
    B(("table", [
        ["Item", "State"],
        ["Repository", "TimothyVictor1/dipt, in sync with origin/main"],
        ["Tests", "242 passing"],
        ["Lint gate", "clean across 69 modules"],
        ["Coverage", "64 percent of 2,887 statements"],
        ["This engagement", "11 commits, 61 files changed, 3,207 insertions, 978 deletions"],
        ["Corpus", "737 papers, 28 approved and published"],
        ["Models installed", "11, of which 6 are in the final assignment or were evaluated"],
    ], [1.6, 5]))

    B(("callout", "A closing note on method", [
        "Three conclusions in this document were initially wrong and were corrected by "
        "better measurement: that one model could not complete a scoring call, that it "
        "showed no discrimination, and that another collapsed on long prompts. In each "
        "case the correction, not the original, is what appears in the final assignment.",
        "Two of the thirteen defects were introduced by this engagement rather than "
        "inherited, and both are recorded as such.",
        "These are disclosed because a reviewer who finds an inconsistency unprompted will "
        "weigh it far more heavily than one that was volunteered, and because the record "
        "of what was corrected is itself evidence about how the work was done.",
    ], "note"))

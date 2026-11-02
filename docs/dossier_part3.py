"""Dossier part 3: chapters 6-10 (prompts, data, operations, site, hardware)."""

from __future__ import annotations


def add(B):
    # =================================================================
    # CHAPTER 6 - THE PROMPTS
    # =================================================================
    B(("h1", "6 &nbsp; The prompts, in full"))
    B(("p",
       "The prompts are the system's operative logic. A reviewer asking 'how does it "
       "actually decide?' is asking about this chapter, so the prompts are reproduced "
       "verbatim rather than paraphrased. All six are overridable from the dashboard, and "
       "the SHA fingerprint of whichever version was in force is recorded against every "
       "artefact it produced."))

    B(("h2", "6.1 &nbsp; Quality gate"))
    B(("code",
       "You are a strict Software Engineering research paper classifier.\n\n"
       "A paper IS Software Engineering research if it studies:\n"
       "- How software is built, tested, maintained, or evolved\n"
       "- Tools, methods, or processes used by software developers\n"
       "- Requirements engineering, software architecture, DevOps, CI/CD\n"
       "- Empirical studies of software development practices\n"
       "- Code quality, technical debt, refactoring, code smells\n"
       "- Software testing, debugging, program analysis\n"
       "- LLMs or AI tools used specifically for software development\n"
       "- Developer productivity, teams, and collaboration in an SE context\n"
       "- Software product management, agile, lean methods\n"
       "- Mining software repositories (GitHub, Stack Overflow, etc.)\n\n"
       "A paper is NOT Software Engineering research if it:\n"
       "- Uses software as a tool but studies another domain\n"
       "  (medicine, finance, agriculture, physics, education)\n"
       "- Is about general AI or machine learning not applied to SE\n"
       "- Is about cybersecurity or network security without an SE focus\n"
       "- Is about IoT, hardware, or embedded systems without an SE focus\n"
       "- Is about data science, big data, or analytics in other domains\n"
       "- Is about information systems in business or management\n"
       "- Is written in a non-English language\n"
       "- Has an irrelevant or very generic title with no clear SE topic\n\n"
       "Be STRICT. When in doubt, answer NO.\n\n"
       "{content}\n\n"
       "Is this a Software Engineering research paper? Answer only YES or NO."))
    B(("p",
       "<b>Commentary.</b> The asymmetry is deliberate and is the most consequential "
       "design decision in the prompt set. 'When in doubt, answer NO' trades recall for "
       "precision. For a triage instrument whose output a human reads, a shortlist "
       "diluted with off-topic papers is worse than a slightly shorter one: the reader "
       "loses trust in the list and starts checking everything, which destroys the value "
       "the tool was built to provide."))
    B(("p",
       "The honest limitation is the mirror of that choice. Because the gate discards "
       "irreversibly and currently records no accept/reject counts, its false-negative "
       "rate is unmeasured. We would not defend this asymmetry for a systematic "
       "literature review, which is a different instrument with exhaustiveness "
       "requirements this tool does not claim to meet."))

    B(("h2", "6.2 &nbsp; Categorisation"))
    B(("code",
       "You are an expert Software Engineering researcher and librarian.\n\n"
       "Assign the most relevant categories to the following Software Engineering paper.\n\n"
       "AVAILABLE CATEGORIES:\n{category_list}\n\n"
       "PAPER:\n{content}\n\n"
       "INSTRUCTIONS:\n"
       "- Assign between 1 and {max_categories} categories that best describe this paper.\n"
       "- Only use categories from the list above; use the EXACT category name.\n"
       "- Assign a confidence score between 0.0 and 1.0 for each category.\n"
       "- Only include a category if its confidence is at least {min_confidence}.\n"
       "- Be precise: assign a category only if the paper genuinely contributes to it.\n\n"
       "Respond ONLY with XML in this exact format, nothing else:\n\n"
       "<categories>\n"
       "  <category>\n"
       "    <name>EXACT CATEGORY NAME</name>\n"
       "    <confidence>0.95</confidence>\n"
       "  </category>\n"
       "</categories>"))
    B(("p",
       "<b>Commentary.</b> The instruction to use the exact category name is necessary but "
       "not sufficient, which is why the agent validates names against the real taxonomy "
       "afterwards rather than trusting the instruction. The confidence floor and the "
       "cardinality cap are also enforced in code, not only requested in the prompt. "
       "Three layers, because a prompt is a request and validation is a guarantee."))

    B(("h2", "6.3 &nbsp; Summarisation"))
    B(("code",
       "You are an expert Software Engineering research analyst.\n\n"
       "Summarise the following Software Engineering paper for a busy industry reader.\n\n"
       "PAPER:\n{content}\n\n"
       "Return ONLY a JSON object with exactly these four string keys, in this order:\n"
       '- "research_problem": the gap or question the paper addresses\n'
       '- "methodology": how the work was carried out\n'
       '- "key_findings": the main results and contributions\n'
       '- "industrial_implications": why a practitioner should care\n\n'
       "Each value must be two to three factual sentences. Do not invent results that\n"
       "are not in the text. Return the JSON object and nothing else."))
    B(("p",
       "<b>Commentary.</b> 'Do not invent results that are not in the text' is a "
       "hallucination constraint that only became meaningful once the excerpt reached the "
       "results section. Before that change the instruction was, in effect, asking the "
       "model not to invent findings while giving it no findings to work from - an "
       "impossible brief that it resolved the only way it could."))

    B(("h2", "6.4 &nbsp; Scoring"))
    B(("code",
       "You are the Chief Technology Officer of a large software company.\n\n"
       "Your job is to decide whether a Software Engineering research paper is worth\n"
       "your engineering leadership team's time. Judge only industrial relevance: could\n"
       "the findings change how real teams build, test, or maintain software in the next\n"
       "two to three years?\n\n"
       "PAPER TITLE:\n{title}\n\n"
       "STRUCTURED SUMMARY:\n{summary}\n\n"
       "SCORING GUIDE (1 to 10):\n"
       "- 1 to 2: Purely theoretical or a niche academic contribution; no realistic\n"
       "  path to industrial use.\n"
       "- 3 to 4: A little practical relevance, but narrow, very early stage, or would\n"
       "  be hard for a team to act on.\n"
       "- 5 to 6: Solid, usable findings for a specific kind of team, with real\n"
       "  adoption friction. This is the typical score for a competent applied paper.\n"
       "- 7 to 8: Clear, actionable value for many teams, adoptable within a year.\n"
       "- 9 to 10: Exceptional; would plausibly change common industry practice.\n\n"
       "INSTRUCTIONS:\n"
       "- Give one integer or one-decimal score from 1 to 10, and use the WHOLE range\n"
       "  across papers. Most papers land at 4 to 6; a 7 or above must be earned.\n"
       "- Do not default to a middle-of-the-road number. Commit to a specific score\n"
       "  and, in your rationale, say why it is not one point higher and not one point\n"
       "  lower.\n"
       "- Give a rationale of three to five sentences written for a technical executive.\n"
       "  Be specific about who benefits and what they would do differently.\n\n"
       "Respond ONLY with XML in this exact format, nothing else:\n\n"
       "<assessment>\n  <score>5</score>\n  <rationale>...</rationale>\n</assessment>"))
    B(("p",
       "<b>Commentary.</b> Three features of this prompt are countermeasures rather than "
       "decoration. The CTO framing supplies a concrete audience, which produces "
       "rationales about adoption cost and team impact rather than about novelty. The "
       "explicit statement that 5-6 is the typical band for a competent applied paper "
       "makes the midpoint a legitimate destination rather than a refuge. And the demand "
       "to justify why the score is not one point higher or lower forces a commitment "
       "that hedging cannot satisfy."))
    B(("p",
       "Chapter 11 shows these measures mitigate midpoint clustering without eliminating "
       "it: the corpus still shows a standard deviation of 0.46 to 0.47 across the better "
       "scoring models. That is the honest result and it is reported as such."))

    B(("h2", "6.5 &nbsp; Quality assurance"))
    B(("code",
       "You are a meticulous research quality reviewer.\n\n"
       "Check the stored outputs for one Software Engineering paper. You are looking for\n"
       "clear defects, not stylistic preferences.\n\n"
       "PAPER TITLE:\n{title}\n\n"
       "STORED SUMMARY:\n{summary}\n\n"
       "STORED SCORE: {score}\nSTORED RATIONALE:\n{rationale}\n\n"
       "FAIL the review if any of the following is true:\n"
       "- The summary is empty, truncated mid-sentence, or missing whole sections.\n"
       "- The summary contradicts itself or is clearly not about the title's topic.\n"
       "- The score is outside the 1 to 10 range, or missing.\n"
       "- The rationale is empty, or plainly inconsistent with the score (for example a\n"
       "  score of 9 with a rationale that describes no practical value).\n\n"
       "Return ONLY a JSON object with these keys:\n"
       '- "passed": true if the review passes, false if it fails\n'
       '- "target": when it fails, the single output to regenerate, "summary" or\n'
       '  "score"; when it passes, "none"\n'
       '- "reason": one sentence explaining the verdict'))
    B(("p",
       "<b>Commentary.</b> Note that the reviewer is shown both the summary and the "
       "score together. This is what allows cross-artefact checks: a rationale that "
       "describes no practical value alongside a score of 9 is a defect neither artefact "
       "exhibits on its own. The <font face='Courier'>target</font> field matters as much "
       "as the verdict, because it determines which artefact the auto-fix regenerates - "
       "and Chapter 12 documents a case where two models agreed a paper was defective but "
       "disagreed about which artefact was at fault, with only one of them correct."))

    B(("h2", "6.6 &nbsp; Share post"))
    B(("code",
       "You are helping Professor Tony Gorschek, a Software Engineering researcher,\n"
       "share a paper he found interesting.\n\n"
       "Write the post as HIM, in the first person. It will go on LinkedIn and X.\n\n"
       "Open differently every time. Do not reuse a stock opening formula - lead with\n"
       "whatever is actually interesting about this particular paper (the problem, a\n"
       "finding, a number, a tension), not with a phrase about having found it.\n\n"
       "PAPER TITLE:\n{title}\n\n"
       "WHAT IT IS ABOUT (from an automated summary):\n"
       "Research problem: {research_problem}\n"
       "Key findings: {key_findings}\n"
       "Why it matters in practice: {industrial_implications}\n\n"
       "Industrial-relevance score given by our pipeline: {score} out of 10\n"
       "Topic areas: {categories}\n\n"
       "WRITE THE POST:\n"
       "- Two to four sentences. Warm, plain, genuinely curious - the way a person\n"
       "  writes, not a press release. No \"excited to share\", no emoji, no buzzwords.\n"
       "- Say briefly what the paper looks at and why a practitioner might care.\n"
       "- Do not invent results. Stay within what is written above.\n"
       "- Do NOT include any link or URL.\n"
       "- You may end with at most two lowercase-style hashtags only if they fit\n"
       "  naturally. Zero is fine.\n\n"
       "Return only the post text, nothing else."))
    B(("callout", "A prompt-design failure worth recounting", [
        "The second paragraph originally read: <i>Write the post as HIM, in the first "
        "person (\"I came across...\", \"What I found useful...\", \"This one caught my "
        "eye...\").</i> The parenthetical examples were intended to convey register.",
        "An instruction-following model read them as templates. Across 28 generated "
        "posts, 28 began with 'I came across', 23 used the identical five-word opening, "
        "and 12 contained 'caught my eye'. Posted sequentially to LinkedIn, the pattern "
        "would have been obvious by the third post.",
        "Removing the examples and asking explicitly for variation changed a regenerated "
        "sample from 2 distinct openings in 20 to 8 in 8. The lesson is general: an "
        "example given to an instruction-following model is an instruction, not an "
        "illustration.",
    ], "warn"))

    # =================================================================
    # CHAPTER 7 - DATA MODEL
    # =================================================================
    B(("h1", "7 &nbsp; Data model"))
    B(("p",
       "Six tables in PostgreSQL, plus four file-backed stores described in Chapter 5. "
       "The schema is deliberately small: the only coordination state is the "
       "<font face='Courier'>status</font> column on <font face='Courier'>papers</font>."))

    B(("h2", "7.1 &nbsp; Tables"))
    B(("table", [
        ["Table", "Columns", "Constraints", "Rows"],
        ["`papers`",
         "id, title, abstract, authors[], doi, source, source_id, pdf_url, "
         "published_date, fetched_at, status, full_text_path",
         "PK id; UNIQUE source_id; UNIQUE doi", "737"],
        ["`categories`", "id, name, description, is_active, created_at",
         "PK id; UNIQUE name", "47"],
        ["`paper_categories`", "id, paper_id, category_id, confidence, assigned_at",
         "PK id; UNIQUE (paper_id, category_id)", "158"],
        ["`summaries`", "id, paper_id, summary_text, model_used, generated_at",
         "PK id; UNIQUE paper_id", "48"],
        ["`scores`", "id, paper_id, relevance_score, score_rationale, model_used, scored_at",
         "PK id; UNIQUE paper_id", "28"],
        ["`qa_flags`", "id, paper_id, flag_type, description, resolved, flagged_at",
         "PK id", "0"],
    ], [1.2, 4.4, 2.4, 0.7]))

    B(("h2", "7.2 &nbsp; Why these constraints"))
    B(("ul", [
        "<b>UNIQUE source_id on papers.</b> Makes fetch idempotent. Combined with "
        "ON CONFLICT DO NOTHING RETURNING id, it also lets the agent count genuinely new "
        "papers rather than attempted inserts.",
        "<b>UNIQUE paper_id on summaries and scores.</b> This is what makes regeneration "
        "safe. A re-run overwrites in place; there is no accumulation of historical rows "
        "and no ambiguity about which summary is current. Provenance history lives in the "
        "append-only file store instead, which keeps the relational model clean while "
        "still preserving an audit trail.",
        "<b>UNIQUE (paper_id, category_id).</b> Lets categorisation be re-run with "
        "DO UPDATE SET confidence, so a changed judgement updates rather than duplicates.",
        "<b>No unique constraint on qa_flags.</b> Deliberate: a paper may legitimately be "
        "flagged more than once over its life, for different reasons, and the history is "
        "worth keeping.",
    ]))

    B(("h2", "7.3 &nbsp; Corpus state"))
    B(("table", [
        ["Status", "Papers", "Meaning"],
        ["`parsed`", "490", "Full text extracted, awaiting the LLM stages"],
        ["`no_pdf`", "190", "No usable PDF. Largely the residue of defect D1, which "
         "prevented any download being attempted at all"],
        ["`approved`", "28", "Complete: summarised, scored, passed QA, published"],
        ["`summarised`", "15", "Awaiting scoring"],
        ["`categorised`", "10", "Awaiting summarisation"],
        ["`fetched`", "4", "Awaiting parse"],
    ], [1.3, 0.9, 6]))
    B(("table", [
        ["Source", "Papers", "Status"],
        ["arxiv", "437", "Wired and active"],
        ["openalex", "206", "Wired and active"],
        ["core", "50", "Residue from an earlier source experiment; not currently wired"],
        ["dblp", "27", "Residue"],
        ["crossref", "7", "Residue"],
        ["semantic_scholar", "6", "Residue"],
        ["zenodo", "4", "Residue"],
    ], [1.6, 0.9, 5.5]))
    B(("caption",
       "Only arXiv and OpenAlex are constructed by the pipeline today. The other sources "
       "are historical and their papers remain in the corpus; this is stated because a "
       "reviewer looking at source counts would otherwise reasonably ask about them."))

    # =================================================================
    # CHAPTER 8 - OPERATIONS
    # =================================================================
    B(("h1", "8 &nbsp; Operations"))

    B(("h2", "8.1 &nbsp; The dashboard"))
    B(("table", [
        ["View", "Function"],
        ["Run pipeline", "Start any stage as a detached background process with an "
         "optional paper cap. Live log tail, elapsed time, and a stop control."],
        ["Schedule", "Enable or disable the daemon, set the interval and per-cycle cap, "
         "see the next ETA and recent cycles, read the daemon's own log."],
        ["Pipeline status", "Counts by status; recent fetch runs when the optional log "
         "table is installed, with an explanatory caption when it is not."],
        ["Paper browser", "Paged overview with score and category names; full detail for "
         "any paper including summary, score, rationale and categories."],
        ["QA queue", "Open flags with type, description and paper title. Resolve a flag, "
         "which returns the paper to the QA selection set."],
        ["Settings", "Per-stage model override with download-on-save and an update "
         "button; prompt editor with placeholder validation; category management."],
    ], [1.4, 6.5]))
    B(("p",
       "<b>An implementation constraint worth explaining.</b> The dashboard renders tables "
       "as Markdown and bar charts as text rather than using "
       "<font face='Courier'>st.dataframe</font> or "
       "<font face='Courier'>st.bar_chart</font>. This is not preference: the machine's "
       "Application Control policy blocks the pyarrow DLL those components depend on, so "
       "they raise on import. The workaround is noted here because the implementation "
       "would otherwise look like an arbitrary choice."))

    B(("h2", "8.2 &nbsp; Background runs"))
    B(("p",
       "Streamlit executes synchronously and a pipeline stage can take hours, so runs are "
       "launched as detached child processes. Each owns two files under "
       "<font face='Courier'>runs/</font>: a JSON metadata file recording stage, cap, pid, "
       "start time and command; and a log file whose final line is a sentinel, "
       "<font face='Courier'>__DIPT_RUN_DONE__ exit=&lt;code&gt;</font>."))
    B(("p",
       "Because all run state lives in those files rather than in Streamlit's session, "
       "the dashboard shows correct status after a browser refresh, a Streamlit rerun, or "
       "a full restart of the application. Only one run is permitted at a time: the local "
       "models already saturate the GPU and a second concurrent run would simply contend."))
    B(("p",
       "Status is computed rather than stored. If the sentinel is present the run is "
       "finished or failed according to the exit code; if the process is alive it is "
       "running; otherwise it died. A sentinel that has been written but whose exit code "
       "has not yet flushed is treated as still running, which was defect D7."))

    B(("h2", "8.3 &nbsp; Scheduling"))
    B(("p",
       "Two mechanisms, offered deliberately rather than redundantly."))
    B(("ul", [
        "<b>The dashboard daemon.</b> A long-running child process that fires a full "
        "cycle every N hours, controlled by a configuration file and a stop sentinel. "
        "Convenient, visible in the UI, and does <i>not</i> survive a reboot.",
        "<b>The OS scheduler.</b> Documented in <font face='Courier'>docs/SCHEDULING.md</font>. "
        "Reboot-proof, invisible to the dashboard. The two are independent and the "
        "documentation says to pick one rather than running both.",
    ]))

    B(("h2", "8.4 &nbsp; Scripts"))
    B(("table", [
        ["Script", "Purpose"],
        ["`qa_demo.py`", "Demonstrates both QA modes on demand. --autofix drives the "
         "repair path on a real paper; --escalate injects a deliberately failing "
         "summariser subclass so the escalation path executes end to end and writes a "
         "real flag. Exists specifically to satisfy requirement R3's 'demonstrable'."],
        ["`demo.py`", "Copy-paste-safe status checks for a demonstration: database "
         "reachability, paper counts, newest papers, site data freshness."],
        ["`rescore.py`", "Rewinds approved papers to summarised so scoring and QA can "
         "re-run. Used when a scoring model changes and the corpus needs re-scoring for "
         "comparability."],
        ["`run_stage.py`", "Child-process wrapper for one stage; writes the completion "
         "sentinel on exit, including on failure."],
        ["`run_scheduled.py`", "Child-process wrapper for a full scheduled cycle."],
        ["`scheduler_daemon.py`", "The interval loop, checking the stop sentinel between "
         "cycles and keeping itself alive across a failed cycle."],
    ], [1.5, 7]))

    # =================================================================
    # CHAPTER 9 - THE PUBLIC SITE
    # =================================================================
    B(("h1", "9 &nbsp; The public site"))
    B(("p",
       "A Next.js static export with no server and no database access at runtime. "
       "<font face='Courier'>site_export.py</font> reads every approved paper and writes "
       "three files: <font face='Courier'>papers.json</font>, "
       "<font face='Courier'>categories.json</font> and an RSS 2.0 feed. The site reads "
       "them at build time and inlines the data into static pages."))

    B(("h2", "9.1 &nbsp; The export payload"))
    B(("p",
       "Each paper record carries id, title, abstract, authors, DOI, source, publication "
       "date, score, score rationale, the raw summary text, the summary parsed back into "
       "its four parts, category names, category slugs, and the drafted share post. The "
       "four-part parse is what allows the public paper page to lead with the structured "
       "summary rather than the abstract."))

    B(("h2", "9.2 &nbsp; Built on the real OpenAlex design system"))
    B(("p",
       "The requirement was that the interface resemble OpenAlex. Rather than approximate "
       "it, the design tokens were taken from the OpenAlex front-end's own source: their "
       "token file, their search-results page template and their entity-detail page "
       "template."))
    B(("table", [
        ["Aspect", "Value"],
        ["Typeface", "Inter for all UI and body text; JetBrains Mono for identifiers"],
        ["Accent", "Pure black for primary actions and focus rings"],
        ["Links", "A single blue, with no distinct visited colour"],
        ["Neutrals", "Pure greys with zero chroma, not tinted toward the accent"],
        ["Type scale", "Small and dense: 24px display, 20/16/15px headings, 14px body, "
         "13px labels, 12px captions"],
        ["Weights", "Two only in chrome - 400 and 500. Heavier weights are reserved for "
         "user-authored content"],
        ["Elevation", "Cards are hairline-outlined or flat. Never shadowed"],
        ["Numerics", "Tabular, slashed-zero figures wherever digits align in columns"],
    ], [1.3, 6]))

    B(("h2", "9.3 &nbsp; The operator-mode boundary"))
    B(("p",
       "Requirement R8 draws a hard line: a visitor arriving from a shared post must see "
       "no posting controls. The share panel is therefore gated behind a flag in browser "
       "local storage that an ordinary visitor never sets."))
    B(("p",
       "The gate is a <i>render</i> gate, not a CSS one. The component returns null when "
       "the flag is absent, so the markup does not exist in the page at all. Hiding "
       "controls with CSS would leave them in the DOM - discoverable by anyone who opens "
       "developer tools, and misleading about the system's intent. A public visitor sees "
       "the paper's structured summary, the relevance assessment with its rationale, the "
       "original abstract behind a disclosure control, and a related-papers rail computed "
       "from shared categories."))

    B(("callout", "Stated limitation", [
        "Node.js is not installed on the build machine, so "
        "<font face='Courier'>npm run build</font> has never been executed against this "
        "code. The design and behaviour are verified through a standalone preview file "
        "that reads the same exported JSON and reproduces the same layout and gating "
        "logic, but the production bundle itself is unverified.",
    ], "warn"))

    # =================================================================
    # CHAPTER 10 - HARDWARE
    # =================================================================
    B(("h1", "10 &nbsp; Hardware and the memory-bandwidth law"))
    B(("p",
       "This chapter contains the single most important technical fact about the system, "
       "and the one that most reliably surprises people: the machine is "
       "<b>memory-bandwidth-bound</b>, not compute-bound. Generation speed tracks how many "
       "bytes of model weights must be read per token, and almost nothing else."))

    B(("h2", "10.1 &nbsp; The machine"))
    B(("table", [
        ["Component", "Specification"],
        ["Processor", "AMD Ryzen AI Max+ PRO 395 with integrated Radeon 8060S"],
        ["System memory", "127 GB unified"],
        ["GPU-addressable", "76.3 GB via ROCm"],
        ["Model serving", "Ollama 0.34.2 on the ROCm backend"],
        ["Client library", "ollama-python 0.6.2"],
        ["Database", "PostgreSQL; role dipt_user without CREATE on schema public"],
        ["Tuning", "KV cache quantised to q8_0, flash attention enabled, 30-minute model "
         "keep-alive, 20-minute load timeout"],
    ], [1.5, 6]))

    B(("h2", "10.2 &nbsp; The measurement"))
    B(("p",
       "Five models were benchmarked on an identical short prompt with the GPU otherwise "
       "idle. For each, the implied bandwidth is simply model size multiplied by observed "
       "generation rate."))
    B(("table", [
        ["Model", "Architecture", "Size on disk", "Measured", "Implied bandwidth"],
        ["`llama3.1:8b`", "dense 8B", "4.9 GB", "38.4 tok/s", "188 GB/s"],
        ["`qwen2.5-coder:32b`", "dense 32B", "19.9 GB", "10.1 tok/s", "201 GB/s"],
        ["`llama3.1:70b`", "dense 70B", "42.5 GB", "4.9 tok/s", "208 GB/s"],
        ["`nemotron`", "dense 70B", "42.5 GB", "4.6 tok/s", "196 GB/s"],
        ["`qwen3.6:35b-a3b`", "MoE, ~3B active", "22.6 GB", "74.6 tok/s", "see below"],
    ], [2, 1.6, 1.2, 1.2, 1.6]))

    B(("callout", "The arithmetic, which reproduces in front of anyone", [
        "Four dense models spanning 4.9 GB to 42.5 GB - a factor of nine in size - all "
        "imply a bandwidth between 188 and 208 GB/s. That consistency across an order of "
        "magnitude is how we know the binding constraint is memory bandwidth rather than "
        "arithmetic throughput, cooling, or anything else.",
        "Taking 205 GB/s as the machine's ceiling, the mixture-of-experts model at "
        "74.6 tok/s must be reading 205 / 74.6 = <b>2.75 GB per token</b>. That is "
        "precisely a 3-billion-parameter model at 4-bit quantisation, matching the "
        "model's published active-parameter count exactly. The other 32 GB of expert "
        "weights sit resident in memory and are not read on any given token.",
        "A <i>dense</i> model occupying the same 22.6 GB would manage 205 / 22.6 = "
        "9.1 tok/s. The architecture, not the parameter count, is what produces the "
        "eight-fold difference.",
    ], "note"))

    B(("h2", "10.3 &nbsp; What follows from this"))
    B(("ol", [
        "<b>Dense 70B models are the worst available fit for this machine.</b> They pay "
        "8.7 times the weight-reading cost of an 8B model for perhaps 1.3 times the "
        "capability, at one eighth the speed.",
        "<b>A 35B model can outrun an 8B model.</b> This is counter-intuitive and is the "
        "question most likely to be asked. The answer is that parameter count determines "
        "memory footprint, while <i>active</i> parameter count determines speed, and for "
        "a sparse model these differ by an order of magnitude.",
        "<b>Context length is cheap, within limits.</b> The measured KV cache cost is "
        "about 166 MiB per thousand tokens for a 70B model at q8_0. A 16,384-token window "
        "therefore costs roughly 2.7 GB - affordable even alongside a 42.5 GB model, which "
        "is what makes the wider summarisation excerpt feasible.",
        "<b>Model size has a hard ceiling that is lower than the memory figure suggests.</b> "
        "76.3 GB is addressable, but a 67.1 GB model fails to start: the memory-fit "
        "calculation succeeds and then allocation fails. See Chapter 11.",
    ]))

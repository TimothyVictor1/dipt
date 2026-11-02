"""Dossier part 7: research positioning and the full taxonomy listing."""

from __future__ import annotations


def add(B):
    # =================================================================
    # RESEARCH POSITIONING
    # =================================================================
    B(("h1", "N &nbsp; Research positioning"))
    B(("p",
       "This chapter places the work in its research context. It matters for the defence "
       "because a reviewer from the Software Engineering community will situate DIPT "
       "against literature they know, and because the honest framing of what kind of "
       "contribution this is determines which criticisms actually apply."))

    B(("h2", "N.1 &nbsp; What kind of contribution this is"))
    B(("p",
       "DIPT is a <b>tool contribution supporting technology transfer</b>, not an "
       "empirical study and not a methodological one. That classification is worth stating "
       "explicitly, because the three are judged by different criteria."))
    B(("table", [
        ["Contribution type", "Judged by", "Applies here?"],
        ["Empirical study", "Sampling, statistical power, threats to validity, "
         "replicability of the finding",
         "Not yet. There is no finding, only an instrument. The validity work in F.1 would "
         "produce the first empirical result."],
        ["Methodological contribution", "Novelty of the method, comparison against "
         "established alternatives",
         "No. The techniques used - staged LLM processing, structured extraction, "
         "LLM-as-judge - are established. The contribution is in the assembly and the "
         "constraints, not the method."],
        ["Tool contribution", "Does it work, is it available, does it solve a real "
         "problem for a real user, is it maintainable",
         "Yes. This is the correct frame, and the one the evidence in this document "
         "supports."],
    ], [2, 3, 4.5]))

    B(("h2", "N.2 &nbsp; Relation to technology transfer research"))
    B(("p",
       "SERL's research tradition is concerned with the gap between academic Software "
       "Engineering research and industrial practice - how findings move, why most do not, "
       "and what makes a result transferable. DIPT operationalises one narrow part of that "
       "question. Its central artefact is a judgement about whether a finding could change "
       "industrial practice within two to three years, which is a transfer question rather "
       "than a quality question."))
    B(("p",
       "This connection is also the clearest justification for the 'virtual CTO' framing "
       "in the scoring prompt. The prompt does not ask whether a paper is good; it asks "
       "whether an engineering leader would act on it. That is the distinction the "
       "technology-transfer literature draws between scientific merit and practical "
       "relevance, encoded in a rubric."))
    B(("p",
       "The honest caveat is that encoding a distinction is not validating one. Whether "
       "the model's judgement corresponds to an expert's remains the open question, and it "
       "is precisely the question the field would ask of any proxy measure."))

    B(("h2", "N.3 &nbsp; Relation to LLM-as-judge work"))
    B(("p",
       "The scoring and QA stages both use a language model to evaluate another model's "
       "output, a pattern with a substantial and fast-moving literature. Three known "
       "weaknesses of that pattern apply directly here, and the system's response to each "
       "is worth stating."))
    B(("table", [
        ["Known weakness", "How it manifests here", "Response"],
        ["Self-preference: a model rates its own family's output more favourably",
         "QA checks the summariser's output. If both ran the same family, the check would "
         "be systematically lenient.",
         "QA runs a different vendor's model from the summariser. Chapter 12 shows this is "
         "not merely precautionary: the independent checker found an error the "
         "same-family incumbent missed across 28 papers."],
        ["Position and verbosity bias: longer or earlier-presented output scores higher",
         "Not directly applicable - there is no pairwise comparison and no ordering - but "
         "a verbose summary might attract a higher relevance score.",
         "Unmeasured. This is a genuine gap and would be worth testing by scoring the same "
         "paper from summaries of differing length."],
        ["Score clustering: judges avoid the extremes of a numeric scale",
         "Directly observed. 75 percent of the historical corpus sits at exactly 6.0, with "
         "a standard deviation of 0.47.",
         "The rubric anchors each band in prose, states that 5-6 is the normal case, and "
         "demands justification for why the score is not one point higher or lower. These "
         "mitigate but do not eliminate it, and the residual clustering is reported rather "
         "than hidden."],
    ], [2.4, 3.4, 4.4]))

    B(("h2", "N.4 &nbsp; Relation to automated screening in systematic reviews"))
    B(("p",
       "There is an established body of work on automating title-and-abstract screening "
       "for systematic literature reviews, usually framed as a recall-oriented "
       "classification problem: missing a relevant study is far more costly than admitting "
       "an irrelevant one, so systems are tuned for very high recall and a human screens "
       "the remainder."))
    B(("p",
       "DIPT's quality gate is the same mechanism tuned in the <i>opposite</i> direction. "
       "Its prompt says 'when in doubt, answer NO'. That is defensible for a monitoring "
       "tool, where a diluted shortlist destroys the reader's trust and the cost of "
       "missing one preprint is low because the stream is continuous and the paper will "
       "likely reappear through another route. It would be indefensible for a systematic "
       "review, and the system should not be presented as one."))
    B(("p",
       "This is the single most important boundary to draw clearly in conversation. A "
       "reviewer who assumes DIPT is screening for an SLR will reasonably object to the "
       "unmeasured false-negative rate. The same reviewer, told it is a continuous "
       "monitor with a deliberately precision-weighted gate, is likely to accept the trade "
       "and ask instead how the gate's behaviour is audited - which is the better question "
       "and the one future work F.3 addresses."))

    B(("h2", "N.5 &nbsp; What is genuinely novel here"))
    B(("p",
       "Not the techniques. Staged LLM pipelines, structured extraction and "
       "LLM-as-judge are all established. Four things are worth claiming, modestly."))
    B(("ol", [
        "<b>The constraint set.</b> Running a complete read-summarise-judge pipeline for "
        "research literature entirely on a single workstation, with no cloud dependency, "
        "is an unusual design point and it forced genuinely different engineering - "
        "particularly the bandwidth analysis in Chapter 10.",
        "<b>The evaluation method.</b> Models were assessed through the production agents "
        "on real papers rather than on benchmarks. That method caught a model with an "
        "excellent reputation for exactly this task behaving badly on exactly this task, "
        "which a benchmark-led selection would have missed entirely.",
        "<b>Vendor diversity as a correctness property.</b> Using an independent vendor "
        "for the checking stage is normally argued from first principles. Chapter 12 "
        "provides a concrete instance where it caught a factual error a same-vendor "
        "checker missed and a third model misdiagnosed.",
        "<b>Reproducibility of judgements.</b> Temperature zero, fixed seed, and a "
        "provenance record carrying the prompt fingerprint mean a stored judgement can be "
        "regenerated and checked. That is uncommon in applied LLM pipelines and is a "
        "precondition for the validity work that follows.",
    ]))

    B(("callout", "The framing to use under questioning", [
        "<b>Claim:</b> a tool contribution that triages a high-volume literature stream "
        "into a reviewable shortlist, under hard local-execution constraints, with a "
        "model-selection method grounded in measurement on the production code path and "
        "with reproducible judgements.",
        "<b>Do not claim:</b> that the relevance score measures industrial relevance, that "
        "the models chosen are the best available, or that the evaluation is statistically "
        "powered. None of the three is supported, and each is easy to disprove in the "
        "room.",
    ], "good"))

    # =================================================================
    # FULL TAXONOMY LISTING
    # =================================================================
    B(("h1", "T &nbsp; Full category taxonomy"))
    B(("p",
       "All 47 active categories as presented to the categorisation model, with their "
       "stored identifiers. The model is shown these exact names and its response is "
       "matched against them; anything it returns that does not appear here is rejected "
       "and logged."))

    B(("table", [
        ["ID", "Category name", "Group"],
        ["1", "Software Requirements", "SWEBOK"],
        ["2", "Software Architecture", "SWEBOK"],
        ["3", "Software Design", "SWEBOK"],
        ["4", "Software Construction", "SWEBOK"],
        ["5", "Software Testing", "SWEBOK"],
        ["6", "Software Engineering Operations", "SWEBOK"],
        ["7", "Software Maintenance", "SWEBOK"],
        ["8", "Software Configuration Management", "SWEBOK"],
        ["9", "Software Engineering Management", "SWEBOK"],
        ["10", "Software Engineering Process", "SWEBOK"],
        ["11", "Software Engineering Models and Methods", "SWEBOK"],
        ["12", "Software Quality", "SWEBOK"],
        ["13", "Software Security", "SWEBOK"],
        ["14", "Software Engineering Professional Practice", "SWEBOK"],
        ["15", "Software Engineering Economics", "SWEBOK"],
        ["16", "Computing Foundations", "SWEBOK"],
        ["17", "Mathematical Foundations", "SWEBOK"],
        ["18", "Engineering Foundations", "SWEBOK"],
        ["19", "AI for Software Engineering (AI4SE)", "AI and SE"],
        ["21", "Large Language Models for Code (LLM4Code)", "AI and SE"],
        ["22", "Generative AI Platform Engineering", "AI and SE"],
        ["23", "Green and Sustainable Software Engineering", "Emerging domain"],
        ["24", "Quantum Software Engineering", "Emerging domain"],
        ["25", "Robotics Software Engineering (RoSE)", "Domain-specific SE"],
        ["26", "SE for Autonomous Driving Systems (SE4ADS)", "Domain-specific SE"],
        ["27", "Software Engineering for IoT", "Domain-specific SE"],
        ["28", "Software Engineering for Blockchain", "Domain-specific SE"],
        ["29", "Self-Adaptive Software Systems (SEAMS)", "Systems"],
        ["30", "Software Vulnerability Management (SVM)", "Security"],
        ["31", "Empirical Software Engineering", "Method"],
        ["32", "Cooperative and Human Aspects of SE (CHASE)", "Human aspects"],
        ["33", "Privacy Engineering", "Security"],
        ["34", "Search-Based and Fuzz Testing (SBFT)", "Testing"],
        ["35", "Requirements Engineering for AI (RAISE)", "AI and SE"],
        ["36", "Mining Software Repositories (MSR)", "Method"],
        ["37", "Software Architecture Trends (SATrends)", "Architecture"],
        ["38", "Advancing Static Analysis (STATIC)", "Analysis"],
        ["39", "Systems of Systems and Ecosystems (SESoS)", "Systems"],
        ["40", "Open Source Software Engineering", "Ecosystem"],
        ["41", "Cloud-Native and Edge Computing", "Infrastructure"],
        ["42", "Software for Cyber-Physical Systems", "Domain-specific SE"],
        ["43", "Agentic Software Engineering (AGENT)", "AI and SE"],
        ["44", "Neuro-Symbolic Software Engineering (NSE)", "AI and SE"],
        ["45", "Responsible AI Engineering (RAIE)", "AI and SE"],
        ["46", "Software Genome Analysis (SoftGeno)", "Analysis"],
        ["47", "Applied SE for Games (FaSE4Games)", "Domain-specific SE"],
    ], [0.5, 5.5, 2]))
    B(("caption",
       "Identifier 20 is absent. A category was retired during taxonomy development and "
       "its identifier was not reused, which is correct handling for a vocabulary whose "
       "assignments are already stored against those identifiers."))

    B(("h2", "T.1 &nbsp; Observed usage"))
    B(("p",
       "158 assignments across the corpus. The distribution is uneven, which is expected: "
       "the corpus is dominated by recent arXiv preprints and those cluster heavily in the "
       "AI-and-SE group. A taxonomy whose assignments were uniform would be more "
       "suspicious than one that mirrors what the field is currently publishing."))
    B(("p",
       "This uneven distribution is also a reason the public site derives its facets from "
       "actual assignments rather than from the full taxonomy: 30 of the 47 categories "
       "have at least one approved paper, and showing the other 17 as empty filters would "
       "be noise."))

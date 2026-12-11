# Scoring

Every summarised paper gets two independent scores. This document says how
each one is made, what it can and cannot claim, and how to compare them.

## Why two scores

The review asked for a second score next to industrial relevance so the two
could be compared. The reason is that the relevance score was designed for
this project and has never been validated against expert judgement, so there
is no external standard to appeal to when someone asks why a paper scored 7.
Technology Readiness Level is a published scale with a definition that can be
cited. A second, independent reading is worth more than one reading nobody can
check, and where the two disagree, the disagreement itself is informative.

## Industrial relevance, 1 to 10

**Made by** the scoring stage, from the stored four-part summary and the
title. Default model `deepseek-r1:70b`, a reasoning model, at temperature 0
with seed 20260101, so the same summary always gets the same score.

**The rubric** asks the model to act as the CTO of a large software company
and judge only whether the findings could change how real teams build, test
or maintain software in the next two to three years:

| Score | Meaning |
|---|---|
| 1 to 2 | Theoretical or niche; no realistic path to industrial use |
| 3 to 4 | A little practical relevance, but narrow, early, or hard to act on |
| 5 to 6 | Solid, usable findings for a specific kind of team, with adoption friction. Typical for a competent applied paper. |
| 7 to 8 | Clear, actionable value for many teams, adoptable within a year |
| 9 to 10 | Would plausibly change common industry practice |

The model is told to use the whole range, that most papers land at 4 to 6,
and to justify why the score is not one point higher or lower. The rationale is
three to five sentences for a technical executive.

**Parsing.** The answer comes back as XML. A reasoning block is removed first
so it cannot be mistaken for the answer. A number outside 1 to 10 is clamped
into range.

**What it can claim.** It is a consistent, reproducible sorting aid. It is not
a validated measurement. Do not present it as one.

**Editing the rubric.** Settings, then Prompts, then Scoring, in the dashboard.
The edited prompt is stored in `config/agent_prompts/scoring.txt` and its
fingerprint is recorded with every score, so you can tell which rubric a score
was made under.

## Technology Readiness Level, 1 to 9

**Made by** the trl stage, from the same stored summary, in a separate call,
written to its own table (`dipt_app.trl_assessments`). The two judgements
never share a code path or a row, so a malformed TRL answer cannot damage a
relevance score already stored. Default model `gemma3:27b`, deliberately a
different vendor from the scoring model, at temperature 0 with seed 20260101.

**The scale** is the one used in European research funding (Horizon 2020),
with guidance for research papers:

| Level | Name | What it means for a paper |
|---|---|---|
| 1 | Basic principles observed | Theory or a position paper, nothing built |
| 2 | Concept formulated | An approach designed but not built |
| 3 | Proof of concept | A small implementation on toy or illustrative examples |
| 4 | Validated in the lab | A prototype evaluated on benchmarks, curated datasets or students |
| 5 | Validated in a relevant environment | Evaluated on real projects or industrial data, not in production |
| 6 | Demonstrated in a relevant environment | A trial deployment with real users on a real system |
| 7 | Prototype in operation | Running in a real operational setting, still a prototype |
| 8 | System complete and qualified | A finished product, tested and certified |
| 9 | Proven in operation | In production use at scale over time |

The prompt states that most research papers sit between 1 and 5, that a
benchmark evaluation or a controlled study with students is TRL 4 and not 7,
and that 6 or above needs real users in a real setting. An empirical study
that builds nothing is judged on the maturity of what it studies.

**Evidence.** Each assessment includes a short quotation or close paraphrase
from the summary that justifies the level, shown on the paper's page, so a
reader can check it.

**Parsing.** A level outside 1 to 9 is refused, not clamped, and the paper is
tried again next run. Clamping would turn a model that misunderstood the scale
into a plausible-looking 9, which is the kind of quiet error a second score is
meant to catch.

**Versioning.** Every assessment stores `rubric_version` (currently
`eu-h2020-v1`, defined in `dipt/agents/trl_agent.py`). Bump it whenever the
level definitions in the prompt change; assessments made under different
rubrics are not comparable.

**TRL is not quality.** It describes maturity. An excellent paper can be
TRL 2. The website says so.

## Comparing the two

The website's Scores page and the dashboard's Selection and scores view show:

- **Spearman rank correlation** between the two scores, over papers that have
  both. Rank correlation, because neither scale has equal steps.
- **The widest disagreements**, ranked by the gap between the two scores after
  scaling each to 0 to 1. A paper with high relevance at TRL 1 or 2 matters to
  practitioners but is nowhere near deployable; these are the papers most
  worth a human look.

Below 30 papers with both scores, the correlation is labelled indicative only
and must not be read as a finding.

## Validating the relevance score

The planned validation is about 40 papers scored by hand by the research group
and compared with the model's scores, reported as Krippendorff's alpha. It has
not been done. Until it is, the honest description of the relevance score is
"reproducible, not validated".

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
and answer five questions, each 0, 1 or 2, with fixed descriptions for each
answer. The score is the sum, computed by DIPT, not chosen by the model (an
all-zero paper scores 1, so the scale stays 1 to 10):

| Question | 0 | 1 | 2 |
|---|---|---|---|
| **Problem**: do software teams have it? | Academic or benchmark interest | Real, in a specific or uncommon setting | Common and costly for industrial teams |
| **Evidence**: how realistic is the evaluation? | None, toy examples, or a vision paper | Benchmarks, open source, simulations or students | Industrial data, practitioners or production systems |
| **Actionability**: could a team act on it soon? | An idea; nothing usable yet | A prototype or guidance needing substantial work | A released tool, or a practice to follow now |
| **Breadth**: how many teams benefit? | A very specialised niche | A particular kind of team, language, domain or tool | Most software teams |
| **Adoption cost**: how cheap to adopt? | High: infrastructure, rare expertise, large compute | Moderate | Low: fits existing workflows |

The rationale is three to five sentences for a technical executive, and the
breakdown is appended to it, so every score on the website can be explained
question by question.

**Why a rubric.** Until 15 December 2026 the model was asked for one number
from 1 to 10 against band descriptions. It put 52% of 191 papers at exactly
6, with a spread of 0.73, so the ranking could not separate them. On 12
papers drawn across the old scores, nothing saved:

| | One number | Five questions, summed |
|---|---|---|
| Range | 5 to 7.5 | 4 to 9 |
| Standard deviation | 0.89 | 1.60 |
| Unusable answers | 0 | 0 |
| Time per paper | about 140 s | about 140 s |

The order largely held: papers scored high before mostly stayed high, and the
moves were explicable from the breakdown (a narrow Solidity compiler fuzzer
fell from 6 to 4 on breadth and adoption cost; a paper on fixing insecure
AI-generated code, evaluated with practitioners and with a usable result,
rose from 7 to 9). Every published paper was then re-scored with
`python -m scripts.rescore_rubric`, which saves the old scores to
`runs/rescore-<time>.csv` first, and sent back through QA.

The full re-score finished on 16 December 2026: 143 papers, no unusable
answers. QA passed 139, regenerated 3 scores that disagreed with their
rationale, and flagged none. Across the 142 approved papers:

| | One number | Five questions, summed |
|---|---|---|
| Range | 5 to 7.5 | 1 to 10 |
| Standard deviation | 0.72 | 1.49 |
| Most common score | 6, 49% of papers | 7, 30% of papers |

| Score | 1 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|
| Papers | 1 | 2 | 7 | 11 | 30 | 43 | 33 | 11 | 4 |

The mean rose from 6.2 to 6.9, so scores from before and after the rubric are
not comparable; every paper on the website is on the new scale.

**Parsing.** The answer comes back as XML. A reasoning block is removed first
so it cannot be mistaken for the answer. All five answers must be present and
0 to 2; otherwise the breakdown is refused rather than guessed, because a
guessed answer would silently move the score. A prompt edited in the
dashboard that still asks for a single `<score>` keeps working; such a score
is clamped into 1 to 10.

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

The rubric makes the score more discriminating, not more correct. Whether it
agrees with expert judgement is measured with 40 papers scored by people:

1. `eval/relevance_gold.csv` lists 40 approved papers, drawn across the score
   range, each with a link to its page. The model's score is deliberately not
   in the file, so it cannot anchor the people scoring.
2. Two people from the research group each score every paper from 1 to 10 on
   the same question (could it change how real teams work in the next two to
   three years?), in columns `rater_1` and `rater_2`, without discussing them.
   Reading the detailed summary is enough; the paper itself is better.
3. `python -m scripts.eval_relevance` reports Krippendorff's alpha (interval)
   between the two people, alpha between their mean and DIPT, and Spearman's
   rank correlation.

Read alpha with the usual thresholds: 0.8 or more is reliable, 0.667 to 0.8
supports tentative conclusions, below 0.667 the score should not be relied
on. The agreement between the two people is the ceiling: the model cannot be
expected to agree with people better than they agree with each other.

Until this is done, the honest description of the relevance score is
"reproducible and explainable, not validated".

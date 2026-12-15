# How papers are selected

The review's main complaint was that roughly half the papers DIPT reported
were not really Software Engineering. This document explains how a paper is
now included or excluded, how the model that makes the decision was chosen,
what that measurement does and does not show, and what is still needed to
know the decision's accuracy.

Measured on 12 December 2026, on this machine.

## Two checks, at two points

| | Quality gate | Selection |
|---|---|---|
| Runs | At fetch, before a paper is stored | After parse, on stored papers |
| Reads | Title and abstract | Head and tail of the full text (12,000 characters), or the abstract when there is no PDF |
| Answers | Yes or no | One of four grades, with a reason, the SE topics and a confidence |
| On a model failure | Rejects the paper (fails closed, because fetch cannot be undone) | Leaves the paper alone (it is stored, so nothing is lost by waiting) |
| Model | `qwen3.6:35b-a3b` (Alibaba) | `mistral-small:latest` (Mistral) |

The gate stays because a cheap check before storage is still worth having.
Selection exists because a yes or no on an abstract cannot express what the
review asked for: whether a paper is Software Engineering proper, or ordinary
computer science that happens to involve software.

### The four grades

| Grade | Meaning |
|---|---|
| `core_se` | Software Engineering is the paper's subject |
| `se_adjacent` | Close to Software Engineering, such as a tool, dataset or method mainly used by software engineers |
| `general_cs` | Computer science that involves software, but is not about engineering it |
| `not_se` | Not Software Engineering at all |

A paper at or above the threshold, and, below `core_se`, with a Software
Engineering share of at least `substantial` (see the decision below), moves
on to categorisation. Any other paper moves to `excluded`, keeping its text,
its grade and the reason. Nothing is
deleted, every judgement is kept in `dipt_app.selection_decisions`, and an
excluded paper can be restored from the dashboard (Selection and scores).

The threshold is `SELECTION_THRESHOLD` in `.env`, default `se_adjacent`.

## Choosing the model

### Method

`python -m scripts.eval_selection --sample 20` ran the production selection
agent with four models, from four vendors, over the same 20 papers: a seeded
random draw from the 483 papers waiting at `parsed`. Every one of them had
already passed the quality gate, so this is the population selection really
sees.

The sample is random on purpose. The queue is ordered by source, so the first
papers are all recent arXiv cs.SE submissions. A first attempt on the first 5
papers found all 5 genuinely Software Engineering, and on a sample with no
negatives a model that answers `core_se` to everything looks perfect.

Composition: 17 arXiv, 2 CORE, 1 Semantic Scholar. None came from OpenAlex,
which holds 69 of the 483; that is chance, not a filter.

### Results

Grades per model, out of 20:

| Model | Vendor | core_se | se_adjacent | general_cs | not_se | Unusable answers | Seconds per paper |
|---|---|---:|---:|---:|---:|---:|---:|
| `qwen3.6:35b-a3b` | Alibaba | 11 | 7 | 1 | 1 | 0 | 5.6 |
| `gemma3:27b` | Google | 10 | 9 | 1 | 0 | 0 | 21.6 |
| `mistral-small:latest` | Mistral | 7 | 12 | 0 | 1 | 0 | 16.3 |
| `llama3.1:70b` | Meta | 13 | 5 | 1 | 1 | 0 | 57.8 |

The models agree on the exact grade for only 7 of the 20 papers. Most of the
disagreement is about where `core_se` ends and `se_adjacent` begins, which
does not change whether a paper is kept at the current threshold.

On the decision that matters at `se_adjacent`, keep or exclude, all four
agree on 16 of the 20. Pairwise:

| | gemma3 | mistral-small | llama3.1 |
|---|---:|---:|---:|
| qwen3.6 | 17/20 | 19/20 | 18/20 |
| gemma3 | | 18/20 | 17/20 |
| mistral-small | | | 19/20 |

The four papers they disagree on:

| Paper | Exclude | Keep | A reading of the abstract |
|---|---|---|---|
| 1135, a benchmark of LLM reasoning in telecommunications | qwen3.6 | the other three | Closer to general computer science; qwen3.6's call is defensible |
| 1152, a Python library for quantum linear algebra | llama3.1 | the other three | Borderline either way |
| 1747, machine learning to screen articles for systematic reviews in education | qwen3.6, mistral-small, llama3.1 | gemma3 | Not Software Engineering; gemma3 is wrong |
| 1922, theory building in Software Engineering | gemma3 | the other three | Plainly Software Engineering; gemma3 is wrong |

That right-hand column is one reader's view of four abstracts, written down
so it can be checked. It is not a gold label, and agreement between models is
not correctness: four models can agree and all be wrong.

### Decision: `mistral-small:latest`

Decided on 12 December 2026, after the comparison above.

- **It is a different vendor from the quality gate.** Selection is a second
  check on papers the gate already admitted. DIPT's rule is that a checker
  must not share a vendor with what it checks, because a model from the same
  family shares the blind spots it is meant to catch. The gate runs
  `qwen3.6:35b-a3b`, so selection on qwen3.6 would break that rule.
- **It agreed with the majority on all 20 keep or exclude decisions**, the
  only model to do so. It differed from qwen3.6 only on paper 1135, and it
  correctly excluded paper 1747 and kept paper 1922, the two papers gemma3 got
  wrong.
- **It never gave an unusable answer.**
- **The cost is time, and it is affordable.** About 16 seconds a paper against
  qwen3.6's 6: a weekly fetch of 100 papers takes under half an hour, and the
  483-paper backlog about 2 hours, overnight.

`qwen3.6:35b-a3b` is the fallback if speed ever matters more than
independence. Switch in the dashboard (Settings, Agent models) or with
`MODEL_SELECTION` in `.env`; no code changes.

## The threshold is the real lever

The model choice changes the keep or exclude outcome on at most 2 of 20
papers. The threshold changes it on 7 to 13:

| Threshold | qwen3.6 keeps | gemma3 keeps | mistral-small keeps | llama3.1 keeps |
|---|---:|---:|---:|---:|
| `se_adjacent` (default) | 18 of 20 | 19 | 19 | 18 |
| `core_se` | 11 of 20 | 10 | 7 | 13 |

Before selection existed, the gate admitted all 20. At the default threshold,
selection removes 2 of them, about 10%. The review estimated that about half
of what DIPT reported was not really Software Engineering; at `core_se`,
qwen3.6 removes 9 of 20, which is closer to that estimate.

### Decision: keep `se_adjacent`

Decided on 12 December 2026. `core_se` is closer to the review's estimate,
but on this evidence it is not a reliable line to cut at:

| Threshold | All four models agree on keep or exclude | Pairwise agreement |
|---|---:|---:|
| `se_adjacent` | 16 of 20 | 17 to 19 of 20 |
| `core_se` | 10 of 20 | 13 to 16 of 20 |

At `core_se`, whether half the papers are kept depends on which model reads
them, not on the papers. The line between `core_se` and `se_adjacent` is
exactly where models disagree most, so cutting there would exclude papers
largely at random, and an excluded paper is never seen by anyone.

`se_adjacent` removes what every model calls general computer science or not
Software Engineering, which is the clear part of the review's complaint. The
finer distinction is not thrown away: every paper's grade is stored and shown
on its page on the website and in the dashboard, so a reader can see at a
glance which papers are core Software Engineering and which are adjacent.

Revisit this once `eval/selection_gold.csv` has human labels (below). If the
labels show the models are accurate at the `core_se` line, set
`SELECTION_THRESHOLD=core_se` in `.env`. It applies to papers selected from
then on; papers already approved are not re-judged.

### Decision: an SE-adjacent paper also needs a substantial SE share

Decided on 15 December 2026, after a review of what selection had actually
done in production.

Graded on the grade alone, selection excluded **none** of the first 245
papers. The model also records how much of each paper is Software Engineering
(`se_extent`: none, minor, substantial, main focus), and that field told a
different story:

| Grade | SE share | Papers |
|---|---|---:|
| `core_se` | main focus | 73 |
| `se_adjacent` | substantial | 76 |
| `se_adjacent` | minor | 96 |

The 96 "adjacent, minor" papers included GPU kernel extraction, a security
study of cryptocurrency-miner firmware, LLM agents in capture-the-flag
contests, knowledge tracing in education and hardware (RTL) generation: the
"not really Software Engineering" the review described. 96 of 245 is 39%,
close to the review's estimate of about half.

The rule is now: keep a paper graded `core_se`, or graded `se_adjacent` with
a Software Engineering share of at least `substantial`. The share is a
setting, `SELECTION_ADJACENT_MIN_EXTENT`; `minor` restores the old behaviour.
It uses a judgement the model already makes, so it costs no model time, and
it is the same model's own reading of the paper, not a second opinion.

It was applied to the papers already selected with
`python -m scripts.apply_selection_rule`: 96 papers, 62 of them published,
moved to `excluded`. Nothing was deleted; their summaries and scores stay in
the database, they are listed on the website's Selection page with their
reason, and each can be restored from the dashboard. The moves are recorded
in `runs/selection-rule-20261215-183839.csv`, and
`python -m scripts.apply_selection_rule --revert <that file>` undoes them
all. A paper whose latest decision is a person's is never touched.

This is still a model's judgement. The gold labels below are what will show
whether the share is read reliably.

## Fixing the source, not just filtering it

Selection removes papers that should not have entered. The better fix is to
let fewer of them in. The OpenAlex source fetches only from 14 verified
Software Engineering journals, so its papers are on topic by construction,
yet before this release it had produced no approved paper at all: 127 of its
papers were stored with no PDF link, because the fetcher asked OpenAlex for
only one of the three places a link can be. Fetching all three raised link
coverage from 33% to 100% against the live API, and journal papers stuck
without a PDF fell from 146 to 22. Those papers now reach selection with
their full text.

All 30 papers approved before this release came from arXiv cs.SE, a category
authors choose for themselves.

## What is still unknown: accuracy

None of the above is accuracy, because nobody has yet said which grade each
paper should get. That needs a person, and it is the most useful thing the
research group can do to trust the selection.

`eval/selection_gold.csv` lists the same 20 papers compared above, with an
empty `gold_class` column. To measure accuracy:

1. Fill in `gold_class` for each paper with one of `core_se`, `se_adjacent`,
   `general_cs` or `not_se`. Add a note where the call was hard. Two people
   labelling independently, then agreeing, is better than one.
2. Run `python -m scripts.eval_selection --gold`. It grades exactly the papers
   in the file, whatever their status now, and adds accuracy and a confusion
   matrix to the report.
3. If another model is clearly more accurate, switch to it as described above,
   and update this document.

`--write-gold` refuses to overwrite a file that has labels in it.

## Reproducing this

```
python -m scripts.eval_selection --sample 20
```

The draw is seeded (`--seed 20260101`) but taken from papers currently at
`parsed`, so it changes as the pipeline moves papers on. The fixed set is the
gold file; use `--gold` to compare models on it at any time. The full log of
this run is `runs/eval_selection_20.log` on the research machine.

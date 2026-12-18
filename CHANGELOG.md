# Changelog

## December 2026: handover release

Changes made after the final review with Tony and Michael, on branch
`pre-handover-improvements`.

### Selection

- A graded Software Engineering classifier runs on the full text after parse
  and grades each paper core SE, SE-adjacent, general computer science or not
  SE. Papers below the threshold are excluded with their reason, never
  deleted, and can be restored from the dashboard. Every judgement is kept.
- Four models from four vendors were compared on 20 randomly drawn papers.
  Selection now runs on `mistral-small:latest`, a different vendor from the
  quality gate it double-checks, and the only model that matched the majority
  on every keep or exclude decision. The threshold stays at `se_adjacent`: at
  `core_se` the models agree on only 10 of 20 papers. The threshold is a
  setting, `SELECTION_THRESHOLD`. Results and reasoning are in
  `docs/SELECTION.md`.
- An SE-adjacent paper is kept only when Software Engineering is a
  substantial share of it (`SELECTION_ADJACENT_MIN_EXTENT`). Graded on the
  grade alone, selection had excluded none of 245 papers; 96 of them were
  "adjacent" with only a minor SE share. Applied to existing papers on
  15 December 2026: 96 moved to excluded, 62 of them from the website,
  reversibly (`scripts/apply_selection_rule.py --revert`).
- Papers published before selection existed were graded without changing
  their status (`scripts/grade_published.py`), so every paper on the website
  shows its grade.
- `eval/selection_gold.csv` lists the same 20 papers, ready for a person to
  label, and `scripts/eval_selection.py --gold` grades exactly those papers.
- The OpenAlex source, filtered to 14 verified SE journals, had produced no
  approved paper, because 127 of its papers were stored without a PDF link.
  Link coverage rose from 33% to 100% against the live API, and journal papers
  stuck without a PDF fell from 146 to 22.
- Even then, no journal paper was ever processed: every stage took arXiv
  papers first, and hundreds were always waiting. All 190 approved papers on
  15 December were arXiv preprints, with 198 journal papers queued. Journal
  papers now go first, then arXiv, newest first within each.
- Papers already stored from another source, usually a preprint and its
  journal version, are refused at insert. Five existing pairs were marked.

### Summaries

- Long papers are split into sections, each section is digested, and the
  notes are combined into the same four-part summary. The median paper is now
  summarised from 84% of its text instead of 32%; the reference list is
  skipped. Coverage is recorded for every summary.
- A summary missing any of its four sections is refused.
- A second, one-page detailed summary for every paper with full text,
  beside the four-part one: overview, background and problem, approach,
  study design and data, results with the paper's numbers, limitations and
  practical takeaways. It describes the paper only, with no score. Written by
  the new `detail` stage into its own table (migration 004), and shown on the
  website under a Short / Detailed switch and in the dashboard.
- Very large papers are read in full. When the section notes of a long paper
  are too long for one model call, they are condensed in rounds, in document
  order, before the summary is written. Before this, Ollama would silently
  drop the opening of the notes, usually the problem and the method.
- Add a paper from the dashboard: an arXiv link, a DOI or an uploaded PDF.
  It is recorded as a person's selection decision, so it cannot be excluded,
  and every stage takes it ahead of the backlog.

### Scores

- Industrial relevance is scored with an analytic rubric: five anchored
  questions (problem, evidence, actionability, breadth, adoption cost), each
  0 to 2, summed by DIPT, with the breakdown in the rationale. Asked for one
  number, the model put 52% of papers at exactly 6. On a 12-paper trial the
  spread almost doubled (0.89 to 1.60). Every published paper was re-scored,
  keeping the old scores in a CSV, and re-checked by QA. Across the 142
  approved papers the range went from 5 to 7.5 to 1 to 10 and the spread
  from 0.72 to 1.49; QA flagged none of the new scores.
- `eval/relevance_gold.csv` and `scripts/eval_relevance.py` set up the
  planned 40-paper validation by two people, reported as Krippendorff's
  alpha.

- Technology Readiness Level, 1 to 9, with quoted evidence, assessed separately
  from the relevance score and stored in its own table.
- The website and dashboard compare the two scores: rank correlation, labelled
  indicative below 30 papers, and the papers where they disagree most.

### Volume

- A `batch` stage ingests a large window of papers and tags them, with
  progress, an estimate from measured speed, and a ranking within the batch.
- The schedule keeps processing a backlog between fetches after a rest, and
  stops if a cycle makes no progress.

### Website

- Every summarised paper is published with its review state, both scores, its
  selection grade and its summary coverage. New pages: Scores, Selection, and
  How it works.
- A feedback form on every paper, through Netlify Forms. The machine imports
  submissions, and a local model proposes a category for each, without any
  ability to change papers or scores.
- The machine builds the site and uploads it to Netlify, at most every 48
  hours (`PUBLISH_MIN_INTERVAL_HOURS`). Uploading after every cycle used up
  the free plan's monthly deploy allowance in four days; deploys were then
  refused from 16 December 2026 until it resets on 11 January 2027. That
  refusal was reported as a bad token; it now shows Netlify's own reason.
- From 19 December 2026 the site is hosted on GitHub Pages instead, at
  https://timothyvictor1.github.io/dipt-site/, from its own public repository
  (`GITHUB_PAGES_REPO`). GitHub does not charge per update, so the machine
  publishes after every cycle again. Each publish replaces the repository's
  branch with one commit of generated files, and the build id is derived from
  the site's code, so only pages whose papers changed differ between
  publishes. The feedback button now opens a prefilled GitHub issue, which
  the `feedback` stage imports (it only reads issues). Netlify remains
  supported when the setting is empty, and its older feedback is still
  imported.

### Stability

- A failed stage no longer stops the rest of the cycle or the site export.
  Every stage, scheduled or manual, is recorded in `stage_runs`.
- Transport errors from the model server, including timeouts during a model
  load, are retried instead of crashing a cycle.
- Model loading has its own timeout, separate from generation.
- Only one model is loaded at a time. With Ollama 0.40, loading a 70B model
  while another was resident stalled indefinitely.
- The schedule resumes after a reboot through two sign-in tasks.
- QA is told today's date. Without it the QA model assumed its training
  cut-off was today and failed a 2026 paper for citing "future" events from
  2024 to 2026.
- A real website upload is recorded in Stage health as `ok` with its file
  count. It was recorded as `empty`, which reads as "Netlify is not
  configured".
- A scheduled cycle no longer fails after the first successful fetch. The
  stored fetch time has no time zone and could not be compared with the
  current time.
- Verified end to end on 14 December 2026: one scheduled cycle of 25 papers
  ran every stage with no failure, approved 24 papers and published them.

### Security

- The dashboard requires a password (salted scrypt hash, lockout after
  repeated failures), fails closed without one, and listens on the machine
  only; remote access is through Tailscale.
- Paper text aimed at AI reviewers is flagged for a person.
- The configuration template no longer carries a real password.

### Data

- New tables live in a `dipt_app` schema owned by the application role, so no
  database superuser is needed. Migration 001 is superseded by 002.

## October 2026

Four-vendor model assignment measured across eight models; reproducible,
seeded judgements with provenance records; head-and-tail reading of papers;
public site rebuilt on the OpenAlex design language; correctness fixes from a
full audit.

## September 2026

Summarisation, scoring and QA agents; pipeline orchestration and streaming;
operator dashboard; automated scheduler; static site; per-paper share posts;
per-stage model overrides; on-demand model downloads.

## June 2026

First pipeline: fetch, parse and categorise agents.

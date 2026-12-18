# Architecture

How DIPT is put together, and the few rules that keep it working. Read this
before changing code.

## The one rule

**A paper's `status` column is the only coordination between stages.** Each
stage reads papers in one status and moves each one it finishes to the next.
Nothing else is shared: no queue, no lock table, no state held in memory across
stages. That is what makes every stage restartable, makes a crash lose nothing
but the paper in hand, and lets a failed stage leave the stages after it
unaffected. Keep it that way.

## Statuses and stages

```
                 fetch                parse                 select
 (source) ───────────────> fetched ───────────> parsed ───────────────> selected
                   │                    │        no_pdf ─────┘    └───> excluded
                   │                    └──────> no_text
                   └──> (rejected at the gate: never stored)

            categorise                summarise              score
 selected ─────────────> categorised ───────────> summarised ───────> scored

          qa                              trl, detail (any summarised paper)
 scored ─────> approved                   write their own tables, never a status
        └───> stays scored + qa_flag
```

| Status | Meaning | Next stage |
|---|---|---|
| `fetched` | Stored after passing the title-and-abstract gate | parse |
| `parsed` | Full text extracted | select |
| `no_pdf` | No downloadable PDF; carried on the abstract | select |
| `no_text` | PDF had too little text | none |
| `selected` | Graded close enough to Software Engineering | categorise |
| `excluded` | Graded too far from Software Engineering; kept with the reason | none |
| `categorised` | Has 1 to 3 categories | summarise |
| `summarised` | Has a four-part summary | score, trl, detail |
| `scored` | Has a relevance score | qa |
| `approved` | Passed QA | none |
| `duplicate` | Same paper already stored from another source | none |

`rejected` exists for historical rows; the gate now refuses a paper before it
is stored at all.

A paper a person added from the dashboard, or restored after selection
excluded it, carries a human selection decision. Every stage takes such
papers first, ahead of the backlog. This is ordering inside the status
queries, not a separate queue: the status column is still the only
coordination.

A paper with an open QA flag is held back from QA until a person resolves the
flag in the dashboard's QA queue. That includes a paper flagged at parse time
for text aimed at an AI reviewer, so such a paper cannot be approved without a
human having looked at it.

## Code layout

| Path | What lives there |
|---|---|
| `dipt/agents/` | One class per stage. No global state. |
| `dipt/agents/llm_client.py` | The single model boundary. Every model call goes through `chat()`. |
| `dipt/database/repository.py` | All SQL, every statement parameterised. No SQL anywhere else in `dipt/`. |
| `dipt/database/connection.py` | Connection pool; sets the search path to `public,dipt_app`. |
| `dipt/pipeline.py` | Wiring and the command line. |
| `dipt/scheduler.py` | One scheduled cycle, with each stage isolated and recorded. |
| `dipt/sources/` | arXiv and OpenAlex fetchers. |
| `dipt/text_sections.py` | Splits a paper into sections for summarisation. |
| `dipt/agents/note_reducer.py` | Condenses a very large paper's section notes so they fit one model call. |
| `dipt/manual_ingest.py` | Adds one paper a person chose: arXiv link, DOI or uploaded PDF. |
| `dipt/site_export.py` | Writes the website's data files. |
| `dipt/site_publish.py` | Builds the website and publishes it to GitHub Pages (or Netlify). |
| `dipt/feedback.py` | Feedback validation, and import from GitHub issues and Netlify. |
| `dipt/auth.py` | Dashboard password hashing and lockout. |
| `dipt/injection.py` | Detects text in a paper aimed at an AI reviewer. |
| `dashboard/` | The Streamlit operator console, the run launcher and the schedule daemon. |
| `scripts/` | One-off and operational commands. |
| `website/` | The static Next.js public site. |
| `migrations/` | Additive SQL for the `dipt_app` schema. |

## The model boundary

Every model call goes through `OllamaClient.chat()`. Retries, timeouts, model
loading, automatic download of a missing model, JSON mode and seeding live
there once. Put model-level behaviour there, never in an agent.

Three behaviours matter in production:

- **Loading is separate from generating.** Before a model's first request the
  client loads it with an empty prompt under a 45 minute timeout. Generation
  then has its own 15 minute ceiling. A cold load of a 70B model was measured
  at over 15 minutes and used to exhaust the generation timeout.
- **Transport errors are retried.** Read timeouts, refused connections and
  dropped responses from the HTTP layer are retried with backoff and, if they
  persist, raised as `LLMRequestError`, which every agent handles. Before this,
  one timeout during a model load could stop a whole cycle.
- **Judgements are reproducible.** Scoring, summarisation, selection, TRL and
  feedback sorting run at temperature 0 with a fixed seed, and record their
  generation parameters through `dipt/provenance.py`.

## Models

| Stage | Default model | Vendor |
|---|---|---|
| quality gate | `qwen3.6:35b-a3b` | Alibaba |
| selection | `mistral-small:latest` | Mistral |
| categorise | `qwen3.6:35b-a3b` | Alibaba |
| summarise, per section | `qwen3.6:35b-a3b` | Alibaba |
| summarise, combine | `llama3.1:70b` | Meta |
| score | `deepseek-r1:70b` | DeepSeek |
| qa | `gemma3:27b` | Google |
| trl | `gemma3:27b` | Google |
| detail, section notes and the page | `qwen3.6:35b-a3b` | Alibaba |
| feedback | `qwen3.6:35b-a3b` | Alibaba |
| promote | `qwen3.6:35b-a3b` | Alibaba |

Defaults are in `dipt/config.py`; `.env` overrides them; an override saved in
the dashboard (`config/model_overrides.json`) wins over both.

**Checkers do not share a model family with what they check.** QA checks the
summariser's output, so it runs on a different vendor; on one family the
checker shares the blind spots of the thing it checks. This was measured: on
`gemma3`, QA caught a summary that called Foundation Models "Feature Models",
which 28 papers of same-family QA had missed. TRL is a second reading of the
same summary as the relevance score, so it also runs on a different family.

## Storage

PostgreSQL database `dipt`, application role `dipt_user`.

The six original tables in schema `public` (`papers`, `summaries`, `scores`,
`categories`, `paper_categories`, `qa_flags`) are owned by `postgres`, and the
application role cannot create tables in `public`. It can create a schema of
its own, so everything added since lives in `dipt_app`, owned by `dipt_user`:

| Table | Holds |
|---|---|
| `fetch_log` | One row per scheduled fetch, for the next fetch window |
| `stage_runs` | Every stage execution: outcome, counts, error, duration |
| `selection_decisions` | Every selection judgement ever made, never overwritten |
| `summary_runs`, `summary_sections` | How each summary was made, and from how much of the paper |
| `trl_assessments` | Technology Readiness Level with evidence and rubric version |
| `detailed_summaries` | The one-page detailed summary of each paper, append-only |
| `batches`, `batch_papers` | Ingested batches and their papers |
| `paper_feedback`, `feedback_reviews` | Reader feedback and the proposed reading of it |

Foreign keys from `dipt_app` into `public.papers` work because `dipt_user`
holds REFERENCES on that table. The connection pool sets the search path to
`public,dipt_app`, so SQL names tables without a schema.

A few things are files under `config/` rather than tables, from before the
`dipt_app` schema existed: edited prompts (`agent_prompts/`), model overrides,
drafted share posts, and provenance records (append-only JSON Lines). They
work; leave them unless there is a reason to move them.

Extracted text is stored as files under `TEXT_DIR`, with the path in
`papers.full_text_path`.

## The scheduled cycle

`dipt/scheduler.py` runs fetch, parse, select, categorise, summarise, score,
qa, trl, detail and feedback, then exports the site data and publishes the site. Each
stage runs inside a tracked wrapper that records it in `stage_runs` and
contains any failure, so a failing stage does not stop the stages after it.
The exit code is 1 if any stage failed, so a partly broken cycle is never
reported as a success. Publishing runs only after a successful export.

The schedule daemon (`scripts/scheduler_daemon.py`) runs a full cycle once
per interval. If papers are still waiting afterwards, it rests and runs a
process-only cycle without fetching, so a large batch is worked through in
hours rather than one capped cycle a day. If a process-only cycle leaves the
backlog no smaller, it stops draining and waits for the interval.

## The website

`website/` is a static Next.js export: no server, no database. The data is
built in from `website/data/*.json`, which `dipt/site_export.py` writes. The
research machine builds the site after each cycle and pushes it to its own
GitHub Pages repository (`GITHUB_PAGES_REPO`), as one commit that replaces the
last. Netlify is still supported when that setting is empty.

The research machine is deliberately not reachable from the internet, so
feedback is stored by the host and pulled in by the `feedback` stage. On
GitHub Pages the reader files a prefilled issue in the site repository; on
Netlify the form posts to Netlify Forms (`public/__forms.html`). Both end in
`paper_feedback`.

## Security model

- **The dashboard** listens on 127.0.0.1 only and is reached through Tailscale
  serve, so only devices in the private tailnet can reach it, and they still
  need the password. It fails closed with no password configured.
- **PostgreSQL** accepts connections from the machine itself only.
- **Feedback** is untrusted text from the public. It is validated and stripped
  in one place (`dipt/feedback.py`), shown in the dashboard as plain text, and
  the agent that reads it is given a store with exactly two operations, so it
  cannot touch papers, summaries or scores whatever a comment says.
- **Paper text** is checked at parse time for wording aimed at AI reviewers,
  and flagged for a person.
- **Secrets** live only in `.env`, which git ignores: the database password,
  the Netlify token and the dashboard password hash.

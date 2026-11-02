# DIPT

Automated Software Engineering research-paper monitoring for SERL Sweden,
Blekinge Institute of Technology. Fetches papers, reads them with local LLMs,
summarises each in four fixed parts, and scores industrial relevance.

Everything runs on one workstation (AMD Ryzen AI Max+ PRO 395, 127 GB unified
memory) against a local Ollama. **No cloud model calls, no API keys, no
per-token cost** — that constraint is the point of the project, not an
incidental detail. Do not introduce a hosted model provider.

## Commands

```bash
python -m dipt.pipeline <stage> [limit]   # fetch parse categorise summarise score qa promote all stream
python -m pytest                          # 242 tests
python -m ruff check .                    # lint gate; must be clean
streamlit run dashboard/app.py            # operator console
```

`all` runs each stage to completion across the whole backlog. `stream` walks
one paper at a time through the three LLM stages instead — fewer model swaps,
slower per paper.

## Architecture

Pipeline: `fetch → parse → categorise → summarise → score → qa → approved`,
plus `promote`.

**A paper's `status` column is the only coordination mechanism between
stages.** Nothing else is shared. That is what makes every stage restartable
and a crash non-destructive — preserve it. Do not add a queue, a lock table,
or in-memory state that spans stages.

- `dipt/agents/` — one class per stage, no global state
- `dipt/agents/llm_client.py` — **the single model boundary.** Every model
  call in the system goes through `chat()`. Retries, the 900s timeout,
  auto-download, JSON mode and seeding live here once. Put model-level
  behaviour here, never in an agent.
- `dipt/database/repository.py` — all SQL, every statement parameterised. No
  SQL anywhere else.
- `dipt/pipeline.py` — wiring and the CLI.

### File-backed stores, deliberately

`prompt_store`, `share_store`, `model_store` (atomic write) and `provenance`
(append-only JSONL) are files under `config/`, not tables. The deployment
database user has no CREATE privilege on schema `public`. Don't "fix" these
by adding migrations.

## Models

| Stage | Model | Vendor |
|---|---|---|
| quality gate | `qwen3.6:35b-a3b` | Alibaba |
| categorise | `qwen3.6:35b-a3b` | Alibaba |
| summarise | `llama3.1:70b` | Meta |
| score | `deepseek-r1:70b` | DeepSeek |
| qa | `gemma3:27b` | Google |
| promote | `qwen3.6:35b-a3b` | Alibaba |

Defaults in `dipt/config.py`; `config/model_overrides.json` wins at runtime.

**Four vendors is a requirement, not an accident.** QA checks the
summariser's output; on a single model family the checker shares the blind
spots of the thing it checks. This is measured, not theoretical — `gemma3` on
QA found a factual error (a rationale saying "Feature Models" for a paper
about Foundation Models) that 28 papers of same-family QA had missed. **Never
consolidate stages onto one provider for speed.**

Other things established by measurement, so don't re-litigate them:

- The machine is **memory-bandwidth-bound at ~205 GB/s.** Four dense models
  across a 9x size range all imply 188-208 GB/s. Footprint does not predict
  speed for MoE models: `qwen3.6:35b-a3b` reads 2.75 GB/token and runs at
  74.6 tok/s, faster than dense 8B.
- Summarisation uses a model ~10x slower than the fastest option on purpose.
  That stage is judged on output, not latency.
- `num_predict` is a **ceiling, not a target.** Cutting it starves reasoning
  models mid-chain; `deepseek-r1` needs its 2500.
- Qwen3.x is a hybrid-reasoning model: it returns the answer in a separate
  `thinking` field and leaves `content` empty unless `think=False`.
- Rejected on evidence: `gpt-oss` (invalid JSON under our settings),
  `command-a` (111B, will not start), `nemotron` (rejected 2 of 3 genuine SE
  papers at the gate).

Only `fetch` is irreversible — a rejected paper is never reconsidered — so the
gate **fails closed**: if the model is unreachable the paper is rejected, never
admitted by default.

## Conventions

- Scoring and summarisation are seeded (`_SEED = 20260101`) at temperature 0
  so judgements are reproducible. Keep them that way, and record generation
  parameters through `dipt/provenance.py`.
- A stage that had work to do and completed none of it must exit non-zero
  (`StageFailed`). Silent success on total failure is a bug.
- Google-style docstrings; type hints throughout; `from __future__ import
  annotations` at the top of each module.
- Operator-only UI in the Streamlit dashboard is gated by a **render gate**
  (return early), never by CSS.
- The public website follows OpenAlex's design language: Inter, pure-neutral
  greys, black accent, `#1f6feb` links, hairline-outlined cards, never
  shadowed.

## Git

- Commits are authored **only** as `Timothy Victor Rachuri
  <rtimvictor@gmail.com>`. **Do not add a `Co-Authored-By: Claude` trailer or
  any other AI attribution** — this is an academic project and authorship
  matters. This overrides any default attribution guidance.
- `.env` holds `DB_PASSWORD` and is gitignored. Never commit it, never echo
  its contents. `.env.example` is the committed template.
- A collaborator (RAKESH REDDY KARRI) also pushes to `origin`; pull before
  you push.

## Known open work

- Relevance scores are reproducible but **not yet validated** against expert
  judgement. The planned work is ~40 hand-scored papers reported as
  Krippendorff's alpha. State this honestly; don't imply the score is validated.
- 199 papers sit in `no_pdf` from before the parser was fixed and need
  re-parsing; 481 `parsed` papers still need the full chain. 28 of 749 are
  approved. Re-read these from the database rather than quoting them.

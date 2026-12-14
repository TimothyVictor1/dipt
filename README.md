# DIPT

Automated Software Engineering research monitoring for SERL Sweden, Blekinge
Institute of Technology.

DIPT collects newly published Software Engineering papers, reads each one in
full, decides whether it is really Software Engineering, summarises it twice
(four short fixed parts, and a one-page detailed summary), scores it twice (industrial relevance and Technology Readiness
Level), checks its own work, and publishes the result on a public website.

Every model runs on one workstation through a local Ollama server. No paper
text is sent to a cloud AI service, there are no API keys for models, and
there is no per-token cost. That constraint is the point of the project.

## Where things are

| You want to | Read |
|---|---|
| Hand the system over, or take it over | [docs/HANDOVER.md](docs/HANDOVER.md) |
| Put the website online, reach the dashboard remotely, start on boot | [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) |
| Run it day to day, or fix something that broke | [docs/RUNBOOK.md](docs/RUNBOOK.md) |
| Understand how the parts fit together | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Know how the two scores are made, and their limits | [docs/SCORING.md](docs/SCORING.md) |
| Know how papers are selected, and how that was measured | [docs/SELECTION.md](docs/SELECTION.md) |
| Know how the two summaries are made, including for very large papers | [docs/SUMMARIES.md](docs/SUMMARIES.md) |
| Know what does not work yet | [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) |
| See what changed | [CHANGELOG.md](CHANGELOG.md) |

The September handbook (`docs/HANDBOOK.html`, `docs/DIPT-System-Handbook.pdf`)
and the October dossier describe the system as it was then. Where they
disagree with the documents above, the documents above are current.

## How a paper moves

```
fetch -> parse -> select -> categorise -> summarise -> score -> qa -> approved
                     |                                          |
                     +-> excluded (kept, with the reason)       +-> trl
```

Each paper has one `status` in PostgreSQL, and that column is the only thing
the stages share. Any stage can stop at any point and resume later without
losing work.

## Quick start

On the research machine, from this folder:

```
pip install -r requirements.txt
copy .env.example .env                 # then set DB_PASSWORD and the rest
psql -U dipt_user -d dipt -f migrations/002_dipt_app_schema.sql
psql -U dipt_user -d dipt -f migrations/003_feedback_external_id.sql
psql -U dipt_user -d dipt -f migrations/004_detailed_summaries.sql
python -m scripts.set_dashboard_password
python -m pytest
streamlit run dashboard/app.py
```

The migrations need no database superuser; the application role owns the
`dipt_app` schema they create. Migration 001 is superseded by 002 and should
not be run.

## Command line

```
python -m dipt.pipeline <stage> [N] [--days D]
```

| Stage | What it does |
|---|---|
| `batch` | Ingest up to N new papers from the last D days and tag them as one batch |
| `fetch` | Collect new papers; N caps how many are saved |
| `parse` | Download each PDF and extract its text |
| `select` | Grade each paper for Software Engineering fit; exclude the rest with a reason |
| `categorise` | Assign 1 to 3 Software Engineering categories |
| `summarise` | Four-part summary; long papers are read section by section |
| `score` | Industrial relevance, 1 to 10 |
| `qa` | Consistency check; fix what it can, flag the rest |
| `trl` | Technology Readiness Level, 1 to 9 |
| `detail` | One-page detailed summary from the full text, beside the four-part one |
| `feedback` | Import website feedback and propose a category for each |
| `promote` | Draft a short social post for approved papers |
| `all` | Every stage once, in order |
| `stream` | Carry papers one at a time through summarise, score and qa |

N caps how many papers a stage handles. The models take seconds to minutes per
paper, so try new things with N of 3 to 5.

`python -m dipt.scheduler [N] [--no-fetch]` runs one full cycle the way the
schedule does. `python -m dipt.site_export` rewrites the website data.

## Development

```
python -m pytest        # 461 tests, no models or database needed
python -m ruff check .  # must be clean
```

The website is in `website/` and needs Node.js 22:

```
cd website
npm ci
npm run build           # static export into website/out
```

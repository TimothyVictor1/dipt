# Handover

For Professor Tony Gorschek, Michael, and whoever runs DIPT next.

## What you are getting

- **The research machine**, an HP Z2 Mini with 127 GB of memory, which runs
  everything: the database, the language models through Ollama, the pipeline,
  and the operator dashboard.
- **A public website** on Netlify, rebuilt by the machine after every cycle,
  listing every summarised paper with both scores, the papers the selection
  left out and why, the comparison between the two scores, and a feedback
  form on every paper.
- **An operator dashboard** you can open from your phone or laptop anywhere,
  over Tailscale, behind a password. From it you can start runs, change the
  model each stage uses, edit the prompts, read feedback, restore excluded
  papers and see the health of every stage.
- **This repository**, with the code, 420 automated tests, and these documents.

## Accounts the group should own

Several things are currently tied to a student. Move them to the group before
the project ends, or the system will stop working when a student account
closes.

| What | Now | Should be | How |
|---|---|---|---|
| GitHub repository `TimothyVictor1/dipt` | A student's account, **public** | A SERL or BTH organisation | GitHub, Settings, Transfer ownership. Consider making it private. |
| Netlify account | Created during deployment | An account the group keeps | Netlify, Team settings, invite members, transfer ownership |
| Tailscale account | Created during deployment | Tony's | Tony creates it and signs in the machine; see DEPLOYMENT.md |
| Windows sign-in on the machine | `sepro` | An account the group controls | Windows settings; then reinstall the sign-in tasks under it |
| `CONTACT_EMAIL` in `.env` | A student address | A group address | Edit `.env`. It is sent to arXiv and OpenAlex as a courtesy contact. |

## Secrets and where they live

All in `.env` on the research machine, which git ignores. Nothing secret is in
the repository.

| Secret | Purpose |
|---|---|
| `DB_PASSWORD` | The application's database password |
| `NETLIFY_API_TOKEN` | Publishing the site and reading website feedback |
| `DASHBOARD_PASSWORD_HASH` | A hash of the dashboard password, never the password itself |

## Things to do now

1. **Rotate the database password.** The live password was committed in an
   old version of `.env.example`, and the repository is public, so it is in
   the published history. PostgreSQL accepts connections only from the machine
   itself, so it cannot be used from outside, but rotate it anyway. As the
   application role, in psql:
   `ALTER ROLE dipt_user PASSWORD '<new password>';` then update
   `DB_PASSWORD` in `.env` and restart the dashboard.
2. **Set the dashboard password**, if not done:
   `python -m scripts.set_dashboard_password`.
3. **Follow DEPLOYMENT.md** to finish Netlify, Tailscale and the sign-in tasks.
4. **Turn on the schedule** in the dashboard.

## Things worth doing next

In rough order of value:

1. **Label the selection sample.** Fill in the `gold_class` column of
   `eval/selection_gold.csv` (20 real papers) with your own judgement, then
   run `python -m scripts.eval_selection --sample 20`. That turns the
   selection's model comparison from agreement into accuracy, and tells you
   whether it really keeps only Software Engineering papers.
2. **Validate the relevance score.** Score about 40 papers by hand and compare
   with the model, reported as Krippendorff's alpha. Until then the score is
   reproducible but not validated, and should be described that way.
3. **Act on feedback.** The Feedback view in the dashboard collects what
   readers say; patterns there are the best guide to what to change.
4. **Let QA read the paper.** QA now checks a summary against the title, not
   the paper. Reading the full text would catch fluent but wrong summaries,
   at a cost in model time.

See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) for everything else.

## Before upgrading anything

- **Ollama.** The upgrade to 0.40 changed how models load: a 70B model stalls
  if another model is resident, which DIPT now works around. After any Ollama
  upgrade, run one stage with a small number and watch Stage health before
  leaving the schedule on.
- **Models.** Changing a model is a dashboard setting, but test it on a few
  papers first, and keep QA and TRL on a different vendor from the models
  they check.
- **Python packages and Node.js.** Run `python -m pytest` and build the
  website after upgrading.

## Where to start reading

1. [README.md](../README.md), two minutes.
2. [ARCHITECTURE.md](ARCHITECTURE.md), the rules that keep it working.
3. [RUNBOOK.md](RUNBOOK.md), when something breaks.

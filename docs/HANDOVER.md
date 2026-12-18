# Handover

For Professor Tony Gorschek, Michael, and whoever runs DIPT next.

## What you are getting

- **The research machine**, an HP Z2 Mini with 127 GB of memory, which runs
  everything: the database, the language models through Ollama, the pipeline,
  and the operator dashboard.
- **A public website** on GitHub Pages, at
  https://timothyvictor1.github.io/dipt-site/, rebuilt by the machine after
  every cycle, listing every summarised paper with its short summary and a
  one-page detailed summary, both scores, the papers the selection left out
  and why, the comparison between the two scores, and a feedback button on
  every paper (it opens a GitHub issue the machine imports).
- **An operator dashboard** you can open from your phone or laptop anywhere,
  over Tailscale, behind a password. From it you can add a paper of your own
  (a link or a PDF, any length), start runs, change the model each stage uses, edit the prompts, read feedback, restore excluded
  papers and see the health of every stage.
- **This repository**, with the code, 461 automated tests, and these documents.

## Accounts the group should own

Several things are currently tied to a student. Move them to the group before
the project ends, or the system will stop working when a student account
closes.

| What | Now | Should be | How |
|---|---|---|---|
| GitHub repository `TimothyVictor1/dipt` | A student's account, **public** | A SERL or BTH organisation | GitHub, Settings, Transfer ownership. Consider making it private. |
| GitHub repository `TimothyVictor1/dipt-site` (the website) | A student's account, public, served by GitHub Pages | The same organisation | Transfer it too, then set `GITHUB_PAGES_REPO` and `SITE_BASE_URL` in `.env` to the new owner; the address becomes `<org>.github.io/dipt-site`. It must stay public for Pages and feedback. |
| Netlify account | A project account; hosted the site until December 2026 and still holds older feedback | Close it once that feedback is imported, or keep it as a fallback host | Netlify, Team settings |
| Tailscale account | A project account created for DIPT | Tony's, or the group's | Invite members from the admin console, or sign the machine in to the new account and run `tailscale serve --bg 8501` again; see DEPLOYMENT.md |
| Windows sign-in on the machine | `sepro` | An account the group controls | Windows settings; then reinstall the sign-in tasks under it |
| `CONTACT_EMAIL` in `.env` | A student address | A group address | Edit `.env`. It is sent to arXiv and OpenAlex as a courtesy contact. |

## Secrets and where they live

All in `.env` on the research machine, which git ignores. Nothing secret is in
the repository.

| Secret | Purpose |
|---|---|
| `DB_PASSWORD` | The application's database password |
| `NETLIFY_API_TOKEN` | Reading feedback left on the old Netlify site |
| `GITHUB_PAGES_TOKEN` | Optional: pushing the website. Empty means the machine's own git login is used |
| `DASHBOARD_PASSWORD_HASH` | A hash of the dashboard password, never the password itself |

## Things to do now

Done on 12 December 2026: the database password was rotated (the old one,
which is in the public history, is refused), the dashboard password is set,
the site went live (on Netlify, since moved to GitHub Pages at
https://timothyvictor1.github.io/dipt-site/), and the dashboard is served over
Tailscale only, at https://sedevice.tail584a51.ts.net.

1. **Give the professor access to the dashboard.** Invite them from the
   Tailscale admin console, or move the Tailscale account to them (see the
   table above). They install the Tailscale app, sign in, and open the address.
2. **Rotate again whenever someone leaves.** In psql, as the application role:
   `ALTER ROLE dipt_user PASSWORD '<new password>';`, then update
   `DB_PASSWORD` in `.env` and restart the dashboard. The dashboard password is
   changed with `python -m scripts.set_dashboard_password`.
3. **Check the schedule is on** in the dashboard.

## Things worth doing next

In rough order of value:

1. **Label the selection sample.** Fill in the `gold_class` column of
   `eval/selection_gold.csv` (20 real papers) with your own judgement, then
   run `python -m scripts.eval_selection --gold`. That turns the
   selection's model comparison from agreement into accuracy, and tells you
   whether it really keeps only Software Engineering papers.
2. **Validate the relevance score.** Two people each score the 40 papers in
   `eval/relevance_gold.csv` (columns `rater_1`, `rater_2`, 1 to 10, about an
   hour each), then run `python -m scripts.eval_relevance` for Krippendorff's
   alpha. Until then the score is reproducible and explainable, but not
   validated, and should be described that way. See SCORING.md.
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

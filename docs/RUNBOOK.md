# Runbook

Day-to-day operation of DIPT, and what to do when something goes wrong. For
first-time setup see [DEPLOYMENT.md](DEPLOYMENT.md).

Commands run from the project folder on the research machine.

## Daily

Nothing, if the schedule is on. Once a week or so, open the dashboard and look
at three views:

- **Stage health.** Any `failed` rows? The latest failure is shown with its
  error. One failure is usually a model or network hiccup that the next cycle
  recovers from. The same stage failing every cycle needs attention.
- **QA queue.** Papers QA could not fix, and papers flagged at parse time for
  text aimed at an AI reviewer. A flagged paper is not approved until someone
  marks the flag resolved, so these hold papers back.
- **Feedback.** New reader feedback, with a proposed category. Mark each one
  actioned or dismissed once dealt with.

## Common tasks

### Ingest a large batch of papers

Dashboard, Run pipeline, stage `batch`, set the number of papers and how many
days back, Start. Or:

```
python -m dipt.pipeline batch 500 --days 60
```

The schedule then works through it between fetches. Pipeline status shows
each batch's progress, an estimate from measured speed, and its best papers.

### Add a paper of your own

Dashboard, Add a paper. Paste an arXiv link or id, or a DOI, or upload a PDF
with its title. Choose your grade (core SE or SE-adjacent) and Add.

- The PDF is read at once. A link without an open PDF is still added, but it
  is summarised from its abstract and gets no detailed summary; upload the
  PDF to fix that.
- Your choice is recorded as a human selection decision, so selection cannot
  exclude it, and every stage takes it ahead of the backlog.
- A paper already stored is moved forward, not added twice.
- It is processed by the next cycle. To have it done now, choose "Process it
  now": that runs one short cycle (one paper per stage). The paper is in the
  dashboard at once and on the public website at the next publish, at most
  two days later; publish by hand (below) to show it sooner. If a run is
  already going, the paper simply goes first in the next one.

Any length works. A long paper is read section by section, and on a very
large one (a thesis or a long report) the section notes are condensed in
rounds first, so the whole paper is still covered. See
[SUMMARIES.md](SUMMARIES.md).

### Write detailed summaries by hand

```
python -m dipt.pipeline detail 3
```

The `detail` stage writes the one-page detailed summary for summarised papers
that have full text and no detailed summary yet, papers added by a person
first. The schedule runs it every cycle, so this is only needed to catch up
quickly. Allow 1 to 3 minutes per paper.

### Run one stage by hand

Dashboard, Run pipeline. Or `python -m dipt.pipeline <stage> 5`. Use a small
number first; each paper takes seconds to minutes. Only one run can go at a
time, including scheduled cycles.

### Change the model a stage uses

Dashboard, Settings, Agent models. The change applies from the next run and needs no
code change. Check two things first:

- The model is installed, or can be downloaded; the dashboard offers to.
- QA and TRL stay on a different vendor from the models whose work they check.
  See [ARCHITECTURE.md](ARCHITECTURE.md).

### Edit a prompt or rubric

Dashboard, Settings, Agent prompts. Keep every `{placeholder}` the default prompt
has; the editor refuses to save one that drops a required placeholder. If you
change the TRL level definitions, also raise `RUBRIC_VERSION` in
`dipt/agents/trl_agent.py`, because assessments under different definitions
are not comparable.

### Restore a paper the selection excluded

Dashboard, Selection and scores, find the paper under Excluded papers, choose
your grade, Restore. Your decision is recorded as a human override alongside
the model's, and the paper continues to categorisation on the next run.

### Change how strict selection is

Two settings in `.env`: `SELECTION_THRESHOLD` (the least close grade kept,
default `se_adjacent`) and `SELECTION_ADJACENT_MIN_EXTENT` (below `core_se`,
the least Software Engineering share kept, default `substantial`). New papers
follow them at once. To apply a change to papers already selected:

```
python -m scripts.apply_selection_rule --dry-run
python -m scripts.apply_selection_rule
```

It lists what would move, then moves it to `excluded` and writes a CSV of
every move to `runs\`. `--revert runs\selection-rule-<time>.csv` undoes it.
Stop the schedule first, so a running cycle does not move a paper back. Then
export and publish the website.

### Re-summarise papers

```
python -m scripts.resummarise --status approved --dry-run
python -m scripts.resummarise --ids 926,927
```

This summarises each paper again with the current summariser, then scores,
QA-checks and assesses TRL from the new summary. It works phase by phase, so
each model loads once. A paper whose new summary fails keeps everything it
had. The previous summary is kept in `dipt_app.summary_runs`, and the previous
scores are written to `runs/resummarise-<time>.csv` first, because the scores
table keeps only the latest. If it is interrupted, run the same command again
with the ids it printed; each paper continues from where it stopped. Allow 4
to 6 minutes per paper, and do not run it during a scheduled cycle.

### Re-score after changing the scoring rubric

```
python -m scripts.rescore_rubric --dry-run
python -m scripts.rescore_rubric
python -m dipt.pipeline qa
```

Re-scores every approved paper from its stored summary, so the website stays
on one scale. The old scores are saved to `runs\rescore-<time>.csv` first.
Each re-scored paper goes back through QA. Allow about 2.5 minutes per paper,
stop the schedule first, then export and publish.

### Validate the relevance score

Two people fill in `rater_1` and `rater_2` in `eval/relevance_gold.csv`, then
`python -m scripts.eval_relevance` reports Krippendorff's alpha. See
[SCORING.md](SCORING.md).

`python -m scripts.rescore --ids 12,34` only re-scores. It deletes the papers'
scores and open QA flags, so prefer `resummarise` unless that is what you want.

### Grade papers that have no selection grade

```
python -m scripts.grade_published --dry-run
python -m scripts.grade_published
```

Grades every published paper that has no Software Engineering grade, such as
papers summarised before selection existed, and records the judgement. It
never changes a paper's status, so nothing published is excluded by it. Then
export and publish the website.

### Publish the website now

```
python -m dipt.site_export
python -m dipt.site_publish
```

The site is on GitHub Pages, so every cycle publishes and a publish by hand
costs nothing. The commit lands in a minute; GitHub Pages then takes a minute
or two more to serve it. (If `GITHUB_PAGES_REPO` is empty the site goes to
Netlify instead, at most every `PUBLISH_MIN_INTERVAL_HOURS`, because each
Netlify deploy costs 15 of its free plan's 300 monthly credits.)

### Change the dashboard password

`python -m scripts.set_dashboard_password`, then restart the dashboard (or
sign out and in again after the sign-in task restarts it).

### Back up the database

```
"C:\Program Files\PostgreSQL\18\bin\pg_dump.exe" -U dipt_user -d dipt --no-owner -f backups\dipt-YYYYMMDD.sql
```

Take one before any migration. `backups\` is ignored by git; copy important
backups somewhere off the machine.

## When something goes wrong

### A stage fails every cycle

Open Stage health and read the latest failure.

| Error | Likely cause | Do this |
|---|---|---|
| `StageFailed: ... is Ollama running?` | Every paper failed; usually Ollama is down | Check Ollama is running (`ollama ps`); restart the Ollama app |
| `LLMRequestError ... timed out` | A model took too long to load or answer | See "A model never finishes loading" below |
| `RepositoryError` | Database unreachable or a constraint | Check the PostgreSQL service is running |
| `PublishError ... git push failed` | This machine's GitHub login expired, or the token lacks access | Run `git push` in the project once to sign in again, or renew `GITHUB_PAGES_TOKEN` |
| `PublishError ... NETLIFY_API_TOKEN` | Token expired or revoked | Create a new token, update `.env` |
| `PublishError ... credits are used up` | Netlify's monthly allowance is spent | Wait for the reset on the 11th, or add credits; see "The website is out of date" |
| `PublishError ... npm was not found` | Node.js missing | `winget install OpenJS.NodeJS.LTS` |

A failed stage leaves its papers where they were. Nothing is lost; the next
cycle tries again.

### A model never finishes loading

Symptom: a stage sits for 15 minutes, then times out; Ollama's log
(`%LOCALAPPDATA%\Ollama\server.log`) shows "loading model" with no "loaded
runners" line after it, and `ollama ps` does not list the model.

Measured on this machine with Ollama 0.40.16: a 70B model loads in under a
minute when it is the only model loaded, but stalls indefinitely if another
model is already resident, even when Ollama reports that both fit. The
client therefore unloads every other model before loading the one it needs.
If you see this anyway:

1. Check nothing else is using Ollama, such as a second pipeline run or a chat
   window.
2. Unload everything: `ollama stop <model>` for each model in `ollama ps`.
3. Run the stage again with a small number.

If it persists after an Ollama upgrade, test a load on its own:
`ollama run llama3.1:70b "say ready"`. If that alone takes more than a few
minutes, the problem is Ollama or the GPU driver, not DIPT.

### The dashboard does not open remotely

1. On the research machine, open `http://127.0.0.1:8501`. If that fails, the
   dashboard is not running: start the "DIPT Dashboard" task, or run
   `streamlit run dashboard\app.py`, and read `runs\dashboard.log`.
2. If it works locally, check Tailscale: `tailscale status` on the machine,
   and that the phone or laptop is signed in to the same tailnet.
   `tailscale serve status` should show port 8501.
3. "No dashboard password is set": run
   `python -m scripts.set_dashboard_password` and restart the dashboard.
4. "Too many wrong attempts": wait fifteen minutes, or restart the dashboard.

### The schedule says ON but the daemon is stopped

The machine restarted and the sign-in tasks are not installed, or the starter
gave up waiting for Ollama or PostgreSQL. Read `runs\start_scheduler.log`. In
the dashboard, Schedule, choose Enable / restart. To make it automatic, see
DEPLOYMENT.md section 3.

### The website is out of date

The site is published after every cycle, so it should be at most one cycle
(about two hours) behind the dashboard. Otherwise check the `export` and
`publish` rows in Stage health, and the repository's Actions tab on GitHub,
where "pages build and deployment" shows whether GitHub served the last
commit. Publish by hand with the two commands above.

On Netlify (only when `GITHUB_PAGES_REPO` is empty): if `publish` fails with
"credits are used up", the account has spent its monthly allowance; deploys
resume when it resets on the 11th of the month.

### Website feedback is not arriving

1. On GitHub, open the site repository's Issues. Feedback issues start with
   "Feedback on paper". If there are none, check Issues is switched on in the
   repository's settings.
2. If issues are there but not in the dashboard, run the `feedback` stage by
   hand and read its output. An issue whose "Paper:" line was deleted by the
   reader is not feedback and is skipped.
3. Feedback from before the move to GitHub is in Netlify, Forms,
   `paper-feedback`, and is still imported while the `NETLIFY_*` values are set.

### The backlog is not shrinking

Pipeline status shows the counts per status. Papers at `scored` with an open
QA flag wait for a person in the QA queue; nothing processes them until the
flag is resolved. Everything else should move each cycle. If the daemon logs
"backlog did not shrink", a stage is failing every time: see Stage health.

## Where things are logged

| What | Where |
|---|---|
| Each run, manual or scheduled | `runs\<timestamp>-<stage>.log`, and the dashboard |
| The schedule daemon | `runs\_daemon.log` |
| Sign-in tasks | `runs\dashboard.log`, `runs\start_scheduler.log` |
| Every stage execution | `dipt_app.stage_runs`, shown in Stage health |
| How each judgement was made | `config\provenance\*.jsonl` |
| Ollama | `%LOCALAPPDATA%\Ollama\server.log` |

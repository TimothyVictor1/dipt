# Known limitations

What DIPT does not do, or does only partly, as of December 2026. Read this
before relying on its output, and before presenting it.

## The judgements

**The industrial relevance score is not validated.** It is reproducible, and
since December 2026 explainable (five answers, summed), but it was designed
for this project and has never been compared with expert judgement. The
40-paper check is set up (`eval/relevance_gold.csv`,
`scripts/eval_relevance.py`) but needs two people to score the papers. Treat
the score as a sorting aid.

**TRL clusters at 4.** Two thirds of papers are assessed TRL 4, which is
correct for most research (a prototype evaluated on benchmarks), so TRL
separates papers little. It is reported, not used to rank.

**The selection model was chosen without ground truth.** Candidate models were
compared on agreement and grade spread only, because no papers have been
labelled by a person. `eval/selection_gold.csv` holds 20 real papers with an
empty column for exactly that. Until it is filled in, nobody knows the
selection's accuracy. See [SELECTION.md](SELECTION.md).

**The two-score correlation is indicative only below 30 papers**, and the site
says so.

**A judgement a model always gets wrong is retried forever.** Judgements run
at temperature 0 with a fixed seed, so the same input gives the same output.
A TRL answer outside 1 to 9, or a selection grade that is not one of the four,
is refused and the paper is tried again next cycle, with the same result. It
costs one model call per cycle and the paper stays without that judgement.
Summaries are the exception: a refused sectioned summary falls back to a
different, single-call prompt.

**QA does not read the paper.** It checks that a summary is complete and on
the title's topic, and that the relevance score agrees with its rationale. It
cannot catch a summary that is fluent and wrong about the paper's content,
unless the error is visible from the title. Fixing this would mean QA reading
the full text, which multiplies its cost.

**The detailed summary is not checked by QA.** QA reads the short summary
and the score only. The one-page summary is written at temperature 0 from the
paper's own text, but a page that misreads the paper would still reach the
website. See [SUMMARIES.md](SUMMARIES.md).

**Summaries read most of a paper, not all of it.** Sectioned summarisation
reads a median 84% of a paper's text, against 32% before. The rest is mostly
the reference list, which is skipped on purpose; on papers whose headings are
not recognised it can include appendices or front matter.

**Categories come from a fixed taxonomy** of 47 Software Engineering
categories. New topics are not discovered; someone has to add them in the
dashboard.

## The sources

**Two sources are live: arXiv cs.SE and OpenAlex.** The database also holds
papers from CORE, DBLP, Crossref, Semantic Scholar and Zenodo, but those came
from an earlier prototype on a single day in May 2026; there are no working
fetchers for them.

**OpenAlex yields only open-access papers.** About 20 journal papers have only
a publisher DOI link, which redirects to a page that blocks automated
downloads. Those papers stay at `no_pdf` and are summarised from the abstract
if they pass selection. DIPT does not work around publisher access controls.

**arXiv's cs.SE category is chosen by the authors**, so it includes machine
learning work that only touches code. The selection stage exists to filter
that, and its accuracy is not yet measured.

**Duplicates are matched on DOI and normalised title.** Two copies of one
paper with different titles, such as a preprint renamed for the journal, are
not caught. Titles under 20 characters are never matched, so that two
different papers sharing a generic title are not merged.

## Operations

**The machine must be signed in to Windows.** The dashboard and the schedule
start at sign-in, not at boot. After a reboot someone must sign in, unless
automatic sign-in is configured. See DEPLOYMENT.md section 3.

**One model at a time.** Ollama 0.40.16 on this machine stalls loading a 70B
model while another model is resident, so the client unloads every other
model first. Each switch between models costs a load, roughly 15 to 40
seconds. Sectioned summarisation switches twice per long paper.

**Cold loads can be slow.** A model read from disk for the first time was
measured at over 15 minutes once. Loading has its own 45 minute timeout.

**The schedule drains at the cap you set.** Each cycle processes at most the
per-stage cap; with a 20 minute rest a large batch still takes days. Measured
speed per stage is shown in Stage health.

**Only one run at a time**, manual or scheduled. Starting a second is refused.

## The website

**It is published at most every two days.** Netlify's free plan gives 300
credits a month and each deploy costs 15, about 20 deploys. Publishing after
every cycle, roughly ten times a day, used the whole allowance between 11 and
16 December 2026, and every deploy after that was refused until the allowance
resets on the 11th of the month. Scheduled cycles now publish at most every
`PUBLISH_MIN_INTERVAL_HOURS` (48), about 15 deploys a month, which leaves room
for a few by hand. Publishing more often needs a paid Netlify plan or another
host. On a machine where Netlify is not configured, publishing is skipped.

**Feedback goes through Netlify Forms**, which has a monthly allowance on the
free plan; check Netlify's current terms if feedback volume grows.
Submissions stay stored in Netlify after they are imported; deleting them
there is the site owner's decision.

**In-review papers are public.** The site shows every summarised paper,
marked by review state, as the review asked. A paper that has not yet been
through QA can carry an error QA would have caught.

## Security

**An old database password is in the public history.** The original
`.env.example` carried the live database password, and the repository is
public. It was rotated on 12 December 2026 and the old one is refused.
PostgreSQL accepts connections only from the machine itself. Rotate again
whenever someone with access leaves; see HANDOVER.md.

**The dashboard login is a single shared password.** There are no individual
accounts and no record of who did what. Tailscale limits who can reach it at
all.

**The website runs no server code.** It is a static export served as plain
files, so server-side vulnerabilities in Next.js do not reach it. It is on
Next.js 16.5.1 and `npm audit` reports no known vulnerabilities as of December
2026; run the audit again after any dependency change.

**Text aimed at AI reviewers is flagged, not blocked**, and the detector uses
a deliberately narrow set of phrases. New wording would not be caught.

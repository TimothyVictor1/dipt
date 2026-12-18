# Deployment

How to put DIPT into service on the research machine: the public website on
Netlify, the operator dashboard reachable from a phone or laptop through
Tailscale, and everything starting by itself after a reboot.

There are two separate things to reach:

| | Public website | Operator dashboard |
|---|---|---|
| Who | Anyone | Only the people running DIPT |
| Where it runs | Netlify, as static files | The research machine |
| What it can do | Read papers, leave feedback | Start runs, change models, edit prompts |
| How it is reached | A public `netlify.app` address | Tailscale, a private network, plus a password |

The dashboard can operate the machine, so it is never put on the public
internet. Only devices signed in to your Tailscale network can reach it, and
they still need the dashboard password.

## 0. Before you start

On the research machine you need:

- Python 3.11 with `pip install -r requirements.txt` done
- PostgreSQL 18 running, with the `dipt` database
- Ollama running, with the models in `.env` downloaded
- Node.js 22 (`winget install OpenJS.NodeJS.LTS`), only for building the website
- A copy of `.env` made from `.env.example` and filled in

Apply the three migrations once. They need no superuser: the application role
creates and owns the `dipt_app` schema.

```
"C:\Program Files\PostgreSQL\18\bin\psql.exe" -U dipt_user -d dipt -f migrations\002_dipt_app_schema.sql
"C:\Program Files\PostgreSQL\18\bin\psql.exe" -U dipt_user -d dipt -f migrations\003_feedback_external_id.sql
"C:\Program Files\PostgreSQL\18\bin\psql.exe" -U dipt_user -d dipt -f migrations\004_detailed_summaries.sql
```

All are safe to run again; they skip anything that already exists. Do not run
`migrations\001_support_tables.sql`; 002 replaces it.

## 1. The public website on GitHub Pages

Since December 2026 the site is hosted by GitHub Pages, from its own public
repository (`TimothyVictor1/dipt-site`), at
https://timothyvictor1.github.io/dipt-site/. The machine builds the site after
every scheduled cycle and pushes it there. GitHub does not charge per update,
which is why it replaced Netlify (section 1b): Netlify's free plan allows about
20 updates a month.

The repository holds generated files only. Each publish replaces its branch
with one commit, so it never grows with history. It is separate from the
project repository on purpose.

### 1.1 Create the repository

1. On GitHub, signed in as the account that should own the site, create a new
   **public** repository, for example `dipt-site`, with no README, .gitignore
   or licence, so it starts empty.
2. On the research machine, set in `.env`:

   ```
   GITHUB_PAGES_REPO=<owner>/dipt-site
   SITE_BASE_URL=https://<owner>.github.io/dipt-site
   ```

3. Publish once: `python -m dipt.site_publish`. It pushes with this machine's
   git login, the same one that pushes the project. For a login that can only
   touch this one repository, create a fine-grained personal access token with
   "Contents: Read and write" on that repository alone and set
   `GITHUB_PAGES_TOKEN` in `.env`.
4. In the repository, Settings, Pages: Source "Deploy from a branch", branch
   `main`, folder `/ (root)`, Save. The site is live a minute later.

A repository named `<owner>.github.io` is served at the root of that address;
any other name is served from `/<name>/`, and the build handles both.

### 1.2 Feedback

GitHub Pages cannot receive forms, and the machine is deliberately not
reachable from the internet. So the feedback button on each paper opens a
GitHub issue in the site repository with the paper and the reader's comment
filled in. The `feedback` stage reads those issues (it never changes them) and
imports them into the dashboard like any other feedback. Readers need a free
GitHub account. Keep Issues switched on in the repository settings.

To move the site to another owner, such as a group organisation, transfer the
repository on GitHub and change `GITHUB_PAGES_REPO` and `SITE_BASE_URL`; the
address changes to the new owner's.

## 1b. The previous host, Netlify

Until December 2026 the site was on Netlify, and the code still supports it:
leave `GITHUB_PAGES_REPO` empty and set the Netlify values below. Netlify's
free plan gives 300 credits a month and an update costs 15, so scheduled
cycles publish there at most every `PUBLISH_MIN_INTERVAL_HOURS` (48). The
`NETLIFY_*` values are also used to import feedback submitted there before
the move.

### 1.1 Create a Netlify account and a token

1. Sign up at netlify.com. The free plan is enough. Use an account the
   research group will keep, not a student's personal one, because the site
   will outlive the project.
2. Go to User settings, then Applications, then Personal access tokens, and
   create a new token. Give it a name such as "DIPT research machine" and an
   expiry the group is comfortable with. Copy it; Netlify shows it once.
3. On the research machine, open `.env` and set:

   ```
   NETLIFY_API_TOKEN=<the token>
   ```

The token can publish to every site in the account and read their form
submissions, so treat it like a password. It lives only in `.env`, which git
ignores.

### 1.2 Create the site

From the project folder on the research machine:

```
python -m dipt.site_publish --create-site dipt-serl
```

Pick any free name; it becomes `https://<name>.netlify.app`. The command prints
two lines. Put both in `.env`:

```
NETLIFY_SITE_ID=<printed id>
SITE_BASE_URL=https://<name>.netlify.app
```

`SITE_BASE_URL` is used for the links in the RSS feed.

### 1.3 Turn on form detection

Feedback on the website is collected by Netlify Forms, which only works once
it is switched on for the site:

1. In Netlify, open the site, then Forms.
2. Choose "Turn on form detection".

Do this before the first publish, or publish again afterwards, because Netlify
looks for forms while it processes a deploy. Afterwards the Forms page lists
one form, `paper-feedback`.

### 1.3a Make the site public

New Netlify projects can start private, visible only to members of the Netlify
team; every page then answers 401 and visitors are sent to a Netlify login.
In the site's settings, under General, Project visibility, choose "Edit
visibility", then "Customize this project's visibility", Public, and Save.

### 1.4 First publish

```
python -m dipt.site_publish
```

This exports nothing; it builds whatever is in `website/data` and uploads it.
To refresh the data first:

```
python -m dipt.site_export
python -m dipt.site_publish
```

Open the address. Then open any paper, send a test feedback, and check that
Netlify shows it under Forms, in a form called `paper-feedback`.

From now on the schedule does both steps at the end of every cycle. If Netlify
is not configured, publishing is skipped, not failed.

### 1.5 Optional: a custom address

In Netlify, Domain management lets you attach an address the group owns, such
as a subdomain of bth.se, if the university's IT department agrees. Update
`SITE_BASE_URL` afterwards.

### Alternative: let Netlify build from GitHub

`netlify.toml` in the repository describes a Git-based build, if the group
would rather connect the repository in Netlify. Do not use both methods on the
same site; each deploy would overwrite the other. With the Git method, the
site only changes when someone commits new `website/data` files.

## 2. The dashboard, from anywhere, through Tailscale

Tailscale builds a private network between your own devices. The dashboard
listens only on the research machine itself (`127.0.0.1:8501`, set in
`.streamlit/config.toml`), and Tailscale makes it available over HTTPS to
devices signed in to your network. It is not visible on the university network
or the internet.

### 2.1 Set the dashboard password

On the research machine, from the project folder:

```
python -m scripts.set_dashboard_password
```

It asks twice and stores only a salted hash in `.env`. Restart the dashboard
afterwards. With no password set, the dashboard refuses to open. After five
wrong attempts in fifteen minutes it locks for fifteen minutes.

### 2.2 Install Tailscale

1. The person who will own the system, normally the professor, creates a
   Tailscale account at tailscale.com. The free personal plan covers this.
2. Install Tailscale on the research machine (`winget install tailscale.tailscale`
   or the installer from tailscale.com) and sign in with that account.
3. Install the Tailscale app on each phone and laptop that should reach the
   dashboard, and sign in with the same account. To give someone else access
   without sharing the account, invite them from the Tailscale admin console.
4. In the admin console, under DNS, make sure MagicDNS is on and HTTPS
   certificates are enabled. Serve needs both.

### 2.3 Publish the dashboard inside the tailnet

On the research machine:

```
tailscale serve --bg 8501
```

Tailscale prints the address, of the form
`https://<machine-name>.<tailnet-name>.ts.net`. Open it on any signed-in phone
or laptop and sign in with the dashboard password. The `--bg` setting persists
across reboots.

The first time, Tailscale may answer "Serve is not enabled on your tailnet"
and print a link. Open it signed in to the owning account. The page offers
HTTPS certificates and, ticked by default, Tailscale Funnel: **untick Funnel**
so the button reads "Enable HTTPS", then click it. `tailscale serve --bg 8501`
then completes, and `tailscale serve status` should say "(tailnet only)".

Use `serve`, never `funnel`. Funnel would put the operator console on the
public internet.

To stop sharing it: `tailscale serve reset`. To see what is being shared:
`tailscale serve status`.

## 3. Start everything after a reboot

The dashboard and the schedule are ordinary programs and stop when the machine
restarts. Install two sign-in tasks, once:

```
powershell -ExecutionPolicy Bypass -File scripts\windows\install_autostart.ps1
```

This registers, for the current Windows user and without administrator rights:

- **DIPT Dashboard**, one minute after sign-in, restarted if it stops.
- **DIPT Scheduler**, two minutes after sign-in. It waits for Ollama and
  PostgreSQL, then resumes the schedule if it was switched on in the dashboard.

Ollama starts itself at sign-in and PostgreSQL runs as a Windows service.
Tailscale runs as a service and its serve setting persists.

The tasks start at sign-in, so after a reboot someone must sign in to Windows.
Locking the screen afterwards is fine; signing out stops them. If the machine
should come back on its own after a power cut or a Windows update, enable
automatic sign-in for that account with Microsoft's Autologon tool, and only
if the machine is in a locked office.

Logs go to `runs\dashboard.log` and `runs\start_scheduler.log`. To remove the
tasks: `scripts\windows\uninstall_autostart.ps1`.

## 4. Turn on the schedule

In the dashboard, open Schedule:

- **Interval**: how often to fetch new papers. 24 hours is sensible.
- **Papers per cycle**: a cap for each stage in one cycle. 15 to 25 keeps a
  cycle to an hour or two. 0 means no cap.
- **Rest between processing cycles**: while papers are still waiting, the
  schedule rests this long and runs another cycle without fetching. 20 minutes
  works well. 0 turns it off.

Choose Enable. The first cycle starts at once.

To ingest a large set of papers at the start, use Run pipeline, choose the
`batch` stage, set how many papers and how many days back, and start it. The
schedule then works through the batch, and Pipeline status shows its progress,
an estimate from measured speed, and its best papers.

## 5. Check it works

- The website opens, a paper page shows its scores, and test feedback appears
  in Netlify under Forms.
- After the next cycle, that feedback appears in the dashboard under Feedback,
  with a proposed category.
- The dashboard opens over Tailscale on a phone, asks for the password, and
  Stage health shows the cycle's stages.
- After a reboot and sign-in, Schedule shows the daemon running again.

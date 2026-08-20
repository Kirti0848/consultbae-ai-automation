# ConsultBae AI Automation Assignment

## What's in here
```
data/                          the 3 source CSVs
db/schema.sql, db/merge.py     Task 1 — merge pipeline (SQLite)
app/                           Task 3 — mini audio collection app (Flask)
automation/*.json              Task 2 — n8n duplicate-check workflow
reports/data_issues_report.md  Task 4 — auto-generated data issues log
reports/stretch_scale_to_5000.md  Task 5 — scaling write-up
```

## Setup

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
brew install ffmpeg   # or: apt-get install ffmpeg  (needed for audio analysis)

# Task 1 — build the merged database
cd db && python3 merge.py
# -> writes ../consultbae.db and ../reports/data_issues_report.md

# Task 3 — run the audio app
cd ../app && python3 app.py
# -> http://localhost:5000  (submit) and http://localhost:5000/submissions (list)
```

## Task 1 — how matching works
No file shares one ID with all three. `naukri_applicants` has email **and**
phone, `gig_workers` has only email, `cbnexus_contacts` has only phone. So
`naukri` is the bridge: gig_workers↔naukri links on email, naukri↔cbnexus
links on phone, and gig_workers↔cbnexus link *transitively* through a
shared naukri row. I modeled this as a graph (union-find): every raw row
is a node, an edge is drawn between rows sharing a normalized email or
phone, and each connected component becomes one merged `people` record.
Same-name rows with **no** shared email/phone are deliberately **not**
auto-merged — that's guessing, not matching — and are logged as flagged
possible-duplicates instead (see `reports/data_issues_report.md`).

Result on this data: 103 raw rows → 60 unique people, 25 of them matched
across 2+ sources.

## Task 4 — data issues report
See [`reports/data_issues_report.md`](reports/data_issues_report.md) —
generated automatically by `merge.py` from the issues it actually caught:
duplicate rows, a blank row, an embedded repeated header row, a row with
its columns rotated/shifted, inconsistent phone formats
(`+91`/`0`/plain), inconsistent city casing/spelling (Bangalore vs
Bengaluru, Gurgaon vs Gurugram), CTC values mixing raw rupees and lakhs,
rates mixing `/hr` and `k/month`, and same-name-different-contact rows
that could not be safely auto-merged.

## Task 2 — n8n automation
`automation/n8n_duplicate_check_workflow.json` — webhook receives a new
candidate (name/email/phone), normalizes the fields the same way
`merge.py` does, calls the Flask app's `/api/check-duplicate` endpoint
(queries the Task 1 `people` table by normalized email/phone), and emails
the hiring team if it's a duplicate. Import it into n8n via
**Workflows → Import from File**, point the HTTP Request node at your
running Flask app's URL, and swap in your own email/Slack credentials.

## Task 5 — stretch
See [`reports/stretch_scale_to_5000.md`](reports/stretch_scale_to_5000.md).

## Stuck log
> **Note to self before submitting:** this is a template scaffolding the
> three places most people get stuck on an assignment like this — fill
> each one in with what *actually* happened for you: what you tried,
> what you searched, what the AI suggested that you rejected and why.
> A blank or generic log scores zero, so make it specific to your own
> process, not this scaffold.

**1. Matching people across files with no common ID**
- What happened:
- What I searched / asked AI:
- What I rejected and why:
- How I actually got unstuck:

**2. Audio properties (duration / sample rate / bitrate / loudness) from a browser recording**
- What happened:
- What I searched / asked AI:
- What I rejected and why:
- How I actually got unstuck:

**3. (pick your own third one — n8n node config, deployment, CORS, whatever actually cost you time)**
- What happened:
- What I searched / asked AI:
- What I rejected and why:
- How I actually got unstuck:

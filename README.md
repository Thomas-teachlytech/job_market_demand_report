# Job Market Demand Report

A repeatable pipeline + dashboard that measures **which skills are actually in demand**
for data and AI roles — built from free, no-login job data.

Point it at your target title and location, add the skills you already have, and it
tells you your demand coverage and what to learn (or build) next.

**New here?** Read [`docs/OVERVIEW.docx`](docs/OVERVIEW.docx) — a full walkthrough of how
the pipeline and dashboard work.

## Quick start (demo mode — no API keys)

```bash
pip install -r requirements.txt
streamlit run app.py
```

Runs on the dataset committed in `data/`. Nothing to sign up for.

## Refresh the data (live mode)

```bash
python -m src.collect                             # Greenhouse/Lever/Ashby + HN + USAJOBS
python -m src.collect --sources ats --hn-months 12   # customize what/how much to pull
```

Edit `config/companies.yml` (which company boards to pull) and `config/settings.yml`
(title keywords, HN months, USAJOBS occupation series) first.

## Data sources — all free, no authentication

| Source | What it gives | Notes |
|---|---|---|
| Greenhouse / Lever / Ashby | Full JDs, departments, (Ashby/Lever) salary | Per-company — needs `companies.yml` |
| Hacker News "Who is hiring" | Full-text postings, current + back to 2011 | Tech-startup skew; company/title parsed from free text |
| USAJOBS Historic JOA | **Closed** federal roles + full duties/qualifications | US federal only |

Field-by-field mapping to the normalized schema: [`docs/FIELD_MAP.md`](docs/FIELD_MAP.md).

## How skills are extracted

A **dictionary matcher** (`src/skills.py`): job text matched against a curated data/AI
skills taxonomy with word-boundary regex. Offline, no key.

## Layout

```
app.py                 Streamlit dashboard (5 tabs)
src/collect.py         fetchers + normalization + CLI
src/normalize.py       HTML/salary/title/seniority helpers + schema
src/skills.py          skills taxonomy + matcher
src/dataio.py          dataset loader + skill-frequency helpers
config/                companies, settings, projects.yml
data/                  committed demo dataset (postings.parquet/.csv + manifest.json)
scripts/probe/         raw API samples + discovery scripts
```

## Customize (the walkthrough hook)

Change target title / location / "skills I have" and the report re-ranks demand and
recommends which portfolio projects to build next (`config/projects.yml`). A 1:1 session
covers reading the output and prioritizing.

"""
Collect job postings from free sources, normalize to POSTING_FIELDS, extract skills,
and write data/postings.parquet + data/postings.csv + data/manifest.json.

Usage:
    python -m src.collect                      # all sources
    python -m src.collect --sources ats hn     # subset
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
import yaml

from .normalize import (
    blank_posting, classify_remote, clean_html, epoch_to_date, guess_period_from_value,
    iso_to_date, normalize_salary, parse_hn_header, parse_salary_text,
    title_to_cluster, title_to_seniority,
)
from .skills import extract_skills

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
UA = "teachlytech-job-demand-report/0.1 (+https://github.com/teachlytech; Thomas@teachlytech.info)"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA})


def _get(url, params=None, timeout=45, tries=3):
    for i in range(tries):
        try:
            r = SESSION.get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (429, 503):
                time.sleep(2 * (i + 1))
                continue
            return None
        except requests.RequestException:
            time.sleep(1.5 * (i + 1))
    return None


def load_yaml(name):
    with open(CONFIG / name, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


import re as _re

_KW_CACHE: dict = {}


def title_matches(title, keywords):
    if not title:
        return False
    key = id(keywords)
    rx = _KW_CACHE.get(key)
    if rx is None:
        parts = [_re.escape(k.strip().lower()) for k in keywords if k.strip()]
        rx = _re.compile(r"(?<![a-z])(" + "|".join(parts) + r")(?![a-z])")
        _KW_CACHE[key] = rx
    return bool(rx.search(title.lower()))


def finalize(p: dict) -> dict:
    """Fill derived fields and run skill extraction. Mutates and returns p."""
    p["title_norm"] = title_to_cluster(p.get("title_raw"))
    p["seniority"] = title_to_seniority(p.get("title_raw"), p.get("description"))
    if not p.get("remote"):
        p["remote"] = classify_remote((p.get("title_raw") or "") + " " + (p.get("location_raw") or ""))
    lo, hi = p.get("salary_min"), p.get("salary_max")
    if lo or hi:
        period = p.get("salary_period") or guess_period_from_value(lo, hi)
        p["salary_min"], p["salary_max"] = normalize_salary(lo, hi, period, p.get("salary_currency"))
        p["salary_period"] = "year"
    p["skills"] = extract_skills(p.get("description"))
    if isinstance(p.get("locations"), list):
        p["locations"] = "; ".join(x for x in p["locations"] if x)
    return p


_DROP_OTHER = False


def _keep(p: dict) -> bool:
    return not (_DROP_OTHER and p.get("title_norm") == "Other")


# --------------------------------------------------------------------- Greenhouse

def collect_greenhouse(slugs, keywords):
    out = []
    for slug in slugs:
        d = _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", params={"content": "true"})
        if not d or "jobs" not in d:
            print(f"  greenhouse/{slug}: no data")
            continue
        kept = 0
        for j in d["jobs"]:
            if not title_matches(j.get("title"), keywords):
                continue
            p = blank_posting()
            offices = [o.get("location") or o.get("name") for o in (j.get("offices") or [])]
            depts = [x.get("name") for x in (j.get("departments") or []) if x.get("name")]
            p.update(
                posting_id=f"greenhouse:{j['id']}",
                source="greenhouse",
                company=j.get("company_name") or slug.title(),
                title_raw=(j.get("title") or "").strip(),
                location_raw=(j.get("location") or {}).get("name"),
                locations=[x for x in offices if x],
                country=None,
                description=clean_html(j.get("content"), unescape_twice=True),
                department=depts[0] if depts else None,
                team=depts[-1] if len(depts) > 1 else None,
                posted_date=iso_to_date(j.get("first_published") or j.get("updated_at")),
                status="open",
                url=j.get("absolute_url"),
            )
            out.append(finalize(p))
            kept += 1
        print(f"  greenhouse/{slug}: {kept} data/AI roles")
        time.sleep(0.3)
    return out


# -------------------------------------------------------------------------- Ashby

def _ashby_salary(comp):
    if not comp:
        return (None, None, None, None)
    for c in comp.get("summaryComponents", []) or []:
        if (c.get("compensationType") or "").lower() in ("salary", "basesalary"):
            return (c.get("minValue"), c.get("maxValue"),
                    c.get("currencyCode") or "USD",
                    (c.get("interval") or "year").replace("1 ", "").lower())
    lo, hi = parse_salary_text(comp.get("scrapeableCompensationSalarySummary"))
    return (lo, hi, "USD", "year")


def collect_ashby(slugs, keywords):
    out = []
    for slug in slugs:
        d = _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
                 params={"includeCompensation": "true"})
        if not d or "jobs" not in d:
            print(f"  ashby/{slug}: no data")
            continue
        kept = 0
        for j in d["jobs"]:
            if not title_matches(j.get("title"), keywords):
                continue
            lo, hi, cur, per = _ashby_salary(j.get("compensation"))
            secondary = [s.get("location") for s in (j.get("secondaryLocations") or [])]
            p = blank_posting()
            p.update(
                posting_id=f"ashby:{j['id']}",
                source="ashby",
                company=slug.title(),
                title_raw=(j.get("title") or "").strip(),
                location_raw=j.get("location"),
                locations=[j.get("location")] + [x for x in secondary if x],
                remote=(j.get("workplaceType") or "").lower() or ("remote" if j.get("isRemote") else ""),
                description=j.get("descriptionPlain") or clean_html(j.get("descriptionHtml")),
                department=j.get("department"),
                team=j.get("team"),
                employment_type=(j.get("employmentType") or "").lower(),
                salary_min=lo, salary_max=hi, salary_currency=cur, salary_period=per,
                salary_source="posted" if lo else None,
                posted_date=iso_to_date(j.get("publishedAt")),
                status="open" if j.get("isListed", True) else "closed",
                url=j.get("jobUrl"),
            )
            out.append(finalize(p))
            kept += 1
        print(f"  ashby/{slug}: {kept} data/AI roles")
        time.sleep(0.3)
    return out


# -------------------------------------------------------------------------- Lever

def collect_lever(slugs, keywords):
    out = []
    for slug in slugs:
        d = _get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
        if not isinstance(d, list):
            print(f"  lever/{slug}: no data")
            continue
        kept = 0
        for j in d:
            if not title_matches(j.get("text"), keywords):
                continue
            cats = j.get("categories") or {}
            desc = "\n\n".join(filter(None, [
                j.get("descriptionPlain"),
                "\n".join(x.get("text", "") for x in (j.get("lists") or [])),
                j.get("additionalPlain"),
            ]))
            lo, hi = parse_salary_text(j.get("additionalPlain"))
            p = blank_posting()
            p.update(
                posting_id=f"lever:{j['id']}",
                source="lever",
                company=slug.title(),
                title_raw=(j.get("text") or "").strip(),
                location_raw=cats.get("location"),
                locations=cats.get("allLocations") or ([cats.get("location")] if cats.get("location") else []),
                remote=(j.get("workplaceType") or "").lower(),
                country=j.get("country"),
                description=desc,
                department=cats.get("department"),
                team=cats.get("team"),
                employment_type=(cats.get("commitment") or "").lower(),
                salary_min=lo, salary_max=hi, salary_currency="USD", salary_period="year",
                salary_source="parsed_text" if lo else None,
                posted_date=epoch_to_date(j.get("createdAt")),
                status="open",
                url=j.get("hostedUrl"),
            )
            out.append(finalize(p))
            kept += 1
        print(f"  lever/{slug}: {kept} data/AI roles")
        time.sleep(0.3)
    return out


# ----------------------------------------------------------------------------- HN

def _hn_threads(months):
    d = _get("https://hn.algolia.com/api/v1/search",
             params={"query": "Ask HN: Who is hiring?", "tags": "story",
                     "numericFilters": f"created_at_i>{int(time.time()) - 500 * 86400}",
                     "hitsPerPage": 60})
    hits = [h for h in (d or {}).get("hits", []) if h["title"].startswith("Ask HN: Who is hiring?")]
    hits.sort(key=lambda h: h["created_at_i"], reverse=True)
    return hits[:months]


import re as _re2

# a real "Who is hiring" listing almost always carries several of these
_HN_HIRING_SIGNAL = _re2.compile(
    r"\b(hiring|we'?re looking|looking for|apply|careers?|jobs?@|join (us|our)|"
    r"full[- ]?time|part[- ]?time|contract(or)?|intern(ship)?|salary|compensation|"
    r"equity|visa|relocation|onsite|on-site|remote|hybrid|role|position|engineer|"
    r"\$\d|k\s*[-–]\s*\$?\d|per year|/yr)\b",
    _re2.I,
)


def _is_hn_listing(text: str, header_company) -> bool:
    """Filter out replies / meta comments that Algolia returns alongside real listings."""
    if len(text) < 150:
        return False
    signals = len(_HN_HIRING_SIGNAL.findall(text[:1200]))
    if header_company:
        return signals >= 2
    # no parseable company -> demand a stronger hiring smell and a header-ish first line
    first = text.split("\n", 1)[0]
    return signals >= 4 and ("|" in first or " - " in first) and len(first) < 200


def collect_hn(cfg):
    out = []
    threads = _hn_threads(cfg.get("months", 6))
    now = datetime.now(timezone.utc)
    for th in threads:
        tid = int(th["objectID"])
        month = th["title"].split("(")[-1].rstrip(")")
        seen: set[str] = set()
        kept = 0
        for q in cfg.get("queries", ["data"]):
            d = _get("https://hn.algolia.com/api/v1/search",
                     params={"query": q, "tags": f"comment,story_{tid}", "hitsPerPage": 100})
            for h in (d or {}).get("hits", []):
                oid = h["objectID"]
                if oid in seen or not h.get("comment_text"):
                    continue
                seen.add(oid)
                # top-level posts only: a listing is a direct reply to the thread itself,
                # not a comment on someone else's listing
                if h.get("parent_id") != tid:
                    continue
                text = clean_html(h["comment_text"])
                hdr = parse_hn_header(h["comment_text"])
                if not _is_hn_listing(text, hdr["company"]):
                    continue
                posted = epoch_to_date(h.get("created_at_i"))
                age_days = (now - datetime.fromtimestamp(h["created_at_i"], tz=timezone.utc)).days
                lo, hi = parse_salary_text(text)
                p = blank_posting()
                p.update(
                    posting_id=f"hn:{oid}",
                    source="hn",
                    company=hdr["company"] or "(HN — company not parsed)",
                    title_raw=_guess_hn_title(text),
                    location_raw=hdr["location_raw"],
                    remote=hdr["remote"],
                    description=text,
                    posted_date=posted,
                    closed_date=(date.fromisoformat(posted) + timedelta(days=35)).isoformat() if posted else None,
                    status="closed" if age_days > 45 else "open",
                    salary_min=lo, salary_max=hi, salary_currency="USD", salary_period="year",
                    salary_source="parsed_text" if lo else None,
                    url=f"https://news.ycombinator.com/item?id={oid}",
                )
                p["_hn_thread"] = month
                out.append(finalize(p))
                kept += 1
            time.sleep(0.25)
        print(f"  hn/{month}: {kept} listings ({len(seen)} comments scanned)")
    return out


_HN_TITLE_HINTS = [
    "analytics engineer", "machine learning engineer", "ml engineer", "ai engineer",
    "data engineer", "data scientist", "data analyst", "research scientist",
    "research engineer", "applied scientist", "platform engineer", "data platform",
    "backend engineer", "full stack", "software engineer",
]


def _guess_hn_title(text):
    low = text.lower()
    for h in _HN_TITLE_HINTS:
        if h in low:
            return h.title()
    return "(unspecified)"


# ------------------------------------------------------------------------ USAJOBS

def _month_ranges(months):
    """Yield (start, end) ISO date strings for each of the last `months` calendar months."""
    out = []
    cur = date.today().replace(day=1)
    for _ in range(months):
        prev = (cur - timedelta(days=1)).replace(day=1)
        out.append((prev.isoformat(), (cur - timedelta(days=1)).isoformat()))
        cur = prev
    return out


def collect_usajobs(cfg):
    out = []
    series = cfg.get("series", {"1560": "Data Science"})
    ranges = _month_ranges(cfg.get("months", 12))
    control_numbers = []
    staging = {}
    for code, label in series.items():
        for (start, end) in ranges:
            d = _get("https://data.usajobs.gov/api/historicjoa",
                     params={"PositionSeries": code,
                             "StartPositionOpenDate": start, "EndPositionOpenDate": end})
            recs = (d or {}).get("data", [])
            for r in recs:
                if "WITHOUT COMPENSATION" in (r.get("positionTitle") or "").upper():
                    continue
                cn = r.get("usajobsControlNumber")
                if cn in staging:
                    continue
                locs = [f"{x.get('positionLocationCity','')}, {x.get('positionLocationState','')}".strip(", ")
                        for x in (r.get("positionlocations") or [])]
                status_map = {"Job closed": "closed", "Candidate selected": "filled",
                              "Job canceled": "canceled", "Applications under review": "closed"}
                p = blank_posting()
                p.update(
                    posting_id=f"usajobs:{cn}",
                    source="usajobs",
                    company=r.get("hiringAgencyName") or r.get("hiringDepartmentName"),
                    title_raw=(r.get("positionTitle") or "").strip(),
                    location_raw=locs[0] if locs else None,
                    locations=locs,
                    remote="remote" if r.get("teleworkEligible") == "Y" else "onsite",
                    country="United States",
                    department=r.get("hiringDepartmentName"),
                    employment_type=" ".join(filter(None, [r.get("appointmentType"), r.get("workSchedule")])).lower(),
                    salary_min=r.get("minimumSalary"), salary_max=r.get("maximumSalary"),
                    salary_currency="USD",
                    salary_period="hour" if (r.get("salaryType") or "").lower().startswith("per hour") else "year",
                    salary_source="posted" if r.get("minimumSalary") else None,
                    posted_date=iso_to_date(r.get("positionOpenDate")),
                    closed_date=iso_to_date(r.get("positionCloseDate")),
                    status=status_map.get(r.get("positionOpeningStatus"), "closed"),
                    occupation_code=",".join(sorted({c.get("series") for c in (r.get("jobcategories") or []) if c.get("series")})),
                    url=f"https://www.usajobs.gov/job/{cn}",
                )
                staging[cn] = p
                control_numbers.append(cn)
            time.sleep(0.25)
        print(f"  usajobs/{code} {label}: {sum(1 for p in staging.values() if code in (p['occupation_code'] or ''))} announcements")

    # join announcement text in batches
    print(f"  usajobs: fetching announcement text for {len(control_numbers)} announcements...")
    for i in range(0, len(control_numbers), 25):
        batch = control_numbers[i:i + 25]
        d = _get("https://data.usajobs.gov/api/historicjoa/announcementtext",
                 params={"UsaJobsControlNumbers": ",".join(str(c) for c in batch)})
        for rec in (d or {}).get("data", []):
            cn = rec.get("usajobsControlNumber")
            p = staging.get(cn)
            if not p:
                continue
            parts = [
                clean_html(rec.get("summary")),
                clean_html((rec.get("majorDutiesList") or "").replace("|", "\n")),
                clean_html(rec.get("duties")),
                clean_html(rec.get("requirementsQualifications")),
            ]
            p["description"] = "\n\n".join(x for x in parts if x)
        time.sleep(0.3)

    for p in staging.values():
        out.append(finalize(p))
    return out


# --------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="+",
                    default=["ats", "hn", "usajobs"],
                    choices=["ats", "greenhouse", "ashby", "lever", "hn", "usajobs"])
    ap.add_argument("--hn-months", type=int, default=None)
    ap.add_argument("--usajobs-months", type=int, default=None)
    ap.add_argument("--out", default=str(DATA))
    args = ap.parse_args()

    companies = load_yaml("companies.yml")
    settings = load_yaml("settings.yml")
    if args.hn_months:
        settings.setdefault("hn", {})["months"] = args.hn_months
    if args.usajobs_months:
        settings.setdefault("usajobs", {})["months"] = args.usajobs_months
    keywords = settings["title_keywords"]
    global _DROP_OTHER
    _DROP_OTHER = bool(settings.get("drop_other_roles", False))
    want = set(args.sources)
    if "ats" in want:
        want |= {"greenhouse", "ashby", "lever"}

    rows = []
    if "greenhouse" in want:
        print("Greenhouse:")
        rows += collect_greenhouse(companies.get("greenhouse", []), keywords)
    if "ashby" in want:
        print("Ashby:")
        rows += collect_ashby(companies.get("ashby", []), keywords)
    if "lever" in want:
        print("Lever:")
        rows += collect_lever(companies.get("lever", []), keywords)
    if "hn" in want:
        print("Hacker News 'Who is hiring':")
        rows += collect_hn(settings.get("hn", {}))
    if "usajobs" in want:
        print("USAJOBS Historic JOA:")
        rows += collect_usajobs(settings.get("usajobs", {}))

    write_dataset(rows, Path(args.out),
                  sources=sorted(want & {"greenhouse", "ashby", "lever", "hn", "usajobs"}))


def write_dataset(rows, out_dir: Path, sources):
    import pandas as pd
    out_dir.mkdir(parents=True, exist_ok=True)
    if not rows:
        print("No rows collected — nothing written.")
        return
    rows = [r for r in rows if _keep(r)]
    df = pd.DataFrame(rows)
    for col in ("skills",):
        df[col] = df[col].apply(lambda v: "; ".join(v) if isinstance(v, list) else (v or ""))
    keep = [c for c in df.columns if not c.startswith("_")] + [c for c in df.columns if c.startswith("_")]
    df = df[keep]
    df = df.drop_duplicates(subset="posting_id")

    pq = out_dir / "postings.parquet"
    csv = out_dir / "postings.csv"
    try:
        df.to_parquet(pq, index=False)
    except Exception as e:
        print(f"(parquet write failed: {e})")
    df.to_csv(csv, index=False)

    digest = hashlib.sha256(df.to_csv(index=False).encode()).hexdigest()[:16]
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "row_count": int(len(df)),
        "sources": sources,
        "source_counts": df["source"].value_counts().to_dict(),
        "role_counts": df["title_norm"].value_counts().to_dict(),
        "date_range": [str(df["posted_date"].min()), str(df["posted_date"].max())],
        "dataset_sha256_16": digest,
        "salary_disclosure_rate": round(float(df["salary_min"].notna().mean()), 3),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"\nWrote {len(df):,} postings -> {csv.name} / {pq.name}")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()

"""Load and shape the collected dataset for the dashboard."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def load_postings(data_dir: Path | None = None) -> pd.DataFrame:
    d = Path(data_dir) if data_dir else DATA
    pq, csv = d / "postings.parquet", d / "postings.csv"
    if pq.exists():
        df = pd.read_parquet(pq)
    elif csv.exists():
        df = pd.read_csv(csv)
    else:
        raise FileNotFoundError(
            f"No dataset in {d}. Run:  python -m src.collect"
        )
    df["skills_list"] = df["skills"].fillna("").apply(
        lambda s: [x.strip() for x in str(s).split(";") if x.strip()]
    )
    df["posted_date"] = pd.to_datetime(df["posted_date"], errors="coerce")
    df["posted_month"] = df["posted_date"].dt.to_period("M").astype(str)
    for c in ("salary_min", "salary_max"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["salary_mid"] = df[["salary_min", "salary_max"]].mean(axis=1)
    df["company"] = df["company"].fillna("(unknown)")
    df["title_norm"] = df["title_norm"].fillna("Other")
    df["seniority"] = df["seniority"].fillna("unknown")
    df["remote"] = df["remote"].replace("", "unknown").fillna("unknown")
    return df


def load_manifest(data_dir: Path | None = None) -> dict:
    d = Path(data_dir) if data_dir else DATA
    p = d / "manifest.json"
    return json.loads(p.read_text()) if p.exists() else {}


def skill_frequency(df: pd.DataFrame) -> pd.DataFrame:
    """Return skill, n_postings, pct (share of postings mentioning the skill)."""
    total = len(df)
    if total == 0:
        return pd.DataFrame(columns=["skill", "n_postings", "pct"])
    exploded = df.explode("skills_list")
    counts = exploded["skills_list"].value_counts(dropna=True)
    out = counts.reset_index()
    out.columns = ["skill", "n_postings"]
    out["pct"] = (out["n_postings"] / total * 100).round(1)
    return out


def co_occurrence(df: pd.DataFrame, skill: str) -> pd.DataFrame:
    has = df[df["skills_list"].apply(lambda lst: skill in lst)]
    if has.empty:
        return pd.DataFrame(columns=["skill", "pct_with"])
    freq = skill_frequency(has)
    freq = freq[freq["skill"] != skill].rename(columns={"pct": "pct_with"})
    return freq[["skill", "pct_with", "n_postings"]]

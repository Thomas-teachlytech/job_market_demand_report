"""
Job Market Demand Report — Streamlit dashboard.

    pip install -r requirements.txt
    streamlit run app.py

Runs on the bundled dataset in data/. Refresh it anytime with:  python -m src.collect
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from src.dataio import co_occurrence, load_manifest, load_postings, skill_frequency
from src.skills import ALL_SKILLS, load_projects_map

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="Job Market Demand Report", page_icon="📊", layout="wide")

ACCENT = "#4C78A8"


@st.cache_data(show_spinner="Loading dataset…")
def _load():
    return load_postings(), load_manifest()


@st.cache_data
def _projects():
    try:
        return load_projects_map(str(ROOT / "config" / "projects.yml"))
    except Exception:
        return {}


try:
    DF, MANIFEST = _load()
except FileNotFoundError as e:
    st.error(str(e))
    st.stop()

PROJECTS = _projects()

# ─────────────────────────────────────────────────────────────── sidebar filters
st.sidebar.title("📊 Job Market Demand")
st.sidebar.caption(
    f"{MANIFEST.get('row_count', len(DF)):,} postings · "
    f"{MANIFEST.get('date_range', ['?', '?'])[0]} → {MANIFEST.get('date_range', ['?', '?'])[1]}"
)
if MANIFEST.get("generated_at"):
    st.sidebar.caption(
        f"Pulled {MANIFEST['generated_at'][:16].replace('T', ' ')} UTC · "
        f"`{MANIFEST.get('dataset_sha256_16', '—')}`"
    )


def _run_refresh(pull, hn_months, usajobs_months):
    cmd = [sys.executable, "-u", "-m", "src.collect", "--sources", *pull,
           "--hn-months", str(hn_months), "--usajobs-months", str(usajobs_months)]
    log_lines: list[str] = []
    box = st.empty()
    proc = subprocess.Popen(cmd, cwd=str(ROOT), text=True, bufsize=1,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for line in proc.stdout:
        log_lines.append(line.rstrip())
        box.code("\n".join(log_lines[-24:]) or "starting…")
    return proc.wait(), log_lines


with st.sidebar.expander("🔄 Refresh data (live pull)"):
    st.caption("Re-pull from the live APIs and rebuild the dataset. Takes a few minutes; "
               "the app reloads when it finishes.")
    rf_pull = st.multiselect("Pull from", ["ats", "hn", "usajobs"],
                             default=["ats", "hn", "usajobs"], key="rf_src",
                             help="ats = Greenhouse / Lever / Ashby company boards "
                                  "(see config/companies.yml).")
    cols = st.columns(2)
    rf_hn = cols[0].slider("HN months", 1, 12, 6, key="rf_hn")
    rf_usa = cols[1].slider("USAJOBS months", 1, 24, 12, key="rf_usa")

    if st.button("Run collection", type="primary", key="rf_run", disabled=not rf_pull):
        with st.status("Collecting… (safe to wait here)", expanded=True):
            code, log_lines = _run_refresh(rf_pull, rf_hn, rf_usa)
        if code == 0:
            st.cache_data.clear()
            st.success("Dataset rebuilt — reloading.")
            time.sleep(1.2)
            st.rerun()
        else:
            st.error(f"Collection exited with code {code}. Last lines:")
            st.code("\n".join(log_lines[-15:]))

roles = sorted(DF["title_norm"].unique())
default_roles = [r for r in roles if r != "Other"]
sel_roles = st.sidebar.multiselect("Target role", roles, default=default_roles)

loc_query = st.sidebar.text_input("Location contains", "", placeholder="e.g. New York, remote, CA")

seniorities = ["intern", "junior", "mid", "senior", "lead", "manager", "unknown"]
sel_sen = st.sidebar.multiselect("Seniority", seniorities, default=seniorities)

remotes = sorted(DF["remote"].unique())
sel_remote = st.sidebar.multiselect("Remote / onsite", remotes, default=remotes)

st.sidebar.divider()
inc_other = st.sidebar.checkbox("Include unclassified roles ('Other')", value=False)


def apply_filters(df: pd.DataFrame) -> pd.DataFrame:
    m = pd.Series(True, index=df.index)
    if sel_roles:
        keep = sel_roles + (["Other"] if inc_other else [])
        m &= df["title_norm"].isin(keep)
    elif not inc_other:
        m &= df["title_norm"] != "Other"
    if loc_query.strip():
        q = loc_query.strip().lower()
        m &= (df["location_raw"].fillna("").str.lower().str.contains(q)
              | df["locations"].fillna("").str.lower().str.contains(q)
              | df["remote"].fillna("").str.lower().str.contains(q))
    m &= df["seniority"].isin(sel_sen)
    m &= df["remote"].isin(sel_remote)
    return df[m]


F = apply_filters(DF)

# ──────────────────────────────────────────────────────────────────────── header
st.title("Job Market Demand Report")
if F.empty:
    st.warning("No postings match the current filters. Loosen them in the sidebar.")
    st.stop()

tab_overview, tab_title, tab_company, tab_skill, tab_method = st.tabs(
    ["Overview", "By Title", "By Company", "By Skill / My Gap", "Data & Method"]
)


def hbar(data, cat, val, title="", height=420):
    return (
        alt.Chart(data).mark_bar(color=ACCENT, cornerRadiusEnd=2)
        .encode(
            y=alt.Y(cat, sort="-x", title=None),
            x=alt.X(val, title=None),
            tooltip=list(data.columns),
        )
        .properties(height=height, title=title)
    )


# ═══════════════════════════════════════════════════════════════════ OVERVIEW
with tab_overview:
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Postings", f"{len(F):,}")
    c2.metric("Companies", f"{F['company'].nunique():,}")
    sal = F["salary_mid"].dropna()
    c3.metric("Median comp", f"${sal.median()/1000:,.0f}k" if len(sal) else "—")
    remote_share = (F["remote"] == "remote").mean() * 100
    c4.metric("Remote", f"{remote_share:.0f}%")
    c5.metric("Sources", F["source"].nunique())

    st.divider()
    left, right = st.columns([3, 2])

    with left:
        st.subheader("Top skills in demand")
        freq = skill_frequency(F).head(20)
        st.altair_chart(
            alt.Chart(freq).mark_bar(color=ACCENT, cornerRadiusEnd=2).encode(
                y=alt.Y("skill:N", sort="-x", title=None),
                x=alt.X("pct:Q", title="% of postings"),
                tooltip=["skill", "n_postings", "pct"],
            ).properties(height=520),
            use_container_width=True,
        )

    with right:
        st.subheader("Postings over time")
        trend = F.groupby("posted_month").size().reset_index(name="postings")
        trend = trend[trend["posted_month"] != "NaT"]
        st.altair_chart(
            alt.Chart(trend).mark_area(color=ACCENT, opacity=0.35, line={"color": ACCENT}).encode(
                x=alt.X("posted_month:T", title=None),
                y=alt.Y("postings:Q", title=None),
                tooltip=["posted_month", "postings"],
            ).properties(height=210),
            use_container_width=True,
        )
        st.subheader("By role")
        rc = F["title_norm"].value_counts().reset_index()
        rc.columns = ["role", "postings"]
        st.altair_chart(hbar(rc, "role:N", "postings:Q", height=260), use_container_width=True)

    st.caption(
        f"Dataset `{MANIFEST.get('dataset_sha256_16', '—')}` · "
        f"salary disclosed on {MANIFEST.get('salary_disclosure_rate', 0)*100:.0f}% of rows"
    )

# ═══════════════════════════════════════════════════════════════════ BY TITLE
with tab_title:
    st.subheader("Demand by role")
    role_pick = st.selectbox("Focus role", ["(all selected)"] + sorted(F["title_norm"].unique()))
    T = F if role_pick == "(all selected)" else F[F["title_norm"] == role_pick]

    a, b, c = st.columns(3)
    a.metric("Postings", f"{len(T):,}")
    sal = T["salary_mid"].dropna()
    b.metric("Median comp", f"${sal.median()/1000:,.0f}k" if len(sal) else "—")
    c.metric("Companies hiring", f"{T['company'].nunique():,}")

    st.divider()
    l, r = st.columns(2)
    with l:
        st.markdown("**Table stakes vs. differentiators**")
        fr = skill_frequency(T)
        fr["tier"] = pd.cut(fr["pct"], [-1, 15, 45, 101],
                            labels=["Niche (<15%)", "Differentiator (15–45%)", "Table stakes (>45%)"])
        st.altair_chart(
            alt.Chart(fr.head(25)).mark_bar().encode(
                y=alt.Y("skill:N", sort="-x", title=None),
                x=alt.X("pct:Q", title="% of postings"),
                color=alt.Color("tier:N", scale=alt.Scale(
                    domain=["Table stakes (>45%)", "Differentiator (15–45%)", "Niche (<15%)"],
                    range=["#2E5E8C", "#4C78A8", "#9DBAD6"]), title=None),
                tooltip=["skill", "pct", "n_postings"],
            ).properties(height=560),
            use_container_width=True,
        )
    with r:
        st.markdown("**Skills by seniority**")
        rows = []
        for sen in ["junior", "mid", "senior", "lead"]:
            sub = T[T["seniority"] == sen]
            if len(sub) < 5:
                continue
            for _, row in skill_frequency(sub).head(8).iterrows():
                rows.append({"seniority": sen, "skill": row["skill"], "pct": row["pct"]})
        if rows:
            hm = pd.DataFrame(rows)
            st.altair_chart(
                alt.Chart(hm).mark_rect().encode(
                    x=alt.X("seniority:N", sort=["junior", "mid", "senior", "lead"], title=None),
                    y=alt.Y("skill:N", title=None),
                    color=alt.Color("pct:Q", scale=alt.Scale(scheme="blues"), title="%"),
                    tooltip=["seniority", "skill", "pct"],
                ).properties(height=560),
                use_container_width=True,
            )
        else:
            st.info("Not enough postings per seniority level for this slice.")

        st.markdown("**Top companies for this role**")
        tc = T["company"].value_counts().head(12).reset_index()
        tc.columns = ["company", "postings"]
        st.dataframe(tc, use_container_width=True, hide_index=True)

# ═══════════════════════════════════════════════════════════════════ BY COMPANY
with tab_company:
    st.subheader("Company view")
    pick = st.multiselect("Companies", sorted(F["company"].unique()),
                          default=list(F["company"].value_counts().head(3).index))
    if not pick:
        st.info("Pick one or more companies.")
    else:
        C = F[F["company"].isin(pick)]
        st.markdown(f"**{len(C)} postings across {len(pick)} companies**")

        summary = (
            C.groupby("company")
            .agg(postings=("posting_id", "count"),
                 roles=("title_norm", lambda s: ", ".join(sorted(s.unique())[:4])),
                 median_comp=("salary_mid", "median"),
                 remote_pct=("remote", lambda s: round((s == "remote").mean() * 100)))
            .reset_index()
        )
        summary["median_comp"] = summary["median_comp"].apply(
            lambda v: f"${v/1000:,.0f}k" if pd.notna(v) else "—")
        st.dataframe(summary, use_container_width=True, hide_index=True)

        st.divider()
        l, r = st.columns(2)
        with l:
            st.markdown("**What these companies ask for**")
            st.altair_chart(
                alt.Chart(skill_frequency(C).head(18)).mark_bar(color=ACCENT).encode(
                    y=alt.Y("skill:N", sort="-x", title=None),
                    x=alt.X("pct:Q", title="% of their postings"),
                    tooltip=["skill", "pct", "n_postings"],
                ).properties(height=460),
                use_container_width=True,
            )
        with r:
            st.markdown("**Vs. the wider market (same roles)**")
            market = F[F["title_norm"].isin(C["title_norm"].unique())]
            mf = skill_frequency(market).set_index("skill")["pct"]
            cf = skill_frequency(C).set_index("skill")["pct"]
            comp = pd.DataFrame({"company": cf, "market": mf}).dropna().head(30)
            comp["gap"] = (comp["company"] - comp["market"]).round(1)
            comp = comp.reindex(comp["gap"].abs().sort_values(ascending=False).index).head(15).reset_index()
            st.altair_chart(
                alt.Chart(comp).mark_bar().encode(
                    y=alt.Y("skill:N", sort="-x", title=None),
                    x=alt.X("gap:Q", title="pp difference (company − market)"),
                    color=alt.condition(alt.datum.gap > 0, alt.value("#2E5E8C"), alt.value("#C97B4A")),
                    tooltip=["skill", "company", "market", "gap"],
                ).properties(height=430),
                use_container_width=True,
            )

        with st.expander("Browse these postings"):
            st.dataframe(
                C[["company", "title_raw", "seniority", "location_raw", "remote",
                   "salary_min", "salary_max", "posted_date", "url"]]
                .sort_values("posted_date", ascending=False),
                use_container_width=True, hide_index=True,
            )

# ═══════════════════════════════════════════════════════════════════ BY SKILL
with tab_skill:
    mode = st.radio("View", ["My skill gap", "Explore one skill"], horizontal=True)
    freq_all = skill_frequency(F)

    if mode == "My skill gap":
        st.markdown("**Enter the skills you already have.** The report then scores how much "
                    "of the demand for your selected roles you already cover, lists the "
                    "highest-demand skills you're missing, and points to which project to build next.")
        my_skills = st.multiselect("🎯 Skills I already have", ALL_SKILLS, default=[],
                                   key="my_skills", label_visibility="collapsed")
        if not my_skills:
            st.info("Pick a few skills above to see your gap.")
        else:
            demand = freq_all.set_index("skill")["pct"]
            have = [s for s in my_skills if s in demand.index]
            covered = demand.reindex(have).fillna(0).sum()
            total = demand.sum()
            coverage = (covered / total * 100) if total else 0

            a, b, c = st.columns(3)
            a.metric("Demand coverage", f"{coverage:.0f}%",
                     help="Share of total skill demand (weighted) your current skills cover")
            a_role = ", ".join(sorted(F["title_norm"].unique())[:3])
            b.metric("For roles", a_role)
            c.metric("Skills you have that are in demand", f"{len(have)} / {len(my_skills)}")

            st.divider()
            gaps = freq_all[~freq_all["skill"].isin(my_skills)].copy()
            gaps = gaps.head(15)
            l, r = st.columns([3, 2])
            with l:
                st.markdown("**Highest-demand skills you're missing**")
                st.altair_chart(
                    alt.Chart(gaps).mark_bar(color="#C97B4A").encode(
                        y=alt.Y("skill:N", sort="-x", title=None),
                        x=alt.X("pct:Q", title="% of postings"),
                        tooltip=["skill", "pct", "n_postings"],
                    ).properties(height=440),
                    use_container_width=True,
                )
            with r:
                st.markdown("**Build next**")
                recs = {}
                for sk in gaps["skill"].head(8):
                    for proj in PROJECTS.get(sk, []):
                        recs.setdefault(proj, []).append(sk)
                if recs:
                    for proj, sks in sorted(recs.items(), key=lambda kv: -len(kv[1])):
                        st.markdown(f"**{proj}**  \ncovers: {', '.join(sks)}")
                else:
                    st.caption("No project mapping for your top gaps yet — see `config/projects.yml`.")

            st.markdown("**Your skills, ranked by market demand**")
            mine = freq_all[freq_all["skill"].isin(my_skills)][["skill", "pct", "n_postings"]]
            missing = pd.DataFrame({"skill": [s for s in my_skills if s not in set(freq_all["skill"])],
                                    "pct": 0.0, "n_postings": 0})
            st.dataframe(pd.concat([mine, missing]).sort_values("pct", ascending=False),
                        use_container_width=True, hide_index=True)
    else:
        skill = st.selectbox("Skill", freq_all["skill"].tolist())
        sub = F[F["skills_list"].apply(lambda lst: skill in lst)]
        a, b, c = st.columns(3)
        a.metric("Postings requiring it", f"{len(sub):,}  ({len(sub)/len(F)*100:.0f}%)")
        sal = sub["salary_mid"].dropna()
        base = F["salary_mid"].dropna()
        delta = (sal.median() - base.median()) / 1000 if len(sal) and len(base) else 0
        b.metric("Median comp", f"${sal.median()/1000:,.0f}k" if len(sal) else "—",
                 f"{delta:+.0f}k vs. all roles" if delta else None)
        c.metric("Companies asking", f"{sub['company'].nunique():,}")

        st.divider()
        l, r = st.columns(2)
        with l:
            st.markdown(f"**Pairs with** (also appears in {skill} postings)")
            st.altair_chart(
                alt.Chart(co_occurrence(F, skill).head(15)).mark_bar(color=ACCENT).encode(
                    y=alt.Y("skill:N", sort="-x", title=None),
                    x=alt.X("pct_with:Q", title="% of those postings"),
                    tooltip=["skill", "pct_with"],
                ).properties(height=420),
                use_container_width=True,
            )
        with r:
            st.markdown("**Who asks for it**")
            wc = sub["company"].value_counts().head(12).reset_index()
            wc.columns = ["company", "postings"]
            st.dataframe(wc, use_container_width=True, hide_index=True)

# ═══════════════════════════════════════════════════════════════════ METHOD
with tab_method:
    st.subheader("Where the data came from")
    m1, m2 = st.columns(2)
    with m1:
        sc = pd.DataFrame(MANIFEST.get("source_counts", {}).items(), columns=["source", "postings"])
        st.altair_chart(hbar(sc, "source:N", "postings:Q", height=240), use_container_width=True)
    with m2:
        st.json({k: MANIFEST.get(k) for k in
                 ("generated_at", "row_count", "date_range",
                  "dataset_sha256_16", "salary_disclosure_rate")})

    st.markdown(
        """
**Sources** — all free, no authentication:
- **Greenhouse / Lever / Ashby** — public company job boards. Per-company; see `config/companies.yml`.
- **Hacker News "Who is hiring"** — monthly threads via the Algolia API, current + historical.
- **USAJOBS Historic JOA** — federal announcements incl. *closed* roles, with full duties/qualifications text.

**How skills were extracted**

A **dictionary matcher**: job text is matched against a curated data/AI skills taxonomy
(`src/skills.py`) with word-boundary regex. Runs offline, no API key.

**Known skews**
- HN "Who is hiring" is tech-startup heavy and skews small-company.
- USAJOBS is entirely US federal government.
- Salary is disclosed on only a fraction of postings (see rate above); comp figures are a partial picture.
- ATS pulls are limited to the companies in `config/companies.yml` and to data/AI job titles.
- HN company / title come from parsing free text, so a few are imperfect.

**Reproduce / refresh**

```
pip install -r requirements.txt
python -m src.collect                              # all sources
python -m src.collect --sources ats --hn-months 12 # customize
streamlit run app.py
```
        """
    )
    with st.expander("Filtered dataset (current view)"):
        st.dataframe(F.drop(columns=["skills_list"]), use_container_width=True, hide_index=True)
        st.download_button("Download filtered CSV", F.drop(columns=["skills_list"]).to_csv(index=False),
                           "filtered_postings.csv", "text/csv")

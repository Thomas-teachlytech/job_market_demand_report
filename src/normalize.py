"""
Normalization helpers: HTML cleaning, salary parsing, title clustering, seniority,
and the canonical POSTING_FIELDS schema every source maps into.
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone

POSTING_FIELDS = [
    "posting_id", "source", "company", "title_raw", "title_norm", "seniority",
    "location_raw", "locations", "remote", "country", "description",
    "department", "team", "employment_type",
    "salary_min", "salary_max", "salary_currency", "salary_period", "salary_source",
    "posted_date", "closed_date", "status", "url", "occupation_code", "skills",
]

HOURS_PER_YEAR = 2080

# --------------------------------------------------------------------------- HTML

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t ]+")
_NL_RE = re.compile(r"\n{3,}")


def clean_html(s: str | None, unescape_twice: bool = False) -> str:
    if not s:
        return ""
    s = html.unescape(s)
    if unescape_twice:
        s = html.unescape(s)
    s = re.sub(r"(?i)<\s*br\s*/?\s*>", "\n", s)
    s = re.sub(r"(?i)</\s*(p|div|li|h[1-6])\s*>", "\n", s)
    s = re.sub(r"(?i)<\s*li\s*>", "\n- ", s)
    s = _TAG_RE.sub("", s)
    s = _WS_RE.sub(" ", s)
    s = _NL_RE.sub("\n\n", s)
    return s.strip()


# ------------------------------------------------------------------------- salary

_MONEY = r"\$?\s?(\d{1,3}(?:,\d{3})+|\d{2,7}(?:\.\d+)?)\s?([kK])?"
_RANGE_RE = re.compile(_MONEY + r"\s?(?:-|–|—|to)\s?" + _MONEY)
_SINGLE_RE = re.compile(r"(?:up to|to)\s+" + _MONEY, re.I)


def _to_number(num: str, k: str | None) -> float:
    val = float(num.replace(",", ""))
    if k:
        val *= 1000
    return val


def parse_salary_text(text: str | None) -> tuple[float | None, float | None]:
    """Pull a salary range out of free text. Returns (min, max) in raw units."""
    if not text:
        return (None, None)
    window = text
    m = re.search(r"(?i)(salary|base (?:pay|salary|range)|compensation|pay range|range for this)", text)
    if m:
        window = text[max(0, m.start() - 40): m.start() + 400]
    r = _RANGE_RE.search(window) or _RANGE_RE.search(text)
    if r:
        lo = _to_number(r.group(1), r.group(2))
        hi = _to_number(r.group(3), r.group(4))
        if lo > hi:
            lo, hi = hi, lo
        if _plausible(lo) and _plausible(hi):
            return (lo, hi)
    s = _SINGLE_RE.search(window)
    if s:
        v = _to_number(s.group(1), s.group(2))
        if _plausible(v):
            return (None, v)
    return (None, None)


def _plausible(v: float) -> bool:
    return 10 <= v <= 2_000_000


def normalize_salary(lo, hi, period: str | None, currency: str | None):
    """Normalize a pay range to annual USD. Non-USD is dropped (rare in our sources)."""
    if currency and currency.upper() not in ("USD", "US$", "$", ""):
        return (None, None)
    period = (period or "").lower()
    factor = 1.0
    if period in ("hour", "hourly", "per hour", "hr"):
        factor = HOURS_PER_YEAR
    elif period in ("day", "daily", "per day"):
        factor = 260
    elif period in ("week", "weekly"):
        factor = 52
    elif period in ("month", "monthly", "per month"):
        factor = 12
    out = []
    for v in (lo, hi):
        if v is None:
            out.append(None)
            continue
        v = v * factor
        # a "salary" under 1000 after annualizing is almost certainly an hourly rate
        if v < 1000:
            v = v * HOURS_PER_YEAR
        out.append(round(v))
    return tuple(out)


def guess_period_from_value(lo, hi) -> str:
    vals = [v for v in (lo, hi) if v]
    if vals and max(vals) < 600:
        return "hour"
    return "year"


# -------------------------------------------------------------------------- title

ROLE_CLUSTERS = [
    ("Analytics Engineer", r"\b(analytics engineer)\b"),
    ("ML / AI Researcher", r"(research scientist|research engineer|ml researcher|ai researcher|"
                           r"member of technical staff|research (intern|resident)|scientist, (research|ai|ml))"),
    ("AI Engineer", r"\b(ai engineer|applied ai|generative ai|genai|gen ai|llm engineer|"
                    r"software engineer, (ai|ml|machine learning)|(ai|ml|machine learning),? software engineer|"
                    r"forward deployed|ai (developer|programmer))\b"),
    ("ML Engineer", r"(machine learning engineer|ml engineer|mle\b|ml ops|mlops|deep learning engineer|"
                    r"machine learning (scientist|infrastructure|platform)|ml (infra|platform|systems))"),
    ("Data Scientist", r"\b(data scientist|applied scientist|decision scientist|quantitative (researcher|analyst)|"
                       r"data science)\b"),
    ("Data Engineer", r"\b(data engineer|data platform engineer|big data engineer|etl developer|"
                      r"data infrastructure|data pipeline engineer)\b"),
    ("Data Analyst", r"\b(data analyst|business analyst|reporting analyst|insights analyst|bi analyst|"
                     r"product analyst|marketing analyst|financial analyst|operations analyst|research analyst)\b"),
    ("BI Developer", r"\b(business intelligence|bi developer|bi engineer|tableau developer|power bi developer)\b"),
    ("Data Architect", r"\b(data architect|information architect|analytics architect)\b"),
    ("Statistician", r"\b(statistician|biostatistician|mathematical statistician|statistical (analyst|programmer))\b"),
    ("Operations Research Analyst", r"\b(operations research|operational research)\b"),
    ("Data / Analytics Manager", r"((data|analytics|ml|ai|machine learning|science)\s*(manager|lead|head|director|vp)|"
                                 r"(manager|head|director|vp)[ ,\w]*(data|analytics|machine learning|data science))"),
]
_ROLE_RES = [(name, re.compile(pat, re.I)) for name, pat in ROLE_CLUSTERS]


def title_to_cluster(title: str | None) -> str:
    t = (title or "").strip().lower()
    if not t:
        return "Other"
    for name, rx in _ROLE_RES:
        if rx.search(t):
            return name
    return "Other"


_SENIORITY = [
    ("intern", r"\b(intern|internship|co-?op|apprentice)\b"),
    ("junior", r"\b(junior|jr\.?|entry[- ]level|associate|new ?grad|graduate|early career|i\b|level 1|l1)\b"),
    ("lead", r"\b(lead|principal|staff|distinguished|architect|head of|vp|chief)\b"),
    ("senior", r"\b(senior|sr\.?|iii\b|iv\b|ii\b|level [2-9]|l[2-9])\b"),
    ("manager", r"\b(manager|mgr|director|head)\b"),
]
_SENIORITY_RES = [(k, re.compile(p, re.I)) for k, p in _SENIORITY]


def title_to_seniority(title: str | None, description: str | None = "") -> str:
    t = (title or "")
    for key, rx in _SENIORITY_RES:
        if rx.search(t):
            return key
    # manager wins over senior if both; loop above returns first match so re-check
    return "mid"


# ----------------------------------------------------------------------- HN parse

_REMOTE_RE = re.compile(r"\b(remote|wfh|work from home|distributed)\b", re.I)
_ONSITE_RE = re.compile(r"\b(onsite|on-site|in office|in-office)\b", re.I)
_HYBRID_RE = re.compile(r"\bhybrid\b", re.I)


def classify_remote(text: str | None) -> str:
    t = text or ""
    if _HYBRID_RE.search(t):
        return "hybrid"
    if _REMOTE_RE.search(t):
        return "remote"
    if _ONSITE_RE.search(t):
        return "onsite"
    return "unknown"


# first token that starts like a reply/meta comment rather than a company name
_HN_BAD_START = re.compile(
    r"^(i|i'?m|i'?ve|we|we'?re|this|that|these|those|it|it'?s|yeah|yep|yup|nope|no|not|"
    r"honestly|sadly|unfortunately|wow|lol|haha|same|curious|does|do|did|why|how|what|when|"
    r"where|who|is|are|was|were|the|there|here|thanks|thank|great|nice|cool|hmm|huh|imo|"
    r"fwiw|iirc|tbh|as|for|and|but|so|just|really|maybe|probably|seems|sounds|looks|"
    r"anyone|everybody|everyone|folks|guys|hey|man|dude|ugh|meh|sigh)\b",
    re.I,
)
# a plausible company: starts alnum, short-ish, limited punctuation, no sentence marks
_HN_COMPANY_OK = re.compile(r"^[A-Za-z0-9][\w .,&'’/()+\-]{1,44}$")
_HN_YC_TAG = re.compile(r"\s*[\(\[]\s*(?:YC[\s,]*)?[SWFsw]?\d{0,2}\s*[\)\]]\s*$")
_ROLE_WORD = re.compile(
    r"\b(engineer|developer|scientist|analyst|manager|designer|architect|programmer|"
    r"intern|consultant|specialist|lead|director|founder|recruiter|contractor)s?\b", re.I)
# a segment that is clearly a place, not a role list or tech stack
_HN_LOC_HINT = re.compile(
    r"\b(remote|onsite|on-site|hybrid|wfh|distributed|anywhere|worldwide|"
    r"\d+%\s*remote|remote[- ]first|based in|"
    r"USA?|U\.S\.?|UK|U\.K\.?|EU|EMEA|APAC|LATAM|Canada|Europe|Germany|France|India|Brazil|"
    r"Australia|Netherlands|Poland|Spain|Portugal|Ireland|Switzerland|Singapore|Japan|"
    r"SF|NYC|LA\b|Bay Area|Silicon Valley|"
    r"San Francisco|New York|Los Angeles|Seattle|Boston|Chicago|Denver|Austin|Atlanta|"
    r"Portland|Miami|Toronto|Vancouver|London|Berlin|Munich|Amsterdam|Paris|Dublin|"
    r"Barcelona|Lisbon|Zurich|Stockholm|Warsaw|Bangalore|Bengaluru|Tokyo)\b",
    re.I,
)


def _looks_like_company(name: str) -> bool:
    if not name or len(name) > 45:
        return False
    if len(name.split()) > 6 or "?" in name or "!" in name:
        return False
    if name.endswith((".", ":")) and not re.search(r"\b(Inc|LLC|Ltd|Co|Corp)\.$", name):
        return False
    if _HN_BAD_START.match(name):
        return False
    # a bare job title is not a company name
    if _ROLE_WORD.search(name) and not re.search(r"\b(labs?|ai|technologies|systems|inc|llc)\b", name, re.I):
        return False
    # "City, Country" in the first slot is a location, not a company
    if re.match(r"^[A-Z][a-zA-Z]+,\s+[A-Z][a-zA-Z]+$", name) and _HN_LOC_HINT.search(name):
        return False
    return bool(_HN_COMPANY_OK.match(name))


def _looks_like_location(seg: str) -> bool:
    if not seg or len(seg) > 70 or not _HN_LOC_HINT.search(seg):
        return False
    # reject role lists / tech stacks that happen to mention a country
    if _ROLE_WORD.search(seg) or seg.count("/") >= 2 or seg.count(",") >= 4:
        return False
    return True


def parse_hn_header(comment_text: str) -> dict:
    """Best-effort company / location / remote from the first line of an HN post.

    Returns company=None when the first line does not look like a job-posting header
    (e.g. the comment is a reply or a meta remark rather than a listing).
    """
    cleaned = clean_html(comment_text)
    first = cleaned.split("\n", 1)[0].strip().strip("*_ ").strip()
    parts = re.split(r"\s*[|•·]\s*|\s+[-–—:]\s+", first)
    parts = [p.strip(" *_|") for p in parts if p.strip(" *_|")]
    company = parts[0] if parts else ""
    company = _HN_YC_TAG.sub("", company).strip()
    company = re.sub(r"\s+(is hiring|hiring|are hiring|we'?re hiring).*$", "", company, flags=re.I).strip()
    company = re.sub(r"\s*\(\s*\S+\.\w{2,}\s*\)\s*$", "", company).strip()   # drop "(acme.io)"
    company = re.sub(r"\b(https?://|www\.)\S+", "", company).strip(" -|")
    if re.match(r"^[\w.-]+\.(com|io|ai|co|net|org|dev|app|xyz)$", company, re.I):
        company = re.sub(r"\.(com|io|ai|co|net|org|dev|app|xyz)$", "", company, flags=re.I)

    if not _looks_like_company(company):
        company = None

    location = ""
    for p in parts[1:6]:
        if _looks_like_location(p):
            location = re.sub(r"\s+", " ", p)[:60]
            break
    return {
        "company": company,
        "location_raw": location,
        "remote": classify_remote(first),
    }


# ---------------------------------------------------------------------- utilities

def epoch_to_date(v) -> str | None:
    if v is None:
        return None
    try:
        v = float(v)
        if v > 1e12:  # milliseconds
            v /= 1000
        return datetime.fromtimestamp(v, tz=timezone.utc).date().isoformat()
    except (ValueError, TypeError, OSError):
        return None


def iso_to_date(v) -> str | None:
    if not v:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(v))
    return m.group(1) if m else None


def blank_posting() -> dict:
    return {k: None for k in POSTING_FIELDS}

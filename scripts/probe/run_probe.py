"""
Schema-discovery probe for the Job Market Demand Report.
Hits every free source, saves raw JSON samples, and prints the field structure
so we can decide what maps into the normalized posting schema.
"""
import json, os, time, urllib.request, urllib.parse, urllib.error

UA = "teachlytech-job-demand-report/0.1 (schema probe; contact Thomas@teachlytech.info)"
OUT = os.path.join(os.path.dirname(__file__), "samples")
os.makedirs(OUT, exist_ok=True)

def fetch(url, headers=None, timeout=45):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read()

def save(name, obj):
    p = os.path.join(OUT, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    return p

def typ(v):
    if isinstance(v, dict): return "obj{" + ",".join(list(v.keys())[:6]) + "}"
    if isinstance(v, list):
        return f"list[{typ(v[0])}]" if v else "list[]"
    if isinstance(v, str): return f"str({len(v)})"
    return type(v).__name__

def dump_record(rec, indent="    "):
    for k, v in rec.items():
        line = f"{indent}{k}: {typ(v)}"
        if isinstance(v, str) and v:
            line += f"  = {v[:90]!r}"
        elif isinstance(v, (int, float, bool)) or v is None:
            line += f"  = {v!r}"
        print(line)

def hr(title):
    print("\n" + "=" * 100 + f"\n### {title}\n" + "=" * 100)

# ---------------------------------------------------------------- ATS: verify companies
hr("ATS company discovery — which of these are on Greenhouse / Lever / Ashby")
CANDIDATES = ["stripe","databricks","anthropic","openai","scale","ramp","brex","plaid","airbnb",
              "coinbase","reddit","discord","notion","figma","spotify","robinhood","instacart",
              "doordash","gitlab","hashicorp","snowflake","datadog","confluent","dbtlabs",
              "cruise","waymo","nuro","cohere","huggingface","perplexity","mistral","runwayml",
              "asana","dropbox","cloudflare","twitch","affirm","chime","gusto","rippling",
              "netflix","lyft","pinterest","squareup","block","toast","samsara","benchling"]
ats_hits = {"greenhouse": [], "lever": [], "ashby": []}
for co in CANDIDATES:
    for ats, url in [
        ("greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{co}/jobs"),
        ("lever",      f"https://api.lever.co/v0/postings/{co}?mode=json&limit=1"),
        ("ashby",      f"https://api.ashbyhq.com/posting-api/job-board/{co}"),
    ]:
        try:
            s, raw = fetch(url, timeout=20)
            d = json.loads(raw)
            n = len(d.get("jobs", d)) if isinstance(d, (list, dict)) else 0
            if s == 200 and n:
                ats_hits[ats].append((co, n))
        except Exception:
            pass
        time.sleep(0.15)
for ats, hits in ats_hits.items():
    print(f"  {ats:11}: " + ", ".join(f"{c}({n})" for c, n in hits))

# ---------------------------------------------------------------- Greenhouse full sample
hr("GREENHOUSE — full posting structure (stripe, content=true)")
s, raw = fetch("https://boards-api.greenhouse.io/v1/boards/stripe/jobs?content=true")
d = json.loads(raw)
save("greenhouse_stripe.json", {"meta": d.get("meta"), "jobs": d["jobs"][:5]})
print(f"  top keys: {list(d.keys())}  | total jobs: {len(d['jobs'])}")
data_jobs = [j for j in d["jobs"] if any(t in j["title"].lower() for t in ("data","machine learning","analytics","ml "))]
print(f"  data/ML-ish titles: {len(data_jobs)}  e.g. {[j['title'] for j in data_jobs[:5]]}")
dump_record(d["jobs"][0])

# ---------------------------------------------------------------- Lever full sample
hr("LEVER — full posting structure (first working company)")
lev_co = ats_hits["lever"][0][0] if ats_hits["lever"] else "spotify"
s, raw = fetch(f"https://api.lever.co/v0/postings/{lev_co}?mode=json")
d = json.loads(raw)
save(f"lever_{lev_co}.json", d[:5])
print(f"  company: {lev_co}  | postings: {len(d)}")
dump_record(d[0])
print("  --- nested: categories ---"); dump_record(d[0].get("categories", {}), "      ")
if d[0].get("salaryRange"):
    print("  --- nested: salaryRange ---"); dump_record(d[0]["salaryRange"], "      ")

# ---------------------------------------------------------------- Ashby full sample
hr("ASHBY — full posting structure (ramp, includeCompensation=true)")
s, raw = fetch("https://api.ashbyhq.com/posting-api/job-board/ramp?includeCompensation=true")
d = json.loads(raw)
save("ashby_ramp.json", {"apiVersion": d.get("apiVersion"), "jobs": d["jobs"][:5]})
print(f"  postings: {len(d['jobs'])}")
dump_record(d["jobs"][0])
if d["jobs"][0].get("compensation"):
    print("  --- nested: compensation ---"); dump_record(d["jobs"][0]["compensation"], "      ")

# ---------------------------------------------------------------- HN Who's Hiring
hr("HN WHO'S HIRING — thread discovery + comment structure")
s, raw = fetch("https://hn.algolia.com/api/v1/search?query=Ask%20HN%20Who%20is%20hiring&tags=story&hitsPerPage=20")
threads = [h for h in json.loads(raw)["hits"] if h["title"].startswith("Ask HN: Who is hiring?")]
print(f"  found {len(threads)} threads: {[t['title'].split('(')[-1].rstrip(')') for t in threads]}")
tid = threads[0]["objectID"]
s, raw = fetch(f"https://hn.algolia.com/api/v1/search?query=data+engineer&tags=comment,story_{tid}&hitsPerPage=50")
d = json.loads(raw)
save("hn_whoishiring_sample.json", {"thread": threads[0]["title"], "hits": d["hits"][:10]})
print(f"  thread {threads[0]['title']!r}: {d['nbHits']} comments match 'data engineer'")
dump_record(d["hits"][0])
print(f"\n  sample comment_text (raw, first 500):\n    {d['hits'][0]['comment_text'][:500]!r}")

# ---------------------------------------------------------------- USAJOBS Historic JOA
hr("USAJOBS HISTORIC JOA — listing structure (Data Science series 1560)")
s, raw = fetch("https://data.usajobs.gov/api/historicjoa?PositionSeries=1560&StartPositionOpenDate=2024-01-01&EndPositionOpenDate=2024-02-29")
d = json.loads(raw)
recs = d["data"]
save("usajobs_historicjoa_1560.json", {"data": recs[:10]})
print(f"  records: {len(recs)}  | statuses: {set(r.get('positionOpeningStatus') for r in recs)}")
dump_record(recs[0])
print("  --- nested: positionlocations[0] ---"); dump_record(recs[0]["positionlocations"][0], "      ")
print("  --- nested: jobcategories ---", recs[0].get("jobcategories"))
print("  --- nested: hiringpaths ---", recs[0].get("hiringpaths"))

hr("USAJOBS HISTORIC JOA — announcement TEXT (join by control number)")
cn = recs[0]["usajobsControlNumber"]
s, raw = fetch(f"https://data.usajobs.gov/api/historicjoa/announcementtext?UsaJobsControlNumbers={cn}")
d = json.loads(raw)
save("usajobs_announcementtext.json", d)
rec = (d.get("data") or [])[0]
print(f"  control number: {cn}  | text record keys: {list(rec.keys())}")
for k in ("summary","duties","majorDutiesList","requirementsQualifications","requirementsEducation"):
    v = rec.get(k) or ""
    print(f"    {k} ({len(v)} chars): {v[:160]!r}")

print("\n\nAll raw samples written to:", OUT)
print("Files:", sorted(os.listdir(OUT)))

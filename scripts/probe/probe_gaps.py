import json, time, urllib.request
UA = "teachlytech-job-demand-report/0.1 (schema probe)"
def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read()

print("### LEVER discovery (fixed) — test data/AI companies")
LEVER_CANDIDATES = ["spotify","plaid","palantir","netflix","github","kickstarter","shopify","doordash",
                    "attentive","ramp","brex","nubank","mistral","voleon","hometap","wealthsimple",
                    "sardine","fanatics","valon","eventbrite","matchgroup","lyra-health","gopuff"]
for co in LEVER_CANDIDATES:
    try:
        s, raw = fetch(f"https://api.lever.co/v0/postings/{co}?mode=json")
        d = json.loads(raw)
        if isinstance(d, list) and d:
            print(f"  {co:16} {len(d):4} postings  sample={d[0].get('text')!r}  hasSalaryRange={'salaryRange' in d[0]}")
    except Exception as e:
        pass
    time.sleep(0.15)

print("\n### LEVER salaryRange presence — scan spotify postings")
s, raw = fetch("https://api.lever.co/v0/postings/spotify?mode=json")
d = json.loads(raw)
with_sr = [p for p in d if p.get("salaryRange")]
print(f"  {len(with_sr)}/{len(d)} have structured salaryRange")
if with_sr:
    print("  example:", json.dumps(with_sr[0]["salaryRange"]))
print("  additionalPlain sample w/ comp text:", next((p["additionalPlain"][:200] for p in d if "base range" in (p.get("additionalPlain") or "").lower()), None))

print("\n### USAJOBS Historic JOA — pagination test (broad query, no series filter)")
s, raw = fetch("https://data.usajobs.gov/api/historicjoa?StartPositionOpenDate=2024-01-01&EndPositionOpenDate=2024-01-07")
d = json.loads(raw)
print(f"  top keys: {list(d.keys())}")
print(f"  records: {len(d.get('data', []))}")
print(f"  last 500 chars of raw: {raw[-500:].decode('utf-8','replace')}")

print("\n### USAJOBS Historic JOA — which PositionSeries codes matter for data/AI roles")
# 1560 Data Science, 1550 Computer Science, 0343 Mgmt/Program Analysis, 1529 Math Statistician,
# 1530 Statistician, 2210 IT Management, 0110 Economist, 1515 Operations Research
for series, label in [("1560","Data Science"),("1550","Computer Science"),("2210","IT Management"),
                      ("1529","Math Statistician"),("1530","Statistician"),("0343","Program Analysis"),
                      ("1515","Operations Research")]:
    try:
        s, raw = fetch(f"https://data.usajobs.gov/api/historicjoa?PositionSeries={series}&StartPositionOpenDate=2024-01-01&EndPositionOpenDate=2024-01-31")
        d = json.loads(raw)
        recs = d.get("data", [])
        titles = list({r.get("positionTitle") for r in recs})[:4]
        print(f"  {series} {label:20} {len(recs):4} in Jan 2024   e.g. {titles}")
    except Exception as e:
        print(f"  {series} {label:20} ERROR {e}")
    time.sleep(0.2)

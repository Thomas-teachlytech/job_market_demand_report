# Field map — source responses → normalized posting schema

Verified by live probes on 2026-08-31. Raw samples in `samples/`.

## Normalized posting schema (one row per job)

| field | type | notes |
|---|---|---|
| `posting_id` | str | `"{source}:{source_id}"` |
| `source` | str | greenhouse \| lever \| ashby \| hn \| usajobs |
| `company` | str | |
| `title_raw` | str | as posted |
| `title_norm` | str | role cluster, derived (Data Analyst / Data Engineer / Data Scientist / Analytics Engineer / ML Engineer / AI Engineer / …) |
| `seniority` | str | intern \| junior \| mid \| senior \| staff \| lead \| manager \| unknown — derived |
| `location_raw` | str | |
| `locations` | list[str] | |
| `remote` | str | remote \| hybrid \| onsite \| unknown |
| `country` | str | |
| `description` | str | cleaned plaintext — feeds skill extraction + display |
| `department` | str? | |
| `team` | str? | |
| `employment_type` | str | fulltime \| contract \| intern \| temporary \| unknown |
| `salary_min` / `salary_max` | float? | normalized to annual USD |
| `salary_currency` | str | |
| `salary_period` | str | year \| hour (pre-normalization) |
| `salary_source` | str | posted \| predicted \| parsed_text |
| `posted_date` | date | |
| `closed_date` | date? | |
| `status` | str | open \| closed \| filled \| canceled \| unknown |
| `url` | str | |
| `occupation_code` | str? | USAJOBS series |
| `skills` | list[str] | populated later by extractor |
| `raw` | dict | original record, kept for reprocessing |

## Per-source mapping

### Greenhouse — `GET boards-api.greenhouse.io/v1/boards/{co}/jobs?content=true`
Per-company. Stripe=569, Databricks=856, Anthropic=570, Datadog=452, Waymo=349 jobs. No pagination.

| normalized | from | note |
|---|---|---|
| source_id | `id` | |
| company | `company_name` | |
| title_raw | `title` | |
| location_raw | `location.name` | |
| locations | `offices[].location` | |
| description | `content` | **double HTML-escaped** — `html.unescape()` twice, then strip tags |
| department / team | `departments[0].name` / `departments[-1].name` | |
| posted_date | `first_published` | |
| url | `absolute_url` | |
| (bonus) | `education` | "education_required" etc. |
| salary | — | not in feed; skip |
| status | — | feed lists open roles only → `open` |

### Lever — `GET api.lever.co/v0/postings/{co}?mode=json`
Per-company. Spotify=90, Palantir=308, Gopuff=816. Adoption has thinned — fewer data/AI companies than Greenhouse/Ashby.

| normalized | from | note |
|---|---|---|
| source_id | `id` | |
| title_raw | `text` | |
| location_raw / locations | `categories.location` / `categories.allLocations` | |
| remote | `workplaceType` | remote \| hybrid \| on-site |
| country | `country` | |
| description | `descriptionPlain` + `lists[].text/content` + `additionalPlain` | |
| department / team | `categories.department` / `categories.team` | |
| employment_type | `categories.commitment` | Permanent / Intern / Contract |
| salary | regex on `additionalPlain` | structured `salaryRange` is 0/90 populated — always parse text: `"base range … $107,483 – $153,547 USD"`; salary_source=parsed_text |
| posted_date | `createdAt` | epoch ms |
| url | `hostedUrl` | |
| status | — | `open` |

### Ashby — `GET api.ashbyhq.com/posting-api/job-board/{co}?includeCompensation=true`
Per-company. OpenAI=753, Snowflake=390, Cohere=146, Perplexity=97, Notion, Plaid, Ramp, Benchling. **Best AI-lab coverage + best salary data.**

| normalized | from | note |
|---|---|---|
| source_id | `id` | |
| title_raw | `title.strip()` | leading spaces common |
| location_raw / locations | `location` / + `secondaryLocations[].location` | |
| remote | `workplaceType` (Remote/Hybrid/OnSite) or `isRemote` | |
| description | `descriptionPlain` | already clean |
| department / team | `department` / `team` | |
| employment_type | `employmentType` | FullTime / Contract / Intern / Temporary |
| salary_min/max | `compensation.summaryComponents[]` where `compensationType=="Salary"` → `minValue`/`maxValue`; `interval`→period; `currencyCode` | fallback: parse `compensation.scrapeableCompensationSalarySummary` `"$211.4K - $290.6K"`; salary_source=posted |
| posted_date | `publishedAt` | |
| url | `jobUrl` | |
| status | `isListed` | true → `open` |

### HN "Who is hiring" — `GET hn.algolia.com/api/v1/search?query={kw}&tags=comment,story_{threadId}`
Cross-company full-text. Get thread IDs first (`tags=story`, filter titles `Ask HN: Who is hiring?`). Historical back to 2011. No auth, 10k/hr.

| normalized | from | note |
|---|---|---|
| source_id | `objectID` | |
| company | parse `comment_text` before first `<p>`, split on ` \| ` or ` - `, take [0] | convention varies by poster/era — heuristic |
| title_raw | same first line, later segment if present | often absent → leave null, rely on skill extraction over full text |
| location_raw / remote | first-line tokens (`REMOTE`, city names) | heuristic |
| description | `comment_text` | `html.unescape`, `<p>`→`\n\n`, strip tags |
| salary | regex `$NNNk` / `$NN,NNN` ranges over text | salary_source=parsed_text |
| posted_date | `created_at_i` | epoch |
| closed_date | thread month + ~30d | postings implicitly expire |
| status | `closed` if thread > ~45d old | |
| url | `news.ycombinator.com/item?id={objectID}` | |
| (bucket) | `story_title` | thread month for trend lines |

### USAJOBS Historic JOA — listing + text join
- List: `GET data.usajobs.gov/api/historicjoa?PositionSeries={code}&StartPositionOpenDate=&EndPositionOpenDate=`
- Text: `GET data.usajobs.gov/api/historicjoa/announcementtext?UsaJobsControlNumbers={cn,cn,...}`
- **No auth.** Page cap 500 rows → `paging.metadata.continuationToken` appears; query per-series-per-month to stay under cap.
- Series for data/AI: **1560** Data Science, **1529** Math Statistician, **1530** Statistician, **1515** Operations Research (all on-target); **1550** Computer Science (noisy, title-filter); skip 2210/0343 (too generic).
- Drop rows with `"WITHOUT COMPENSATION"` in title.

| normalized | from | note |
|---|---|---|
| source_id | `usajobsControlNumber` | |
| company / department | `hiringAgencyName` / `hiringDepartmentName` | |
| title_raw | `positionTitle` | |
| location_raw / locations | `positionlocations[].{City,State}` | |
| remote | `teleworkEligible` Y/N | weak |
| description | join `summary` + `majorDutiesList` (`|`→`\n`) + `duties` + `requirementsQualifications` | strip `<strong>`/`<br>`; `requirementsEducation` is OPM boilerplate — low weight |
| employment_type | `appointmentType` + `workSchedule` | |
| salary_min/max | `minimumSalary` / `maximumSalary` | `salaryType` "Per Year"→year / "Per Hour"→hour; USD; salary_source=posted |
| posted_date / closed_date | `positionOpenDate` / `positionCloseDate` | |
| status | `positionOpeningStatus` | "Job closed"→closed, "Candidate selected"→filled, "Job canceled"→canceled, "Applications under review"→closed |
| occupation_code | `jobcategories[].series` | can be multiple |
| (bonus) | `minimumGrade`/`maximumGrade`, `securityClearanceRequired` | |

## Shared cleaning utilities needed

1. `clean_html(s, unescape_twice=False)` — unescape entities, `<br>|<p>`→newline, strip tags, collapse whitespace
2. `parse_salary_text(s)` — handles `"$107,483 – $153,547"`, `"$211.4K - $290.6K"`, `"$150k"`, `"up to $200,000"`
3. `normalize_salary(min, max, period, currency)` → annual USD (hourly ×2080; FX table for non-USD)
4. `title_to_cluster(title)` — dict/regex → role cluster
5. `title_to_seniority(title, description)` — intern…principal
6. `parse_hn_header(comment_text)` — company / location / remote / type from first line

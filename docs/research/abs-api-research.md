# ABS API Ecosystem — Research Notes (Ver. 3 — Corrected 2026-11-23)

> **Reconciliation status, 2026-12-04:** The superseded claims listed in the continuity note §7 and published-table reconciliation §8 are reconciled below. The [claim register](reconciliation-status.md) records every disposition and source. These are integrations of recorded 2026-11-23 probes, not new live checks. Use the corrected text and register instead of the former claims. Historical test logs remain historical.

> Date: 2026-11-23  
> Corrections applied per Orca review (orchestration msg_55257aa55d90)  
> All endpoint tests run live on 2026-11-23 UTC  
> Model: claude-sonnet-5-5 (pinned via Claude Code, authenticated via Pro account)  
> Project: ABSdataAPI — PoC for RBA automated data ingestion

> **Related:** this note is the implementation evidence for the pipeline. The design rationale is in the
> [central bank ingestion report](central-bank-ingestion/report.md): how RBA, Fed, Bundesbank and BoK pull
> national statistics, and why the PoC uses a bounded, auditable pull. The Australian source notes are in
> [australia-rba.md](central-bank-ingestion/notes/australia-rba.md).

---

## 1. The Three ABS APIs

| API | Status | Auth | Base URL | Data Scope | Custom Queries? |
|---|---|---|---|---|---|
| **Data API** | Beta (since Nov 2024 update) | None — key-free | `https://data.api.abs.gov.au/rest/` | All ABS data — economic, social, Census (~1,200+ dataflows) | Yes — SDMX 2.1 dimensional queries |
| **Indicator API** | Live/Production | API key required (email form → api.data@abs.gov.au) | `https://indicator.api.abs.gov.au/v1/` | 22 curated headline dataflows only | No — returns whole dataset per dataflow |
| **Time Series Directory API** | Live | None | `https://abs.gov.au/servlet/TSSearchServlet` | Metadata only — catalogue numbers, table titles, series IDs | Yes — search params (catno, ttitle, sid, ptitle) |

### Key difference

- **Data API** = free, open, detailed, customisable, but Beta quality/no SLA. Use for PoC.
- **Indicator API** = production-grade, but requires bureaucratic key request (DOCX form → email `api.data@abs.gov.au`, ~week turnaround). Limited to 22 topics. No SLA documented.
- **Time Series Directory API** = use for *discovery*: find series IDs to feed into the Data API. XML output only.

---

## 2. Data API — Technical Details

### Protocol
SDMX 2.1 REST — the international standard for statistical data exchange.

### URL structure
```
https://data.api.abs.gov.au/rest/data/{agencyId},{dataflowId},{version}/{dataKey}?{params}
```

### Format options
| Parameter | Notes |
|---|---|
| `format=csv` | SDMX-CSV. Required for >100K obs (unverified hard limit, community-reported). |
| `format=jsondata` | SDMX-JSON. May be rejected for large responses. |
| `format=structurespecificdata` | SDMX-XML (default). Verbose. |

### Query parameters — all verified live
| Parameter | Verified? | Example |
|---|---|---|
| `startPeriod` / `endPeriod` | ✅ YES | `startPeriod=2026-01&endPeriod=2026-03` |
| `lastNObservations=N` | ✅ YES | Returns N observations per series |
| `firstNObservations=N` | ✅ YES | Returns first N observations per series |
| `updatedAfter={ISO datetime}` | ⚠️ **Experimental — unreliable** | See subsection below |
| `dimensionAtObservation` | ✅ YES | Controls pivot orientation |

### updatedAfter — experimental, not production-ready
- **Initial test:** empty result for `updatedAfter=2026-11-01T00:00:00Z` on Oct 2026 LF data (which was published earlier). This suggested it works but was not a rigorous test.
- **Independent probe findings (2026-11-23 UTC):**
  - Single-series query with `updatedAfter=2025-01-01T00:00:00Z` terminated mid-transfer after HTTP 200.
  - All-series version with date range + `updatedAfter` returned a June row despite a January range before transfer failure.
  - Far-future cutoff gave 404 NoRecordsFound.
- **Conclusion: Do not rely on `updatedAfter` for production.** Behaviour is unreliable under load. Prefer:
  - **Bounded time-slice snapshots:** `startPeriod=X&endPeriod=Y` to cut the data into windows
  - **Value comparison:** store every (key, OBS_VALUE) and compare on each poll
  - **Complete-response validation:** verify total row count matches expected count per slice
- **ABS gateway limits:** The ABS troubleshooting page documents **30-second timeout** and **10 MB response size** limits on the API gateway. Queries approaching either limit may terminate mid-transfer — split large queries into smaller time windows.

### Metadata API — verified live
```
GET /rest/dataflow?detail=allstubs
  → Lists ALL dataflows (~1,200+ entries, 106K chars of output)

GET /rest/dataflow/ABS/{ID}?format=json-structure-2.0.0
  → Single dataflow structure with version, dimensions, description, methodology link
```

### Known limitations (all claims qualified — community-reported, not ABS-documented)

| Claim | Evidence | Status |
|---|---|---|
| 1M observation cap per request | From community repos | **Unverified** — no ABS documentation confirms this |
| 100K+ obs requires CSV | From community repos | **Unverified** — may be server-enforced for JSON only |
| Rate limiting (429) | OpenAPI spec lists 429 response | **Reasonable assumption** — threshold undocumented |
| Data may lag website by hours | Community report | **Unverified** — update timing not documented by ABS |

---

## 3. Indicator API — Technical Details

### URL structure
```
https://indicator.api.abs.gov.au/v1/data/{dataflowIdentifier}/{format}
```

- No custom filters — returns the full dataset for the dataflow
- Format: `json`, `csv`, `xml`
- Dataflow identifiers: `CPI_H`, `CPI_Q_H`, `LF_H`, `GDPE_H`, `WPI_H`, etc. (22 total)

### Authentication
Header: `x-api-key: <your_key>`
Request form: download DOCX from ABS → fill → email `api.data@abs.gov.au`

### Confirmed dataflows
| ID | Topic |
|---|---|
| `AWE_H` | Average Weekly Earnings |
| `BA_GCCSA_H` | Building Approvals by GCCSA |
| `BOP_H` | Balance of Payments |
| `CAPEX_H` | Private Capital Expenditure |
| `CPI_H` | Consumer Price Index (headline) |
| `CPI_Q_H` | CPI Quarterly |
| `GDPE_H` | GDP (Expenditure) |
| `HSI_M_H` | Monthly Household Spending |
| `ITGS_H` | International Trade in Goods |
| `ITPI_EXP_H` | Export Price Index |
| `ITPI_IMP_H` | Import Price Index |
| `JV_H` | Job Vacancies |
| `LEND_H` | Lending Indicators |
| `LF_H` | Labour Force |
| `PPI_FD_H` | Producer Price Index — Final Demand |
| `QBIS_H` | Quarterly Business Indicators |
| `RT_H` | Retail Trade — **Note: RT ceased in Data API (historical only); verify Indicator API status** |
| `WPI_H` | Wage Price Index |

**Note:** `MBTI_H` (Monthly Business Turnover) is an **Indicator API dataflow identifier**. Its Data API equivalent is `BUSINESS_TURNOVER`, which has live metadata labelled **CEASED** (confirmed 2026-11-23). Verify Indicator API status with a key before relying on MBTI_H.

---

## 4. CPI Dataflows — Corrected Status (Verified Live 2026-11-23)

Both `CPI` (2.0.0) and `CPI_Q` (1.0.0) are **active** — they serve different scopes. CPI_M is ceased.

| Dataflow | Ver | Status | Scope | Q3 2026 row count | Historical depth |
|---|---|---|---|---|---|
| **CPI** | 2.0.0 | **Active in the recorded probes** | Monthly (FREQ=M) and quarterly (FREQ=Q). Headline original CPI uses September 2025 = 100. Do not apply this base to every SA series. See continuity F6. | 24,165 M + 412 Q rows | Quarterly All groups: 1948-Q3; monthly: 2024-04, per continuity F1 |
| **CPI_Q** | 1.0.0 | **Active — reinstated April 2026** (per ABS API Updates). Dedicated quarterly feed. Different scope from CPI(2.0.0): 96 Q rows vs 412 Q rows for same Q3. | Quarterly only. More selective dimension set than CPI(2.0.0) quarterly subset. | 96 Q rows | Earliest required-series periods unresolved; see C9 below |
| **CPI_M** | 1.2.0 | **CEASED** — description: "CEASED - Dataset: CPI_M". | Monthly CPI Indicator (Cat 6484.0). Replaced operationally by complete monthly CPI, but the histories are different statistics, not interchangeable or a simple rebase. See continuity F3. | N/A | 2017-09 onward (historical) |

**Recommendation, reconciled 2026-12-04:** Use `CPI(2.0.0)` `FREQ=Q`, `TSEST=10` for headline original quarterly CPI. Use `CPI_Q(1.0.0)` for the pre-October-2025-basis quarterly SA and underlying measures. A pipeline needing both must ingest both flows. See [continuity F3](abs-series-continuity.md#f3-the-same-series-key-in-a-successor-dataflow-is-a-different-statistic) and [published-table reconciliation §4](published-table-reconciliation.md#4-case-study-2--consumer-price-index-cpi-200--cpi_q-100-vs-64010-excel-vs-rba-tables-g1--g4).

**Base qualification:** The continuity F6 probes recorded 18 monthly SA series anchored at April 2024 despite `BASE_PERIOD=25` labels. Do not infer the base from a label or one observation equal to 100. Apply base-type-aware checks. Supersedes the blanket September 2025 base claim in §4 and §5.

**CPI_Q history:** The former blanket `1972+` entry is not a verified earliest period for each series. Unresolved: query each required `CPI_Q(1.0.0)` key with `firstNObservations=1` and record its earliest period before asserting coverage. See register C9.

---

## 5. RBA-Core Data Coverage — Tested vs Candidate Dataflows

**Note:** CPI(2.0.0), CPI_Q(1.0.0), CPI_M(1.2.0), LF(1.0.0), RT(1.0.0), BOP(1.0.0), QBIS(1.0.0), CAPEX(1.0.0), LABOUR_ACCT_Q(1.1), ANA_AGG(1.0.0), WPI(1.2.0) and ITGS(1.2.0) have been verified — the first nine via metadata endpoints (HTTP 200), the last three via independent bounded data queries (HTTP 200). All other entries below are **candidates** — their Data API IDs and versions must be verified with a metadata or data query before use. The Indicator API `_H` suffix does not carry over to the Data API.

### Verified (metadata endpoint returned 200)
| Dataset | Dataflow ID | Ver | Cat No. | Freq | Notes |
|---|---|---|---|---|---|
| Consumer Price Index (monthly+quarterly combined) | `CPI` | 2.0.0 | 6401.0 | M+Q | Headline original base: September 2025 = 100. Monthly SA exceptions and the quarterly source-selection rule are in §4. |
| Consumer Price Index (quarterly only) | `CPI_Q` | 1.0.0 | 6401.0 | Q | Quarterly index, reinstated April 2026 (per ABS Updates), different scope from CPI(2.0.0). |
| Labour Force | `LF` | 1.0.0 | 6202.0 | M | Employed/Unemployed (000s), participation rate %, unemployment rate %, underemployment rate %, hours worked, by sex/state/age. |
| National Accounts Key Aggregates (GDP) | `ANA_AGG` | 1.0.0 | 5206.0 | Q | Independent HTTP 200 data observation: 2026-Q1 via `ANA_AGG/M1.GPM.20.AUS.Q`. |
| Wage Price Index | `WPI` | 1.2.0 | 6345.0 | Q | Independent HTTP 200 data observation: 2026-Q1 via `WPI/all` (bounded). |
| International Trade in Goods | `ITGS` | 1.2.0 | 5368.0 | M | Independent HTTP 200 data observation: Jan 2026 via `ITGS/all` (bounded). |
| Balance of Payments | `BOP` | 1.0.0 | 5302.0 | Q | Current account, capital/financial account. Recorded data through 2026-Q2 in reconciliation §8. The NonProductionDataflow flag does not establish currentness. |
| Business Indicators | `QBIS` | 1.0.0 | 5676.0 | Q | Profits, sales, wages, inventories by industry. Check served periods for currentness, not the NonProductionDataflow flag. |
| Private New Capital Expenditure | `CAPEX` | 1.0.0 | 5625.0 | Q | Actual + expected capex by asset type, industry. Check served periods for currentness, not the NonProductionDataflow flag. |
| Labour Account Australia | `LABOUR_ACCT_Q` | 1.1 | 6150.0.55.003 | Q | Jobs, Persons, Hours, Payments by industry. Check served periods for currentness, not the NonProductionDataflow flag. |

### Candidates (Data API IDs to verify before use)
Entries below use IDs drawn from the Indicator API spec or community sources. **Provenance: unverified.** Query `/rest/dataflow/ABS/{ID}?format=json-structure-2.0.0` before relying on them.

| Dataset | Candidate ID | Cat No. (candidate) | Freq | Notes |
|---|---|---|---|---|
| Retail Trade (ceased) | `RT` | 8501.0 | M | CEASED — metadata confirmed on 2026-11-23, historical data reachable. |
| Monthly CPI Indicator (ceased) | `CPI_M` | 6484.0 | M | CEASED — metadata confirmed on 2026-11-23, 2017-2024 historical reachable. |
| Household Spending Indicator | `HSI_M` | 5682.0 | M | Candidate — verify ID. |
| Producer Price Index — Final Demand | `PPI_FD` | 6427.0 | Q | Candidate — verify ID. |
| Building Approvals (GCCSA) | `BA_GCCSA` | 8731.0 | M | Candidate — verify ID. |
| Average Weekly Earnings | `AWE` | 6302.0 | M | Candidate — verify ID. |
| Lending Indicators Housing | `LEND_HOUSING` | 5601.0 | M | Candidate — verify ID. |
| Job Vacancies | `JV` | 6354.0 | Q | Candidate — verify ID. |
| Estimated Resident Population | `ERP_Q` | 3101.0 | Q | Candidate — verify ID. |
| Residential Dwellings | `RES_DWELL_ST` | 6432.0 | Q | Candidate — verify ID. |
| Labour Force by Age | `LF_AGE` | 6291.0.55.001 | M | Candidate — verify ID. |
| Selected Living Cost Indexes | — | 6467.0 | Q | Dataflow ID unknown — search required. |
| International Trade Price Indexes | `ITPI_EXP_H` / `ITPI_IMP_H` | 6457.0 | Q | `_H` suffix indicates Indicator API; Data API ID unknown. |
| Modellers' Database | — | 1364.0.15.003 | Q | Dataflow ID unknown — search required. |

---

## 6. Release Schedule & Timing

| Dataset | Cadence | Notes |
|---|---|---|
| CPI (monthly) | Last Wednesday of following month | Embargo lifts and website releases generally at 11:30am Canberra; Indicator API publishes at embargo lift ([ABS pre-release policy](https://www.abs.gov.au/about/legislation-and-policy/policy-pre-release-access-abs-statistics)) |
| CPI (quarterly) | ~5 weeks after quarter end | Same embargo time |
| Labour Force | Monthly | Same |
| National Accounts | Quarterly (~9 weeks after quarter end) | Same |
| WPI | Quarterly | Same |
| International Trade | Monthly | Same |

**Release timing (official):** The [ABS Policy on Pre-Release Access](https://www.abs.gov.au/about/legislation-and-policy/policy-pre-release-access-abs-statistics) states that the ABS releases content to all users at the same time via its website, "in general" at 11.30am Canberra time. The **Indicator API** provides key economic data as soon as the embargo lifts at 11.30am. The policy doesn't mention the Data API.

**Data API availability timing:** The Beta **Data API**'s post-embargo arrival time is **variable and not ABS-documented**. The "~12:30pm" claim is a **community assumption**. The ABS API page specifies release date but not Data API update time. Data may appear on the ABS website (Excel) and Indicator API before the Data API. The PoC should poll after 12:00pm Canberra time on release days and accept variable latency. Retail Trade is ceased — no new releases expected.

> **Related:** pre-release and lock-up arrangements between the ABS and RBA are covered in
> [Australia pairs an embargo-lift API with opaque RBA plumbing](central-bank-ingestion/report.md#australia-pairs-an-embargo-lift-api-with-opaque-rba-plumbing)
> and in [australia-rba.md §3](central-bank-ingestion/notes/australia-rba.md#3-abs-pre-release-and-embargo-arrangements-with-the-rba-and-treasury).

---

## 7. Data Explorer (Visual/UI Layer)

URL: `https://dataexplorer.abs.gov.au/`

- Browser-based UI built on top of the Data API
- Browse, filter, chart, export (Excel/CSV), bookmark/share table views
- **Developer API tab** auto-generates full API calls for any table you build — useful for constructing Data API queries visually
- Beta quality — may lag latest releases

---

## 8. Known Limitations & Pitfalls

1. **Data API is Beta** — no SLA, performance may degrade under load. **30-second timeout and 10 MB response size** gateway limits documented on ABS troubleshooting page.
2. **Dimension codes require metadata resolution.** Codes can be numeric or textual. Inline CSV labels, referenced codelists and a direct codelist endpoint were verified in the recorded probes. See [reconciliation §2](published-table-reconciliation.md#absence-of-abs-series-ids-and-verified-codelist-resolution) for exact requests. Codelist membership does not prove that observations exist. Validate key arity and availability using a bounded data probe or `availableconstraint` as described in reconciliation §8.
3. **Version numbers differ by dataflow** — e.g. `ABS,CPI,2.0.0` vs `ABS,LF,1.0.0`; discover via `/rest/dataflow/ABS/{ID}?format=json-structure-2.0.0`.
4. **1M obs cap and CSV requirement** — community-reported but **not ABS-documented**. The 10MB gateway limit may be the actual constraint. Test empirically.
5. **`updatedAfter` is unreliable** — initial test passed but independent probe found mid-transfer failures and inconsistent results. Do not rely on it for production. Use bounded time-slice snapshots and value comparison instead.
6. **Indicator API needs bureaucratic key request** — ~week turnaround from email to provisioned key.
7. **Time Series Directory API returns only XML metadata** — not usable for bulk data retrieval.
8. **Data may lag the ABS website** — published Excel files arrive first, API updated within hours (community report, unverified).
9. **NonProductionDataflow is not a currentness test.** Continuity F7 recorded it on all 15 audited flows, including live and ceased flows. Its exact semantics remain undocumented. Check actual served periods and release context.

10. **Versions do not establish continuity.** The versions in §5 are the selected recorded versions, not an exhaustive version inventory. Continuity F1 records five flows with multiple available versions and old versions that stop silently. F8 records continuous headline LF keys through 2026-10 but LF_EDU stopping after 2026-03. These observations are dated 2026-11-23. Re-check metadata and served periods before use.
11. **DECIMALS is not a general rounding rule.** Reconciliation §8 records it populated only in LF within the audited scope. Preserve source precision and use documented, comparison-specific rounding rules.

---

## 9. Suggested PoC Architecture

> **Design rationale:** the report's [conclusion](central-bank-ingestion/report.md#conclusion) compares this
> design with how the five central banks ingest data. It also compares the jurisdictions in the
> [comparison matrix](central-bank-ingestion/report.md#master-comparison-matrix-public-dissemination-vs-documented-internal-ingestion).


### Phase 1 — Core Ingestion Pipeline (free, keyless)
```
[cron: M-F 12:00pm Canberra (poll after 12:00, accept variable latency)]
       │
       ▼
  Poll Data API using bounded time-slice snapshots (NOT updatedAfter)
    ├── CPI(2.0.0): startPeriod=YYYY-MM&endPeriod=YYYY-MM (monthly)
    ├── CPI(2.0.0) FREQ=Q: headline original quarterly CPI
    ├── CPI_Q(1.0.0): quarterly SA and underlying measures on the older basis
    ├── LF(1.0.0):   startPeriod=YYYY-MM&endPeriod=YYYY-MM (monthly)
    ├── ANA_AGG(1.0.0): startPeriod=YYYY&endPeriod=YYYY    (quarterly)
    └── WPI(1.2.0):  startPeriod=YYYY&endPeriod=YYYY       (quarterly)
       │
       ▼
  Resolve codelists → human-readable labels
       │
       ▼
  Store every (key, OBS_VALUE) — compare on each poll to detect changes
       │
       ▼
  Write CSV/Parquet + provenance metadata (fetch_timestamp, dataflow_version, response_size)
       │
       ▼
  Validate: complete-response (check expected vs actual row count per slice)
       │
       ▼
  Log: new observations, revisions (value diff), gaps, gateway limit warnings
```

### Phase 2 — Expand
- Add more active dataflows (ITGS, PPI_FD, BUS_IND, HSI_M, RES_DWELL_ST, etc.)
- Build metadata registry (cache codelists, dataflow versions, dimension schemas)
- Dashboard showing last-fetched status per dataflow
- Test Indicator API after obtaining key (may add release-day latency improvement)

### Phase 3 — Economists' Consumption Layer
- SQL/Parquet database served to RStudio, Python notebook, or Tableau
- Scheduled refresh with delta detection and revision alerting

---

## 10. Useful Existing Repos & Tools

- **BillyBodean/abs-data-api** — Python scripts with 20 preset queries for common indicators (CPI, LF, GDP, WPI). Good reference for dimension key patterns.
- **Bigred97/abs-mcp** — MCP server wrapping ABS Data API with plain-English filters for 10 curated dataflows. Good for agent access.
- **ajsinha/sajhamcpserver** — Another MCP wrapper with CPI/GDP/Labour Force tools.
- **ausdata.io** — 23 curated ABS datasets as single-call API; nice documentation standard.
- **Starwell** — Indexes 1,235 ABS datasets with series IDs.

---

## 11. Primary Sources

- **ABS API Landing Page:** [https://www.abs.gov.au/statistics/application-programming-interfaces-apis](https://www.abs.gov.au/statistics/application-programming-interfaces-apis) — (last updated 23/03/2022)
- **ABS Data API Troubleshooting:** [https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide/troubleshooting](https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide/troubleshooting) — Documents 30s timeout and 10MB gateway size limits
- **ABS Data API User Guide:** [https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide](https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide)
- **ABS API Updates:** [https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide/updates](https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide/updates) — CPI_Q reinstatement, CPI base period changes
- **CPI Methodology:** [https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/consumer-price-index-australia/latest-release#methodology](https://www.abs.gov.au/statistics/economy/price-indexes-and-inflation/consumer-price-index-australia/latest-release#methodology)
- **Labour Force Methodology:** [https://www.abs.gov.au/statistics/labour/employment-and-unemployment/labour-force-australia/latest-release#methodology](https://www.abs.gov.au/statistics/labour/employment-and-unemployment/labour-force-australia/latest-release#methodology)

### Test Request Log (executed 2026-11-23 UTC)

All relative to `https://data.api.abs.gov.au/rest/`:

| Endpoint | Result |
|---|---|
| `GET /data/ABS,CPI,2.0.0/all?format=csv&lastNObservations=4` | ✅ ~1.8M chars, M+Q rows |
| `GET /data/ABS,CPI,2.0.0/all?format=csv&startPeriod=2026-01&endPeriod=2026-03` | ✅ CPI data for Jan-Mar 2026 |
| `GET /data/ABS,CPI,2.0.0/3.30002.10.50.M?format=csv&startPeriod=2026-01&endPeriod=2026-01` | ✅ Single-series tested by probe |
| `GET /data/ABS,LF,1.0.0/all?format=csv&lastNObservations=4` | ✅ ~46K chars |
| `GET /data/ABS,LF,1.0.0/all?format=csv&startPeriod=2026-10&endPeriod=2026-10` | ✅ Oct 2026 data returned |
| `GET /data/ABS,ANA_AGG,1.0.0/M1.GPM.20.AUS.Q?format=csv&startPeriod=2026-Q1&endPeriod=2026-Q1` | ✅ Independent HTTP 200 data observation |
| `GET /data/ABS,WPI,1.2.0/all?format=csv&startPeriod=2026-Q1&endPeriod=2026-Q1` | ✅ Independent HTTP 200 data observation |
| `GET /data/ABS,ITGS,1.2.0/all?format=csv&startPeriod=2026-01&endPeriod=2026-01` | ✅ Independent HTTP 200 data observation |
| `GET /data/ABS,LF,1.0.0/all?...&updatedAfter=2026-11-01T00:00:00Z` | ⚠️ Empty result (data older than cutoff) |
| `GET /data/ABS,CPI_Q,1.0.0/all?format=csv&firstNObservations=2` | ✅ 2 quarterly rows |
| `GET /data/ABS,CPI_M,1.2.0/all?format=csv&firstNObservations=2` | ✅ 2 monthly indicator rows (historical) |
| `GET /data/ABS,RT,1.0.0/all?format=csv&firstNObservations=1` | ✅ Historical RT data (1982-04 onward) |
| `GET /data/ABS,RT,1.0.0/all?format=csv&startPeriod=2026-09&endPeriod=2026-09` | ✅ NoRecordsFound (ceased) |
| `GET /rest/dataflow/ABS/CPI?format=json-structure-2.0.0` | ✅ Ver 2.0.0, active |
| `GET /rest/dataflow/ABS/CPI_Q?format=json-structure-2.0.0` | ✅ Ver 1.0.0, active |
| `GET /rest/dataflow/ABS/CPI_M?format=json-structure-2.0.0` | ✅ CEASED metadata |
| `GET /rest/dataflow/ABS/RT?format=json-structure-2.0.0` | ✅ CEASED metadata |
| `GET /rest/dataflow/ABS/BOP?format=json-structure-2.0.0` | ✅ Ver 1.0.0 |
| `GET /rest/dataflow/ABS/QBIS?format=json-structure-2.0.0` | ✅ Ver 1.0.0 |
| `GET /rest/dataflow/ABS/CAPEX?format=json-structure-2.0.0` | ✅ Ver 1.0.0 |
| `GET /rest/dataflow/ABS/LABOUR_ACCT_Q?format=json-structure-2.0.0` | ✅ Ver 1.1 |
| `GET /rest/dataflow/ABS/BOP_H?format=json-structure-2.0.0` | ❌ 404 |
| `GET /rest/dataflow/ABS/BUSINESS_INDICATORS?format=json-structure-2.0.0` | ❌ 404 |
| `GET /rest/dataflow/ABS/CAPEX_H?format=json-structure-2.0.0` | ❌ 404 |
| `GET /rest/dataflow/ABS/CPI_MONTHLY?format=json-structure-2.0.0` | ❌ 404 |
| `GET /rest/dataflow/ABS/MBTI_H?format=json-structure-2.0.0` | ❌ 404 |

#### CPI key-validation addendum (reported 2026-12-04 UTC)

These six probes were reported by Coding Bot, not rerun by Research Bot. The date in the parent heading applies to the original table above. The requests below are relative to `https://data.api.abs.gov.au/rest/`.

Source records: Coding Bot's committed `config/dataflows.yaml` at `46865345c24f0cec86f06f23281d55805811237b`, lines 88-115 (`dataflows[0].key_validation` and `pinned_structure`), and Chief Bot's relay of Coding Bot's report in Orca message `msg_ea04c6fcbafe` (task ABS-P1-1). The config supplies the exact query formats and five second-resolution timestamps. Its versions-query record supplies only minute precision. The relay supplies the `OBS_STATUS=IN` observations and absence of `CEASED` markers. All HTTP statuses and outputs in this addendum are attributed reports, not independent verification. Raw response files, hashes and request headers were not supplied with these records.

| Reported UTC time | GET request | Reported HTTP status | Reported key output |
| :--- | :--- | :--- | :--- |
| `2026-12-04T05:38:05Z` | `dataflow/ABS/CPI/2.0.0?references=all&detail=referencepartial&format=json-structure-2.0.0` | 200 | DSD `ABS:CPI(2.0.0)` has 5 dimensions in order: `MEASURE.INDEX.TSEST.REGION.FREQ`. |
| `2026-12-04T05:38Z` (minute precision; seconds not recorded) | `dataflow/ABS/CPI/all?detail=allcompletestubs` | 200 | Versions `1.1.0` and `2.0.0` served; neither description marked `CEASED`. The report does not supply a response-format parameter for this request. |
| `2026-12-04T05:38:24Z` | `data/ABS,CPI,2.0.0/1.10001.10.50.M?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-10`, `OBS_VALUE=104.91`, `OBS_STATUS=IN`; config also records `BASE_PERIOD=25`. |
| `2026-12-04T05:38:45Z` | `availableconstraint/ABS,CPI,2.0.0/1.10001.10.50.M/all/TIME_PERIOD` | 200 | `obs_count=31`, `TIME_PERIOD=2024-04-01..2026-10-31`, covering monthly periods `2024-04..2026-10`. |
| `2026-12-04T05:38:26Z` | `data/ABS,CPI,2.0.0/1.999902.20.50.M?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-10`, `OBS_VALUE=108.917`, `OBS_STATUS=IN`; config also records `BASE_PERIOD=25`. |
| `2026-12-04T05:38:28Z` | `availableconstraint/ABS,CPI,2.0.0/1.999902.20.50.M/all/TIME_PERIOD` | 200 | `obs_count=31`, `TIME_PERIOD=2024-04-01..2026-10-31`, covering monthly periods `2024-04..2026-10`. |

`obs_count` is the reported constraint response field, not a Research Bot count of retained observation rows. A successful metadata or latest-observation probe does not independently establish completeness, current release vintage or the truth of a delivered base-period label. These records describe only the reported keys, structure and availability at the stated times. No dataflow pin, version or architecture recommendation is changed by this addendum.

**Reported revision observation, separate from the six probes:** [Published-table reconciliation §4, Discrepancy 5](published-table-reconciliation.md#followed-discrepancy-5-base_period25-metadata-bug-in-cpi200) recorded monthly SA Trimmed Mean (`ABS,CPI,2.0.0`, key `1.999902.20.50.M`) at `2025-09` as `104.6361` in the 2026-11-23 probes. Coding Bot's observation relayed in `msg_ea04c6fcbafe` reports the same identity and period at `104.639`, with `OBS_STATUS=r`, on 2026-12-04 UTC. The relay does not supply that observation's exact request, time of day or HTTP status. Research Bot did not rerun it.

Record this as a reported observation-value revision across retrieval dates, not a contradiction of the historical note. It is consistent with a revision around the late-November release; attributing the change to that release remains an inference, not an independently established cause. Retain both reported values with their dates. This observation does not resolve the separate SA base-period metadata issue.

#### CPI structure hash-stability addendum (reported 2026-12-04 UTC)

All three probes below were reported by Coding Bot. Research Bot did not rerun the requests or independently diff or hash their raw responses. Source: `config/dataflows.yaml:106-128` at commit `1d8b8be529cc55041896693a5525f5efced1b249` (`dataflows[0].pinned_structure.content_hashes`), corroborated by Chief Bot's relay in Orca message `msg_d2222b648fbb` (task ABS-P1-1).

The identical request for each row was `GET https://data.api.abs.gov.au/rest/dataflow/ABS/CPI/2.0.0?references=all&detail=referencepartial&format=json-structure-2.0.0`.

| Reported UTC request time | Reported HTTP status | Reported raw-body sha256 | Reported response metadata |
| :--- | :--- | :--- | :--- |
| `2026-12-04T06:03:19Z` | 200 | `9c35c29dbf708b0304175ef52ac9c67140ec09b63e6cd6dbdefb48e4686fc71a` | `meta.id=IREF642072`; `meta.prepared=2026-12-04T06:03:20Z` |
| `2026-12-04T06:03:27Z` | 200 | `8641841aa61473261307a6132a29c7bf389a09236ea19144266a2f2cb49f5184` | `meta.id=IREF626857`; `meta.prepared=2026-12-04T05:38:07Z` |
| `2026-12-04T06:04:47Z` | 200 | `9c35c29dbf708b0304175ef52ac9c67140ec09b63e6cd6dbdefb48e4686fc71a` | `meta.id=IREF642072`; `meta.prepared=2026-12-04T06:03:20Z` |

**Reported observation:** Coding Bot's JSON diff of the two distinct bodies found differences only at `/meta/id` and `/meta/prepared`. Its report describes the middle response as a gateway-served copy prepared earlier. The request times and prepared times are reproduced as reported; they are different fields, not interchangeable timestamps. This demonstrates reported variation in the message envelope at an unchanged requested structure version. It does not establish the gateway's general cache policy or guarantee that future same-version structure content stays unchanged.

**Our design choice, not an ABS guarantee:** The pipeline parses JSON, deletes the configured root paths `meta.id` and `meta.prepared`, then hashes selected objects separately. It selects the `data.dataStructures[]` object matching the pinned `(agencyID, id, version)` and each `data.codelists[]` object whose `(id, version)` a pinned dimension or attribute references. For each object it computes sha256 over UTF-8 bytes of `json.dumps(object, sort_keys=True, separators=(',', ':'), ensure_ascii=False)`. Nothing inside a hashed object is excluded. Object keys are sorted; array order is retained. This is the pipeline's serialization rule, not a claim of an ABS-defined canonical JSON standard. [checked: `src/absdataapi/structure.py:153-189,201-230` and `config/dataflows.yaml:115-128` at `1d8b8be529cc55041896693a5525f5efced1b249`, read in this task]

**Reported stability:** Coding Bot recorded equal DSD and referenced-codelist object hashes across all three bodies and the structure bodies retained for earlier live runs `20261204t055114z-642631`, `20261204t055321z-9e7114` and `20261204t055925z-43e491`. The recorded DSD digest is `53145f075d2ef10a410becaea3bc2c79ca667643cfe57c611abd1c3670330bb1`; the nine codelist digests are in the cited config snapshot. Research Bot has not independently checked those raw bodies or run artefacts. This entry records their reported equality, not an acceptance of the pipeline or a guarantee of future hash stability.

Raw-body hashes remain useful for retained-response integrity. They are unsuitable as the sole pin for structural equality in these reported probes because envelope changes produce different hashes. Our per-object comparison avoids that envelope sensitivity while preserving content changes inside the selected objects. It does not prove economic-series equivalence, data completeness or currentness, and the selected-object scope is not a hash of every field in the response.

#### Phase 1 four-dataflow probe addendum (executed live 2026-12-04 UTC)

All probes below were executed live on 2026-12-04 UTC (not reported-only) for task ABS-P1-4 (takeover of Research Bot's research brief `msg_e4ded3b5d23b`) against `https://data.api.abs.gov.au/rest/` using `User-Agent: absdataapi-research-probe`. No existing pin, version or §9 recommendation is altered; this addendum supplies the live evidence required before `config/dataflows.yaml` pins `CPI_Q(1.0.0)`, `LF(1.0.0)`, `ANA_AGG(1.0.0)` and `WPI(1.2.0)`.

##### 1. Dataflow version and `CEASED` status probes

| UTC time | GET request (relative to `/rest/`) | HTTP | Key output |
| :--- | :--- | :--- | :--- |
| `2026-12-04T07:08:04Z` | `dataflow/ABS/CPI_Q/all?detail=allcompletestubs&format=json-structure-2.0.0` | 200 | 1 version served: `1.0.0` (`Consumer Price Index (CPI) Quarterly`). No `CEASED` marker in name, description or annotations; `NonProductionDataflow=true` annotation present. |
| `2026-12-04T07:08:10Z` | `dataflow/ABS/LF/all?detail=allcompletestubs&format=json-structure-2.0.0` | 200 | 1 version served: `1.0.0` (`Labour Force`). No `CEASED` marker; `NonProductionDataflow=true` present. |
| `2026-12-04T07:08:16Z` | `dataflow/ABS/ANA_AGG/all?detail=allcompletestubs&format=json-structure-2.0.0` | 200 | 1 version served: `1.0.0` (`Australian National Accounts Key Aggregates`). No `CEASED` marker; `NonProductionDataflow=true` present. |
| `2026-12-04T07:08:22Z` | `dataflow/ABS/WPI/all?detail=allcompletestubs&format=json-structure-2.0.0` | 200 | 1 version served: `1.2.0` (`Wage Price Index`). No `CEASED` marker; `NonProductionDataflow=true` present. |

##### 2. DSD structure, dimension order, attributes and canonical per-object hashes

Each pinned structure endpoint was fetched twice (`dataflow/ABS/{ID}/{VER}?references=all&detail=referencepartial&format=json-structure-2.0.0`). Canonical per-object hashes follow the pipeline's serialization rule recorded in the CPI structure hash-stability addendum above: parse JSON, remove root `meta.id` and `meta.prepared`, and compute UTF-8 sha256 over `json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False)` for the pinned DSD object and each referenced codelist object.

| Dataflow | Probe 1 UTC / raw sha256 / `meta` | Probe 2 UTC / raw sha256 / `meta` | Equality after stripping `meta.id`, `meta.prepared` |
| :--- | :--- | :--- | :--- |
| `CPI_Q(1.0.0)` | `2026-12-04T07:08:05Z` (HTTP 200), `67fead304483421ab52974bedf11484040c88970a4ad5f95532d7780bef9f124`, `IREF680882`, `prepared=07:08:06Z` | `2026-12-04T07:08:08Z` (HTTP 200), `8416e23593f2236cbd506918c2723e774d3fad373b838851fdd31b41e5f4e952`, `IREF680983`, `prepared=07:08:10Z` | Full JSON equal; DSD and all 8 codelist hashes equal |
| `LF(1.0.0)` | `2026-12-04T07:08:10Z` (HTTP 200), `7706c749afdcc4ee04ff5c5e678b1b2b8c016b95fb93d2448489fafe05d52573`, `IREF680984`, `prepared=07:08:12Z` | `2026-12-04T07:08:14Z` (HTTP 200), `38a522de6f284a3c854ce94aa2aff18f6aca52f398abc750dbdd8c68a5cd81fa`, `IREF680910`, `prepared=07:08:16Z` | Full JSON equal; DSD and all 10 codelist hashes equal |
| `ANA_AGG(1.0.0)` | `2026-12-04T07:08:16Z` (HTTP 200), `e49b827599401c4726c576cb1f475d58c0b79f7ba9aee719b00c81b6b71b6200`, `IREF680967`, `prepared=07:08:17Z` | `2026-12-04T07:08:19Z` (HTTP 200), `bea7704ae0275cc3cd14231ef3870f2a3e069ae409cb065ed575270d14eb6eaf`, `IREF681047`, `prepared=07:08:21Z` | Full JSON equal; DSD and all 8 codelist hashes equal |
| `WPI(1.2.0)` | `2026-12-04T07:08:22Z` (HTTP 200), `58a95acc2214b8c3b9662309765e44ea6fa68b2c3861548cc31d7000f55a30d4`, `IREF681068`, `prepared=07:08:23Z` | `2026-12-04T07:08:26Z` (HTTP 200), `58a95acc2214b8c3b9662309765e44ea6fa68b2c3861548cc31d7000f55a30d4`, `IREF681068`, `prepared=07:08:23Z` | Identical raw body; DSD and all 10 codelist hashes equal |

- **`CPI_Q(1.0.0)`** — DSD `ABS:CPI_Q(1.0.0)`, canonical sha256 `5697c445b3f37ea4cbe9637e9a5d255e20a9686007e6d893e7f571843047d159`.
  - Dimensions (5, in order): `[1] MEASURE` (`CL_CPI_MEASURES` `1.0.0`), `[2] INDEX` (`CL_CPI_INDEX_17` `1.1.0`), `[3] TSEST` (`CL_TSEST` `1.0.0`), `[4] REGION` (`CL_CPI_REGION` `1.0.0`), `[5] FREQ` (`CL_FREQ` `1.0.0`).
  - Attributes (4): `UNIT_MEASURE` (`CL_UNIT_MEASURE` `1.0.0`), `OBS_STATUS` (`CL_OBS_STATUS` `1.0.0`), `DECIMALS` (`CL_DECIMALS` `1.0.0`), `OBS_COMMENT` (unenumerated). `BASE_PERIOD` is absent.
  - Referenced codelists (8):
    - `CL_CPI_MEASURES` (`1.0.0`): `a7ecf258df2d222baef67b9373f33384c343777e87135ec11da8cf50f91389ed`
    - `CL_CPI_INDEX_17` (`1.1.0`): `0a21dbe588e8e9a9ab849b318485b68304e0c1b26702566e923162a960f42205`
    - `CL_TSEST` (`1.0.0`): `047b0d53bd6dc1581764ca51cca30b890a94985fdb458b06aa5bd840a61a37b2`
    - `CL_CPI_REGION` (`1.0.0`): `56332306b1ca9e436e8dc29d1a280d6adb949fc0efae409eb6e6ae39819c3c2a`
    - `CL_FREQ` (`1.0.0`): `c7575625bc6133f1fa1fc293779594e07b12750fcfc518081a74dc42a1441f3a`
    - `CL_UNIT_MEASURE` (`1.0.0`): `56826841e8182acacd58df561eb251e1b67b5c1d94b71c12812ad5ea139c5958`
    - `CL_OBS_STATUS` (`1.0.0`): `d26fcb20f02aba33ce50e6aec5950c3c3f1a73338e347e6eac83e81c5edab5b7`
    - `CL_DECIMALS` (`1.0.0`): `055936a5bded99f08f548f40cbccaa3ca67d6fb94dd0b4dafcb5c5472167b3e9`

- **`LF(1.0.0)`** — DSD `ABS:LF(1.0.0)`, canonical sha256 `7e0e93554aa444dfcdda6fee2ba2f7d107969218e3ad8308e4bb7b3c83cc0049`.
  - Dimensions (6, in order): `[1] MEASURE` (`CL_LF_MEASURE` `1.0.0`), `[2] SEX` (`CL_SEX` `1.0.0`), `[3] AGE` (`CL_LF_AGE` `1.0.0`), `[4] TSEST` (`CL_TSEST` `1.0.0`), `[5] REGION` (`CL_STATE` `1.0.0`), `[6] FREQ` (`CL_FREQ` `1.0.0`).
  - Attributes (5): `UNIT_MEASURE` (`CL_UNIT_MEASURE` `1.0.0`), `UNIT_MULT` (`CL_UNIT_MULT` `1.0.0`), `OBS_STATUS` (`CL_OBS_STATUS` `1.0.0`), `OBS_COMMENT` (unenumerated), `DECIMALS` (`CL_DECIMALS` `1.0.0`). `BASE_PERIOD` is absent.
  - Referenced codelists (10):
    - `CL_LF_MEASURE` (`1.0.0`): `791211d273a6a1dd21ac34a82d2a80fa74d74d70be79f3be101c69d4db19e539`
    - `CL_SEX` (`1.0.0`): `79876516eaa15a785663ba434ff293305467ecf7bfd1517bd3bb5cbdeb518b9d`
    - `CL_LF_AGE` (`1.0.0`): `9c55320f9d4e5440ef67dc766d4966397d3dbb271891fab7372984bf04389b8c`
    - `CL_TSEST` (`1.0.0`): `047b0d53bd6dc1581764ca51cca30b890a94985fdb458b06aa5bd840a61a37b2`
    - `CL_STATE` (`1.0.0`): `2853df93267d21d7665e5243a0611d307adb88c139a7abdd088cf562ff331978`
    - `CL_FREQ` (`1.0.0`): `c7575625bc6133f1fa1fc293779594e07b12750fcfc518081a74dc42a1441f3a`
    - `CL_UNIT_MEASURE` (`1.0.0`): `56826841e8182acacd58df561eb251e1b67b5c1d94b71c12812ad5ea139c5958`
    - `CL_UNIT_MULT` (`1.0.0`): `afdf13e0801b712a92264e1d3b86168cb631c391e61cb42b4a66f9cc864962e9`
    - `CL_OBS_STATUS` (`1.0.0`): `d26fcb20f02aba33ce50e6aec5950c3c3f1a73338e347e6eac83e81c5edab5b7`
    - `CL_DECIMALS` (`1.0.0`): `055936a5bded99f08f548f40cbccaa3ca67d6fb94dd0b4dafcb5c5472167b3e9`

- **`ANA_AGG(1.0.0)`** — DSD `ABS:ANA_AGG(1.0.0)`, canonical sha256 `322a248f20f9ffdd88ade3d67c95b2fbd8c0eb4211c649742cd35e02bd663f5a`.
  - Dimensions (5, in order): `[1] MEASURE` (`CL_ANA_AGG_MEASURE` `1.0.0`), `[2] DATA_ITEM` (`CL_ANA_AGG_ITEM` `1.0.0`), `[3] TSEST` (`CL_TSEST` `1.0.0`), `[4] REGION` (`CL_STATE` `1.0.0`), `[5] FREQ` (`CL_FREQ` `1.0.0`).
  - Attributes (4): `UNIT_MEASURE` (`CL_UNIT_MEASURE` `1.0.0`), `UNIT_MULT` (`CL_UNIT_MULT` `1.0.0`), `OBS_STATUS` (`CL_OBS_STATUS` `1.0.0`), `OBS_COMMENT` (unenumerated). `DECIMALS` and `BASE_PERIOD` are both absent.
  - Referenced codelists (8):
    - `CL_ANA_AGG_MEASURE` (`1.0.0`): `12464f822cb00e9f7801d104ac1269c8d6504c5fa5d85b9323bcc2a98fac3d3e`
    - `CL_ANA_AGG_ITEM` (`1.0.0`): `aa58f73395763d559493ddb95cc8d9191bb736cb74b7a8ce6ba753ebd734af98`
    - `CL_TSEST` (`1.0.0`): `047b0d53bd6dc1581764ca51cca30b890a94985fdb458b06aa5bd840a61a37b2`
    - `CL_STATE` (`1.0.0`): `2853df93267d21d7665e5243a0611d307adb88c139a7abdd088cf562ff331978`
    - `CL_FREQ` (`1.0.0`): `c7575625bc6133f1fa1fc293779594e07b12750fcfc518081a74dc42a1441f3a`
    - `CL_UNIT_MEASURE` (`1.0.0`): `56826841e8182acacd58df561eb251e1b67b5c1d94b71c12812ad5ea139c5958`
    - `CL_UNIT_MULT` (`1.0.0`): `afdf13e0801b712a92264e1d3b86168cb631c391e61cb42b4a66f9cc864962e9`
    - `CL_OBS_STATUS` (`1.0.0`): `d26fcb20f02aba33ce50e6aec5950c3c3f1a73338e347e6eac83e81c5edab5b7`

- **`WPI(1.2.0)`** — DSD `ABS:WPI(1.2.0)`, canonical sha256 `84af25c5af3ee1f4a1c1a71e5c41227fc5653436d673918b452ada242e462428`.
  - Dimensions (7, in order): `[1] MEASURE` (`CL_WPI_MEASURES` `1.1.0`), `[2] INDEX` (`CL_WPI_PCI` `1.0.0`), `[3] SECTOR` (`CL_SECTOR` `1.0.0`), `[4] INDUSTRY` (`CL_ANZSIC_2006` `1.0.0`), `[5] TSEST` (`CL_TSEST` `1.0.0`), `[6] REGION` (`CL_STATE` `1.0.0`), `[7] FREQ` (`CL_FREQ` `1.0.0`).
  - Attributes (4): `UNIT_MEASURE` (`CL_UNIT_MEASURE` `1.0.0`), `BASE_PERIOD` (`CL_BASE_PERIOD` `1.0.0`), `OBS_STATUS` (`CL_OBS_STATUS` `1.0.0`), `OBS_COMMENT` (unenumerated). `DECIMALS` is absent.
  - Referenced codelists (10):
    - `CL_WPI_MEASURES` (`1.1.0`): `5fc01a9826e34a5a4abe95f8a110e4d5a1ce2aff688bda03a4bafbe5de2b9850`
    - `CL_WPI_PCI` (`1.0.0`): `39ce17e0d469ac0be492a49a2abbff36ebe5f24f610b4afa62352c783e4fa897`
    - `CL_SECTOR` (`1.0.0`): `18108fb7fab0a052775b368867e6d9adf2ec7cde714e0a0b7d1e3f3109454f66`
    - `CL_ANZSIC_2006` (`1.0.0`): `3c11eaed2228eaee6676984f75242235c476e806ddc5a69b30492170a5c66f10`
    - `CL_TSEST` (`1.0.0`): `047b0d53bd6dc1581764ca51cca30b890a94985fdb458b06aa5bd840a61a37b2`
    - `CL_STATE` (`1.0.0`): `2853df93267d21d7665e5243a0611d307adb88c139a7abdd088cf562ff331978`
    - `CL_FREQ` (`1.0.0`): `c7575625bc6133f1fa1fc293779594e07b12750fcfc518081a74dc42a1441f3a`
    - `CL_UNIT_MEASURE` (`1.0.0`): `56826841e8182acacd58df561eb251e1b67b5c1d94b71c12812ad5ea139c5958`
    - `CL_BASE_PERIOD` (`1.0.0`): `1e2192039071451f9ec84d5f4fd74f4da4f2e32de814c888623faa2ebaa85ffd`
    - `CL_OBS_STATUS` (`1.0.0`): `d26fcb20f02aba33ce50e6aec5950c3c3f1a73338e347e6eac83e81c5edab5b7`

##### 3. `TSEST` availability and core-key validation probes

All candidate keys passed arity and codelist-membership checks against their pinned DSDs on the first attempt (no failed candidate keys).

| UTC time | GET request (relative to `/rest/`) | HTTP | Key output |
| :--- | :--- | :--- | :--- |
| `2026-12-04T07:09:09Z` | `availableconstraint/ABS,CPI_Q,1.0.0/all/all/TSEST` | 200 | `TSEST=['20']` only (SA only; no Original `10` or Trend `30`); total `obs_count=16321`. |
| `2026-12-04T07:09:11Z` | `availableconstraint/ABS,LF,1.0.0/all/all/TSEST` | 200 | `TSEST=['10', '20', '30']` (Original, SA, Trend); total `obs_count=435240`. |
| `2026-12-04T07:09:11Z` | `availableconstraint/ABS,ANA_AGG,1.0.0/all/all/TSEST` | 200 | `TSEST=['10', '20', '30']` (Original, SA, Trend); total `obs_count=24084`. |
| `2026-12-04T07:09:12Z` | `availableconstraint/ABS,WPI,1.2.0/all/all/TSEST` | 200 | `TSEST=['10', '20', '30']` (Original, SA, Trend); total `obs_count=46332`. |
| `2026-12-04T07:09:35Z` | `availableconstraint/ABS,CPI_Q,1.0.0/1.999902.20.50.Q/all/TIME_PERIOD` | 200 | `obs_count=179`, `1982-01-01..2026-09-30` (`1982-Q1..2026-Q3`). |
| `2026-12-04T07:09:35Z` | `data/ABS,CPI_Q,1.0.0/1.999902.20.50.Q?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-Q3`, `OBS_VALUE=147.5875`, `UNIT_MEASURE=IN`, `OBS_STATUS=""`, `DECIMALS=""`. |
| `2026-12-04T07:09:36Z` | `availableconstraint/ABS,CPI_Q,1.0.0/1.999901.20.50.Q/all/TIME_PERIOD` | 200 | `obs_count=160`, `1986-10-01..2026-09-30` (`1986-Q4..2026-Q3`). |
| `2026-12-04T07:09:37Z` | `data/ABS,CPI_Q,1.0.0/1.999901.20.50.Q?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-Q3`, `OBS_VALUE=149.2`, `UNIT_MEASURE=IN`, `OBS_STATUS=""`, `DECIMALS=""`. |
| `2026-12-04T07:09:38Z` | `availableconstraint/ABS,LF,1.0.0/M13.3.1599.20.AUS.M/all/TIME_PERIOD` | 200 | `obs_count=585`, `1978-02-01..2026-10-31` (`1978-02..2026-10`). |
| `2026-12-04T07:09:39Z` | `data/ABS,LF,1.0.0/M13.3.1599.20.AUS.M?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-10`, `OBS_VALUE=4.86483265`, `UNIT_MEASURE=PCT`, `UNIT_MULT=0`, `DECIMALS=1`, `OBS_STATUS=""`. |
| `2026-12-04T07:09:40Z` | `availableconstraint/ABS,LF,1.0.0/M13.3.1599.10.AUS.M/all/TIME_PERIOD` | 200 | `obs_count=585`, `1978-02-01..2026-10-31` (`1978-02..2026-10`). |
| `2026-12-04T07:09:41Z` | `data/ABS,LF,1.0.0/M13.3.1599.10.AUS.M?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-10`, `OBS_VALUE=4.71100257`, `UNIT_MEASURE=PCT`, `UNIT_MULT=0`, `DECIMALS=1`, `OBS_STATUS=""`. |
| `2026-12-04T07:09:42Z` | `availableconstraint/ABS,LF,1.0.0/M3.3.1599.20.AUS.M/all/TIME_PERIOD` | 200 | `obs_count=585`, `1978-02-01..2026-10-31` (`1978-02..2026-10`). |
| `2026-12-04T07:09:42Z` | `data/ABS,LF,1.0.0/M3.3.1599.20.AUS.M?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-10`, `OBS_VALUE=14738.6373622`, `UNIT_MEASURE=NUM`, `UNIT_MULT=3` (thousands), `DECIMALS=1`, `OBS_STATUS=""`. |
| `2026-12-04T07:09:44Z` | `availableconstraint/ABS,ANA_AGG,1.0.0/M1.GPM.20.AUS.Q/all/TIME_PERIOD` | 200 | `obs_count=269`, `1959-07-01..2026-09-30` (`1959-Q3..2026-Q3`). |
| `2026-12-04T07:09:44Z` | `data/ABS,ANA_AGG,1.0.0/M1.GPM.20.AUS.Q?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-Q3`, `OBS_VALUE=720867`, `UNIT_MEASURE=AUD`, `UNIT_MULT=6` (millions), `OBS_STATUS=""`. |
| `2026-12-04T07:09:45Z` | `availableconstraint/ABS,ANA_AGG,1.0.0/M1.GPM.10.AUS.Q/all/TIME_PERIOD` | 200 | `obs_count=269`, `1959-07-01..2026-09-30` (`1959-Q3..2026-Q3`). |
| `2026-12-04T07:09:46Z` | `data/ABS,ANA_AGG,1.0.0/M1.GPM.10.AUS.Q?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-Q3`, `OBS_VALUE=719612`, `UNIT_MEASURE=AUD`, `UNIT_MULT=6`, `OBS_STATUS=""`. |
| `2026-12-04T07:09:47Z` | `availableconstraint/ABS,ANA_AGG,1.0.0/M3.GPM.10.AUS.Q/all/TIME_PERIOD` | 200 | `obs_count=269`, `1959-07-01..2026-09-30` (`1959-Q3..2026-Q3`). |
| `2026-12-04T07:09:48Z` | `data/ABS,ANA_AGG,1.0.0/M3.GPM.10.AUS.Q?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-Q3`, `OBS_VALUE=757689`, `UNIT_MEASURE=AUD`, `UNIT_MULT=6`, `OBS_STATUS=""`. |
| `2026-12-04T07:09:49Z` | `availableconstraint/ABS,WPI,1.2.0/1.THRPEB.7.TOT.20.AUS.Q/all/TIME_PERIOD` | 200 | `obs_count=117`, `1997-07-01..2026-09-30` (`1997-Q3..2026-Q3`). |
| `2026-12-04T07:09:49Z` | `data/ABS,WPI,1.2.0/1.THRPEB.7.TOT.20.AUS.Q?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-Q3`, `OBS_VALUE=163.4`, `UNIT_MEASURE=IN`, `BASE_PERIOD=""`, `OBS_STATUS=""`. |
| `2026-12-04T07:09:51Z` | `availableconstraint/ABS,WPI,1.2.0/1.THRPEB.7.TOT.10.AUS.Q/all/TIME_PERIOD` | 200 | `obs_count=117`, `1997-07-01..2026-09-30` (`1997-Q3..2026-Q3`). |
| `2026-12-04T07:09:51Z` | `data/ABS,WPI,1.2.0/1.THRPEB.7.TOT.10.AUS.Q?format=csv&lastNObservations=1` | 200 | `TIME_PERIOD=2026-Q3`, `OBS_VALUE=163.9`, `UNIT_MEASURE=IN`, `BASE_PERIOD=""`, `OBS_STATUS=""`. |

##### 4. Base-period verification probes and per-flow semantics

| UTC time | GET request (relative to `/rest/`) | HTTP | Key output |
| :--- | :--- | :--- | :--- |
| `2026-12-04T07:10:10Z` | `data/ABS,CPI_Q,1.0.0/1.999902.20.50.Q?format=csv&startPeriod=2011-Q3&endPeriod=2012-Q2` | 200 | `[99.1982, 99.8224, 100.2256, 100.7538]`; 4-quarter FY `2011-12` mean = `100.0000`; `DECIMALS=""` on all 4 rows. |
| `2026-12-04T07:10:12Z` | `data/ABS,CPI_Q,1.0.0/1.999901.20.50.Q?format=csv&startPeriod=2011-Q3&endPeriod=2012-Q2` | 200 | `[99.7, 99.9, 99.9, 100.5]`; 4-quarter FY `2011-12` mean = `100.0`; `DECIMALS=""` on all 4 rows. |
| `2026-12-04T07:10:13Z` | `data/ABS,ANA_AGG,1.0.0/M1.GPM.10.AUS.Q?format=csv&startPeriod=2022-Q3&endPeriod=2026-Q2` and `M3.GPM.10.AUS.Q` (same window) | 200 / 200 | Original `sum(M1.GPM) - sum(M3.GPM)` by FY: `2022-23`: `2,711,208 - 2,583,282 = +127,926`; `2023-24`: `2,745,387 - 2,683,267 = +62,120`; **`2024-25`: `2,788,754 - 2,788,754 = 0`**; `2025-26`: `2,853,111 - 2,938,663 = -85,552`. The active CVM reference year has rolled in place from `2023-24` (observed 2026-11-23) to **`2024-25`** under unchanged version `1.0.0`. |
| `2026-12-04T07:10:15Z` | `data/ABS,WPI,1.2.0/1.THRPEB.7.TOT.20.AUS.Q?format=csv&startPeriod=2008-Q3&endPeriod=2009-Q2` | 200 | SA `[98.8, 99.7, 100.6, 101.4]`; 4-quarter FY `2008-09` mean = `100.125` (not `100.0`); `BASE_PERIOD=""` on all 4 rows. |
| `2026-12-04T07:10:16Z` | `data/ABS,WPI,1.2.0/1.THRPEB.7.TOT.10.AUS.Q?format=csv&startPeriod=2008-Q3&endPeriod=2009-Q2` | 200 | Original `[98.6, 99.8, 100.5, 101.1]`; 4-quarter FY `2008-09` mean = `100.0`; `BASE_PERIOD=""` on all 4 rows. |

- **`CPI_Q(1.0.0)`:** `BASE_PERIOD` attribute absent in DSD and CSV. Verified FY `2011-12` 4-quarter average = `100.0` on both SA series (`1.999902.20.50.Q` and `1.999901.20.50.Q`). Only `TSEST=20` (SA) exists in the dataflow; there is no `TSEST=10` Original counterpart. `DECIMALS` is present in the DSD (`CL_DECIMALS 1.0.0`) and CSV header, but was empty (`""`) on all probed rows.
- **`LF(1.0.0)`:** `BASE_PERIOD` attribute absent (not an index flow; rates in `PCT` with `UNIT_MULT=0` and headcounts in `NUM` with `UNIT_MULT=3`). `TSEST` codes `10` (Original), `20` (SA) and `30` (Trend) are all present; SA and Original are distinct series (`M13.3.1599.20.AUS.M` vs `M13.3.1599.10.AUS.M`). `DECIMALS` is present (`CL_DECIMALS 1.0.0`) and populated (`1`) on all probed rows.
- **`ANA_AGG(1.0.0)`:** `BASE_PERIOD` and `DECIMALS` are both absent in DSD and CSV. For chain-volume dollar levels (`M1.GPM`), there is no point-in-time `=100` base; the active CVM reference year is inferred from Original (`TSEST=10`) `sum(M1.GPM) == sum(M3.GPM)` per Australian financial year, verified on 2026-12-04 as **`2024-25`** (rolled in place from `2023-24` since 2026-11-23 under unchanged version `1.0.0`). `TSEST` codes `10`, `20` and `30` are all present; `M1.GPM.20.AUS.Q` (SA) is the headline real-GDP series, while `M1.GPM.10.AUS.Q` and `M3.GPM.10.AUS.Q` (Original) are required to run the CVM reference-year check.
- **`WPI(1.2.0)`:** `DECIMALS` is absent. `BASE_PERIOD` is present in DSD (`CL_BASE_PERIOD 1.0.0` — note version `1.0.0`, distinct from `CPI 2.0.0`'s `1.1.0`) and CSV header, but was empty (`""`) on all probed rows. `TSEST` codes `10`, `20` and `30` are all present; the FY `2008-09` 4-quarter average equals `100.0` on Original (`TSEST=10`, `1.THRPEB.7.TOT.10.AUS.Q`) and does **not** equal `100.0` on SA (`TSEST=20`, `1.THRPEB.7.TOT.20.AUS.Q`, mean `100.125`), so the FY-mean invariant applies to `TSEST=10` only.

**Unresolved items (and the probe that would settle each):**
1. Whether any non-probed `CPI_Q(1.0.0)` series populates `DECIMALS`, or any non-probed `WPI(1.2.0)` series populates `BASE_PERIOD`: settle with a single-period full-flow scan (`GET data/ABS,CPI_Q,1.0.0/all?format=csv&lastNObservations=1` and `GET data/ABS,WPI,1.2.0/all?format=csv&lastNObservations=1`, checking non-empty distinct values in those columns).
2. Whether `ANA_AGG(1.0.0)` Terms of Trade (`M5.TTR.20.AUS.Q` / `M5.TTR.10.AUS.Q`) also rolled its FY-average reference year to `2024-25` in the same release: settle by fetching `M5.TTR.10.AUS.Q` for `2023-Q3..2025-Q2` and checking which 4-quarter FY mean equals `100.0`.

##### 5. Summary table

See the single reconciled summary table at the end of §11 ("Reconciled summary for config authoring") below, which consolidates this takeover log (`f21241b`) and Research Bot's independent probe log (`18585f3`) into one set of config instructions.

#### Four Phase 1 dataflows: independent probes (2026-12-04 UTC)

Task ABS-P1-4. Research Bot executed these requests directly; they are not relayed Coding Bot results. UTC times below are request-start times. The transport used system `curl` with TLS verification, no credentials, User-Agent `ABSdataAPI-Research/1.0`, a 30-second client timeout and complete body capture. Initial Python HTTPS attempts at 07:07:14Z failed local certificate-chain validation before any HTTP response; those are transport failures, not ABS failures. No TLS check was disabled. The successful requests below used system curl. All raw bodies, headers, request manifests, analysis scripts and a machine-readable handoff are retained in the evidence archive attached to the Orca research item "Probe four Phase 1 ABS dataflows". Archive: `abs-p1-four-dataflows-evidence.zip`, sha256 `1a4f43ccb92df1938b2f98cbe9c64b9ad17a8c5f6de103380d949034532f2fb7`. The attachment locator is in the delivery record. Raw responses are not committed.

All request paths below are relative to `https://data.api.abs.gov.au/rest/`. Every listed response completed transport. HTTP success and latest-observation presence establish only the stated result, not full history, release timeliness, licence clearance or compatibility with an RBA table. Empty `OBS_STATUS` is preserved; `IN` below is an index unit code, not an observation status.

##### Metadata and selected series

| Probe and UTC time | GET path | HTTP and key output | Raw-body sha256 |
| :--- | :--- | :--- | :--- |
| `CPI_Q-versions`, `2026-12-04T07:07:35Z` | `dataflow/ABS/CPI_Q/all?detail=allcompletestubs&format=json-structure-2.0.0` | 200; Versions returned: 1.0.0; none has CEASED text in returned metadata. | `176304ca4580ddcc0c39cc5dceb22a484846a0dab5e1845ce1e5b393d28198ac` |
| `CPI_Q-structure`, `2026-12-04T07:07:33Z` | `dataflow/ABS/CPI_Q/1.0.0?references=all&detail=referencepartial&format=json-structure-2.0.0` | 200; DSD ABS:CPI_Q(1.0.0); 5 dimensions: MEASURE.INDEX.TSEST.REGION.FREQ. | `579a0f61ede4a3ef120704f323159f6cb0066ec8874e74ad3ebbb95abe8d67fd` |
| `CPI_Q-key1`, `2026-12-04T07:08:19Z` | `data/ABS,CPI_Q,1.0.0/1.999902.20.50.Q?format=csv&lastNObservations=1` | 200; arity 5/5, codes resolve, 1 matching row: 2026-Q3=147.5875; UNIT_MEASURE=IN; OBS_STATUS blank; DECIMALS=''; BASE_PERIOD column absent. | `900cc2e114a9962e9d05a4a0c5f2dfb794cc0dad0bf5f2d4b1673050f9ed39b4` |
| `CPI_Q-key2`, `2026-12-04T07:08:19Z` | `data/ABS,CPI_Q,1.0.0/3.999902.20.50.Q?format=csv&lastNObservations=1` | 200; arity 5/5, codes resolve, 1 matching row: 2026-Q3=3.7; UNIT_MEASURE=PCT; OBS_STATUS blank; DECIMALS=''; BASE_PERIOD column absent. | `5508860bca430f3a1f09550de4c26486705a881539b306919a1b240d47ef4267` |
| `LF-versions`, `2026-12-04T07:07:35Z` | `dataflow/ABS/LF/all?detail=allcompletestubs&format=json-structure-2.0.0` | 200; Versions returned: 1.0.0; none has CEASED text in returned metadata. | `1933147370158676b507f6a2a6755d83723d79a4382f7f0b73fae3d1d446bb52` |
| `LF-structure`, `2026-12-04T07:07:33Z` | `dataflow/ABS/LF/1.0.0?references=all&detail=referencepartial&format=json-structure-2.0.0` | 200; DSD ABS:LF(1.0.0); 6 dimensions: MEASURE.SEX.AGE.TSEST.REGION.FREQ. | `0f2a33a476e77383c8fb35e859077f19dc8ed13e5d04faa0f18baaf591eda824` |
| `LF-key1`, `2026-12-04T07:08:19Z` | `data/ABS,LF,1.0.0/M13.3.1599.20.AUS.M?format=csv&lastNObservations=1` | 200; arity 6/6, codes resolve, 1 matching row: 2026-10=4.86483265; UNIT_MEASURE=PCT; UNIT_MULT=0; OBS_STATUS blank; DECIMALS='1'; BASE_PERIOD column absent. | `61a72e55f4d2a1ca65afd09a73d754cbc65422e39b166a187b680b6e7d01170b` |
| `LF-key2`, `2026-12-04T07:08:19Z` | `data/ABS,LF,1.0.0/M3.3.1599.20.AUS.M?format=csv&lastNObservations=1` | 200; arity 6/6, codes resolve, 1 matching row: 2026-10=14738.6373622; UNIT_MEASURE=NUM; UNIT_MULT=3; OBS_STATUS blank; DECIMALS='1'; BASE_PERIOD column absent. | `770d6252ad32969a7291a0a9d37fdaa788b4cef67c470515c9a257fd89dc6aaf` |
| `ANA_AGG-versions`, `2026-12-04T07:07:35Z` | `dataflow/ABS/ANA_AGG/all?detail=allcompletestubs&format=json-structure-2.0.0` | 200; Versions returned: 1.0.0; none has CEASED text in returned metadata. | `7d66fa46026e9731320bea8fac2284ad5d426219e207752fb2cd48976bb5ea25` |
| `ANA_AGG-structure`, `2026-12-04T07:07:33Z` | `dataflow/ABS/ANA_AGG/1.0.0?references=all&detail=referencepartial&format=json-structure-2.0.0` | 200; DSD ABS:ANA_AGG(1.0.0); 5 dimensions: MEASURE.DATA_ITEM.TSEST.REGION.FREQ. | `128857fea47681a787bfd234440d9d534822af7b0901590b8eb8ffb25f48cb6c` |
| `ANA_AGG-key1`, `2026-12-04T07:08:20Z` | `data/ABS,ANA_AGG,1.0.0/M1.GPM.20.AUS.Q?format=csv&lastNObservations=1` | 200; arity 5/5, codes resolve, 1 matching row: 2026-Q3=720867; UNIT_MEASURE=AUD; UNIT_MULT=6; OBS_STATUS blank; DECIMALS column absent; BASE_PERIOD column absent. | `6eaedc2e5d42ebb4ebfd78239a42a2637ef39279cc659926f76efb9fc29c8b90` |
| `ANA_AGG-key2`, `2026-12-04T07:08:21Z` | `data/ABS,ANA_AGG,1.0.0/M1.GPM.10.AUS.Q?format=csv&lastNObservations=1` | 200; arity 5/5, codes resolve, 1 matching row: 2026-Q3=719612; UNIT_MEASURE=AUD; UNIT_MULT=6; OBS_STATUS blank; DECIMALS column absent; BASE_PERIOD column absent. | `5c1876e89579a289affadde80d1d4c980bc6e3f98e775df3b22cd59616bb8ca6` |
| `WPI-versions`, `2026-12-04T07:07:35Z` | `dataflow/ABS/WPI/all?detail=allcompletestubs&format=json-structure-2.0.0` | 200; Versions returned: 1.2.0; none has CEASED text in returned metadata. | `937facefc9687f14d34c37d7cf573c602357fa10fe2437f7ca72eeaa466fb6b1` |
| `WPI-structure`, `2026-12-04T07:07:33Z` | `dataflow/ABS/WPI/1.2.0?references=all&detail=referencepartial&format=json-structure-2.0.0` | 200; DSD ABS:WPI(1.2.0); 7 dimensions: MEASURE.INDEX.SECTOR.INDUSTRY.TSEST.REGION.FREQ. | `f8d13ca0bf073b89aaa037c323a2ec08b7108ee17f867feb15cf297918b679f4` |
| `WPI-key1`, `2026-12-04T07:08:21Z` | `data/ABS,WPI,1.2.0/1.THRPEB.7.TOT.10.AUS.Q?format=csv&lastNObservations=1` | 200; arity 7/7, codes resolve, 1 matching row: 2026-Q3=163.9; UNIT_MEASURE=IN; OBS_STATUS blank; DECIMALS column absent; BASE_PERIOD=''. | `d4504ffa1fd2a8b790c68ec3bb1180b6b6bb04b7e26266aac0782ba93ff6f3aa` |
| `WPI-key2`, `2026-12-04T07:08:21Z` | `data/ABS,WPI,1.2.0/3.THRPEB.7.TOT.20.AUS.Q?format=csv&lastNObservations=1` | 200; arity 7/7, codes resolve, 1 matching row: 2026-Q3=3.5; UNIT_MEASURE=PCT; OBS_STATUS blank; DECIMALS column absent; BASE_PERIOD=''. | `bf1c8fad8f2ca048b7d5611275c95a4b80ca62b625a213708362d06b89e46ee3` |

Every chosen key was checked against ordered DSD dimensions, referenced codelist membership and returned dimension values. Presence was independently checked by the one-row `lastNObservations=1` response; these exploratory probes use the explicitly requested latest-observation shortcut, not the production bounded-fetch contract. Descriptions resolved from those same pinned codelists:

- `CPI_Q 1.999902.20.50.Q`: MEASURE=1 (Index Numbers); INDEX=999902 (Trimmed Mean); TSEST=20 (Seasonally Adjusted); REGION=50 (Weighted average of eight capital cities); FREQ=Q (Quarterly).
- `CPI_Q 3.999902.20.50.Q`: MEASURE=3 (Percentage Change from Corresponding Quarter of the Previous Year); INDEX=999902 (Trimmed Mean); TSEST=20 (Seasonally Adjusted); REGION=50 (Weighted average of eight capital cities); FREQ=Q (Quarterly).
- `LF M13.3.1599.20.AUS.M`: MEASURE=M13 (Unemployment rate); SEX=3 (Persons); AGE=1599 (Total (age)); TSEST=20 (Seasonally Adjusted); REGION=AUS (Australia); FREQ=M (Monthly).
- `LF M3.3.1599.20.AUS.M`: MEASURE=M3 (Employed persons); SEX=3 (Persons); AGE=1599 (Total (age)); TSEST=20 (Seasonally Adjusted); REGION=AUS (Australia); FREQ=M (Monthly).
- `ANA_AGG M1.GPM.20.AUS.Q`: MEASURE=M1 (Chain volume measures); DATA_ITEM=GPM (Gross domestic product); TSEST=20 (Seasonally Adjusted); REGION=AUS (Australia); FREQ=Q (Quarterly).
- `ANA_AGG M1.GPM.10.AUS.Q`: MEASURE=M1 (Chain volume measures); DATA_ITEM=GPM (Gross domestic product); TSEST=10 (Original); REGION=AUS (Australia); FREQ=Q (Quarterly).
- `WPI 1.THRPEB.7.TOT.10.AUS.Q`: MEASURE=1 (Quarterly Index); INDEX=THRPEB (Total hourly rates of pay excluding bonuses); SECTOR=7 (Private and Public); INDUSTRY=TOT (All Industries); TSEST=10 (Original); REGION=AUS (Australia); FREQ=Q (Quarterly).
- `WPI 3.THRPEB.7.TOT.20.AUS.Q`: MEASURE=3 (Percentage change from corresponding quarter of previous year); INDEX=THRPEB (Total hourly rates of pay excluding bonuses); SECTOR=7 (Private and Public); INDUSTRY=TOT (All Industries); TSEST=20 (Seasonally Adjusted); REGION=AUS (Australia); FREQ=Q (Quarterly).

##### Rejected candidate and base-window probes

| Probe and UTC time | GET path | HTTP and key output | Raw-body sha256 |
| :--- | :--- | :--- | :--- |
| `CPI_Q-original-candidate`, `2026-12-04T07:08:21Z` | `data/ABS,CPI_Q,1.0.0/1.999902.10.50.Q?format=csv&lastNObservations=1` | 404; NoRecordsFound. The five-position key has valid arity and a catalogue TSEST=10 code, but no observations were returned. Choose populated TSEST=20 keys above; do not infer that every Original series in every flow is absent. | `561bbca5e9218b3118675bf69a7d4916bac5a1b54b1d0abd268a7adca13fc0dc` |
| `CPI_Q-base`, `2026-12-04T07:08:22Z` | `data/ABS,CPI_Q,1.0.0/1.999902.20.50.Q?format=csv&startPeriod=2011-Q4&endPeriod=2011-Q4` | 200; 1 rows: 2011-Q4=99.8224. | `c9a69d6c6517209bd3b9e55a276f96c2ca8b5bda7589e8c7858158b65b298418` |
| `CPI_Q-base-fy`, `2026-12-04T07:09:13Z` | `data/ABS,CPI_Q,1.0.0/1.999902.20.50.Q?format=csv&startPeriod=2011-Q3&endPeriod=2012-Q2` | 200; 4 rows: 2011-Q3=99.1982, 2011-Q4=99.8224, 2012-Q1=100.2256, 2012-Q2=100.7538. | `33d6e5804f9c23ccba58a97de629e5de115be0fd785d58406230afbd42ca9496` |
| `WPI-base`, `2026-12-04T07:08:22Z` | `data/ABS,WPI,1.2.0/1.THRPEB.7.TOT.10.AUS.Q?format=csv&startPeriod=2008-Q3&endPeriod=2009-Q2` | 200; 4 rows: 2008-Q3=98.6, 2008-Q4=99.8, 2009-Q1=100.5, 2009-Q2=101.1. | `2d9ab25c63978a4fa2a1524a33cb5d28450fcde481294699a3b8887f52632756` |
| `ANA_AGG-base`, `2026-12-04T07:08:22Z` | `data/ABS,ANA_AGG,1.0.0/M1+M3.GPM.10.AUS.Q?format=csv&startPeriod=2022-Q3&endPeriod=2026-Q2` | 200; 32 rows: 16 quarters for each of Original M1 (chain volume) and M3 (current prices), 2022-Q3..2026-Q2; no duplicate (measure, period). FY sums are below. | `bb31ff1857ff203f64dd02a1f9c0648e02072a10eac436c83f8f1d0a327d1fbf` |

##### Precision, adjustment and base semantics

- **TSEST:** all four pinned structures reference `ABS:CL_TSEST(1.0.0)`, whose labels include `10=Original`, `20=Seasonally Adjusted`, `30=Trend`, `40=Sensitivity Upper`, `50=Sensitivity Lower`. This is codelist membership, not proof that every combination is served. The chosen CPI_Q/LF keys use 20; GDP uses 20 and 10; WPI uses 10 for the index and 20 for annual growth. Original retains seasonal effects; SA removes estimated seasonal effects. Do not mix the two in comparisons. This entry validates selected keys only; it does not newly establish their entire seasonal-adjustment methodology.
- **CPI_Q:** the DSD and sampled CSV omit BASE_PERIOD entirely; DECIMALS is a DSD attribute and a CSV column but is blank in both latest rows. The sampled index is delivered at four decimal places and YoY at one; this does not establish a flow-wide precision rule. The old-basis Trimmed Mean has FY 2011-12 mean `(99.1982+99.8224+100.2256+100.7538)/4 = 100.000000`. The single 2011-Q4 value is 99.8224, so this is a financial-year-average reference, not a point-in-time December-quarter=100 test. ABS explicitly says quarterly SA/Trimmed Mean series retain the 2011-12 reference period; their pre-October-2025 compilation basis differs from monthly CPI. Preserve the missing API base field and attach the external/source-derived reference separately, rather than inventing BASE_PERIOD.
- **LF:** the DSD declares DECIMALS and both sampled CSV rows contain 1, while raw values have more fractional digits. Keep raw values; use documented display precision only for a comparison transform. BASE_PERIOD is absent in the DSD and rows. These selected measures are an unemployment percentage and an employment level (`NUM`, UNIT_MULT=3), not price indexes: no equals-100 base test applies.
- **ANA_AGG:** neither DECIMALS nor BASE_PERIOD is declared by the DSD or present in sampled CSV. GDP M1 is chain volume, unit AUD with multiplier 6; M3 is current prices in the same units. On Original GDP, financial-year sums M1/M3 are 2,711,208/2,583,282 for FY2022-23; 2,745,387/2,683,267 for FY2023-24; 2,788,754/2,788,754 for FY2024-25; and 2,853,111/2,938,663 for FY2025-26. Equality uniquely identifies FY2024-25 within this four-year window. **Inferred current chain-volume reference year: 2024-25**, not an API-declared base and not a price index set to 100. This dated observation succeeds the FY2023-24 inference from the 2026-11-23 probe in continuity F8; it does not rewrite that historical observation. It supplies no pre/post-vintage ratio-tolerance calibration. Use Original, not SA, for this FY identity check.
- **WPI:** the DSD declares optional BASE_PERIOD with `ABS:CL_BASE_PERIOD(1.0.0)`, but both sampled CSV values are blank. DECIMALS is absent from DSD and rows. The Original total-hourly-rates-excluding-bonuses index has FY2008-09 mean `(98.6+99.8+100.5+101.1)/4 = 100.000000`. ABS confirms a FY2008/09=100 reference and one-decimal publication of index movements. The reference is a financial-year average, not one quarter. The chosen annual-change measure is percent; do not apply an equals-100 invariant to it or to a seasonally adjusted quarter. A codelist containing possible base codes does not populate a missing BASE_PERIOD value.

Official locators, read 2026-12-04: [ABS re-referencing paper](https://www.abs.gov.au/statistics/detailed-methodology-information/information-papers/re-referencing-quarterly-consumer-price-index), section "Seasonally adjusted estimates", released 2026-01-28; [quarterly Trimmed Mean explanatory note](https://www.abs.gov.au/statistics/detailed-methodology-information/information-papers/quarterly-trimmed-mean-pre-october-2025-compilation-basis-explanatory-note), Background / Seasonal adjustment, released 2026-01-21; [ABS WPI FAQ](https://www.abs.gov.au/articles/frequently-asked-questions-faqs-about-wage-price-index), "How to read or interpret a price index", released 2023-11-15. Numerical findings above are from the timestamped API probes, not copied from those pages.

The base calculations were executed with `Rscript /tmp/abs-four-base-checks.R` on retained CSV files. It verifies four unique quarters in each index-base window and 32 unique (measure, period) rows in the GDP window, then computes the means/FY sums. The script and output are in the evidence archive. Reproduction logic:

```r
mean(as.numeric(index_rows$OBS_VALUE)) # four sorted quarters in the stated FY
# On each FY, Original GDP only:
sum(as.numeric(m1_rows$OBS_VALUE)) - sum(as.numeric(m3_rows$OBS_VALUE))
# Observed GDP differences: 127926, 62120, 0, -85552.
```

##### Referenced codelists and structure object hashes

Every enumeration below was resolved against its referenced agency, ID and exact version in the pinned structure response. All agencies are ABS. No extra BASE_PERIOD or DECIMALS codelist is invented for a DSD that does not reference it. OBS_COMMENT is a free-text attribute without an enumeration in all four structures. Hashes use our existing per-object sorted-key compact UTF-8 JSON rule from the preceding addendum, not an ABS guarantee. They identify this captured snapshot; they do not establish stability across future responses. The archive also contains a machine-readable handoff with the full URNs, chosen-key labels, raw request records and hashes.

**CPI_Q 1.0.0**, DSD `ABS:CPI_Q(1.0.0)`, canonical DSD sha256 `5697c445b3f37ea4cbe9637e9a5d255e20a9686007e6d893e7f571843047d159`.

| DSD field | Referenced ABS codelist (exact version) | Canonical object sha256 |
| :--- | :--- | :--- |
| dimension `MEASURE` | `CL_CPI_MEASURES(1.0.0)` | `a7ecf258df2d222baef67b9373f33384c343777e87135ec11da8cf50f91389ed` |
| dimension `INDEX` | `CL_CPI_INDEX_17(1.1.0)` | `0a21dbe588e8e9a9ab849b318485b68304e0c1b26702566e923162a960f42205` |
| dimension `TSEST` | `CL_TSEST(1.0.0)` | `047b0d53bd6dc1581764ca51cca30b890a94985fdb458b06aa5bd840a61a37b2` |
| dimension `REGION` | `CL_CPI_REGION(1.0.0)` | `56332306b1ca9e436e8dc29d1a280d6adb949fc0efae409eb6e6ae39819c3c2a` |
| dimension `FREQ` | `CL_FREQ(1.0.0)` | `c7575625bc6133f1fa1fc293779594e07b12750fcfc518081a74dc42a1441f3a` |
| attribute `UNIT_MEASURE` | `CL_UNIT_MEASURE(1.0.0)` | `56826841e8182acacd58df561eb251e1b67b5c1d94b71c12812ad5ea139c5958` |
| attribute `OBS_STATUS` | `CL_OBS_STATUS(1.0.0)` | `d26fcb20f02aba33ce50e6aec5950c3c3f1a73338e347e6eac83e81c5edab5b7` |
| attribute `DECIMALS` | `CL_DECIMALS(1.0.0)` | `055936a5bded99f08f548f40cbccaa3ca67d6fb94dd0b4dafcb5c5472167b3e9` |

**LF 1.0.0**, DSD `ABS:LF(1.0.0)`, canonical DSD sha256 `7e0e93554aa444dfcdda6fee2ba2f7d107969218e3ad8308e4bb7b3c83cc0049`.

| DSD field | Referenced ABS codelist (exact version) | Canonical object sha256 |
| :--- | :--- | :--- |
| dimension `MEASURE` | `CL_LF_MEASURE(1.0.0)` | `791211d273a6a1dd21ac34a82d2a80fa74d74d70be79f3be101c69d4db19e539` |
| dimension `SEX` | `CL_SEX(1.0.0)` | `79876516eaa15a785663ba434ff293305467ecf7bfd1517bd3bb5cbdeb518b9d` |
| dimension `AGE` | `CL_LF_AGE(1.0.0)` | `9c55320f9d4e5440ef67dc766d4966397d3dbb271891fab7372984bf04389b8c` |
| dimension `TSEST` | `CL_TSEST(1.0.0)` | `047b0d53bd6dc1581764ca51cca30b890a94985fdb458b06aa5bd840a61a37b2` |
| dimension `REGION` | `CL_STATE(1.0.0)` | `2853df93267d21d7665e5243a0611d307adb88c139a7abdd088cf562ff331978` |
| dimension `FREQ` | `CL_FREQ(1.0.0)` | `c7575625bc6133f1fa1fc293779594e07b12750fcfc518081a74dc42a1441f3a` |
| attribute `UNIT_MEASURE` | `CL_UNIT_MEASURE(1.0.0)` | `56826841e8182acacd58df561eb251e1b67b5c1d94b71c12812ad5ea139c5958` |
| attribute `UNIT_MULT` | `CL_UNIT_MULT(1.0.0)` | `afdf13e0801b712a92264e1d3b86168cb631c391e61cb42b4a66f9cc864962e9` |
| attribute `OBS_STATUS` | `CL_OBS_STATUS(1.0.0)` | `d26fcb20f02aba33ce50e6aec5950c3c3f1a73338e347e6eac83e81c5edab5b7` |
| attribute `DECIMALS` | `CL_DECIMALS(1.0.0)` | `055936a5bded99f08f548f40cbccaa3ca67d6fb94dd0b4dafcb5c5472167b3e9` |

**ANA_AGG 1.0.0**, DSD `ABS:ANA_AGG(1.0.0)`, canonical DSD sha256 `322a248f20f9ffdd88ade3d67c95b2fbd8c0eb4211c649742cd35e02bd663f5a`.

| DSD field | Referenced ABS codelist (exact version) | Canonical object sha256 |
| :--- | :--- | :--- |
| dimension `MEASURE` | `CL_ANA_AGG_MEASURE(1.0.0)` | `12464f822cb00e9f7801d104ac1269c8d6504c5fa5d85b9323bcc2a98fac3d3e` |
| dimension `DATA_ITEM` | `CL_ANA_AGG_ITEM(1.0.0)` | `aa58f73395763d559493ddb95cc8d9191bb736cb74b7a8ce6ba753ebd734af98` |
| dimension `TSEST` | `CL_TSEST(1.0.0)` | `047b0d53bd6dc1581764ca51cca30b890a94985fdb458b06aa5bd840a61a37b2` |
| dimension `REGION` | `CL_STATE(1.0.0)` | `2853df93267d21d7665e5243a0611d307adb88c139a7abdd088cf562ff331978` |
| dimension `FREQ` | `CL_FREQ(1.0.0)` | `c7575625bc6133f1fa1fc293779594e07b12750fcfc518081a74dc42a1441f3a` |
| attribute `UNIT_MEASURE` | `CL_UNIT_MEASURE(1.0.0)` | `56826841e8182acacd58df561eb251e1b67b5c1d94b71c12812ad5ea139c5958` |
| attribute `UNIT_MULT` | `CL_UNIT_MULT(1.0.0)` | `afdf13e0801b712a92264e1d3b86168cb631c391e61cb42b4a66f9cc864962e9` |
| attribute `OBS_STATUS` | `CL_OBS_STATUS(1.0.0)` | `d26fcb20f02aba33ce50e6aec5950c3c3f1a73338e347e6eac83e81c5edab5b7` |

**WPI 1.2.0**, DSD `ABS:WPI(1.2.0)`, canonical DSD sha256 `84af25c5af3ee1f4a1c1a71e5c41227fc5653436d673918b452ada242e462428`.

| DSD field | Referenced ABS codelist (exact version) | Canonical object sha256 |
| :--- | :--- | :--- |
| dimension `MEASURE` | `CL_WPI_MEASURES(1.1.0)` | `5fc01a9826e34a5a4abe95f8a110e4d5a1ce2aff688bda03a4bafbe5de2b9850` |
| dimension `INDEX` | `CL_WPI_PCI(1.0.0)` | `39ce17e0d469ac0be492a49a2abbff36ebe5f24f610b4afa62352c783e4fa897` |
| dimension `SECTOR` | `CL_SECTOR(1.0.0)` | `18108fb7fab0a052775b368867e6d9adf2ec7cde714e0a0b7d1e3f3109454f66` |
| dimension `INDUSTRY` | `CL_ANZSIC_2006(1.0.0)` | `3c11eaed2228eaee6676984f75242235c476e806ddc5a69b30492170a5c66f10` |
| dimension `TSEST` | `CL_TSEST(1.0.0)` | `047b0d53bd6dc1581764ca51cca30b890a94985fdb458b06aa5bd840a61a37b2` |
| dimension `REGION` | `CL_STATE(1.0.0)` | `2853df93267d21d7665e5243a0611d307adb88c139a7abdd088cf562ff331978` |
| dimension `FREQ` | `CL_FREQ(1.0.0)` | `c7575625bc6133f1fa1fc293779594e07b12750fcfc518081a74dc42a1441f3a` |
| attribute `UNIT_MEASURE` | `CL_UNIT_MEASURE(1.0.0)` | `56826841e8182acacd58df561eb251e1b67b5c1d94b71c12812ad5ea139c5958` |
| attribute `BASE_PERIOD` | `CL_BASE_PERIOD(1.0.0)` | `1e2192039071451f9ec84d5f4fd74f4da4f2e32de814c888623faa2ebaa85ffd` |
| attribute `OBS_STATUS` | `CL_OBS_STATUS(1.0.0)` | `d26fcb20f02aba33ce50e6aec5950c3c3f1a73338e347e6eac83e81c5edab5b7` |

##### Scope still unresolved

- `lastNObservations=1` confirms a populated latest sample, not earliest coverage or an expected total count for a future ingestion window. Before asserting slice completeness, query `availableconstraint/ABS,{ID},{ver}/{full-key}/all/TIME_PERIOD` and validate a bounded CSV window; record both results. No served-date SLA or release-vintage equality is inferred.
- The CPI_Q Original candidate returned no records, but no all-combinations search was run. These pins should use the chosen SA keys. A different requested Original series needs its own data probe; do not silently substitute a different statistic.
- DSD/CSV absent or blank precision/base attributes stay absent or blank. CPI_Q publication precision beyond these samples needs the exact target workbook/series if a comparison requires it. GDP FY2024-25 is empirically inferred, not a new SDMX BASE_PERIOD value; official release-methodology confirmation would strengthen its attribution.
- Metadata returns NonProductionDataflow=true on all four selected flows; this is not a ceased/currentness signal. No product-level data licence or whole-pipeline acceptance is issued. The snapshot hash pins are evidence for Coding Bot to review, not changes to config.

##### Reconciled summary for config authoring (single primary table)

This table reconciles the two concurrent live probe logs above (`f21241b` takeover probes and `18585f3` Research Bot independent probes, both executed 2026-12-04 UTC). Both logs match 100% on all four DSD canonical hashes, all 36 referenced codelist canonical hashes, dimension orders, `DECIMALS`/`BASE_PERIOD` presence and emptiness, and the `ANA_AGG` FY `2024-25` CVM reference-year inference. Every primary key below has passed DSD arity, codelist membership, `availableconstraint/TIME_PERIOD` (`obs_count` + date range), and `lastNObservations=1` data presence. Optional alternate keys validated by one log only are separated so Coding Bot has one unambiguous primary key set; no required diagnostic sits in the optional column (`M3.GPM.10.AUS.Q` is listed with the `ANA_AGG` primary keys because the CVM reference-year check needs it).

| Dataflow | Version (CEASED?) | DSD dimension order (count) | Primary config keys (full `availableconstraint` + data validated) | Additional validated optional keys | `TSEST` in play | Base semantics (verified 2026-12-04) | `DECIMALS` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `CPI_Q` | `1.0.0` (active; no `CEASED`) | `MEASURE.INDEX.TSEST.REGION.FREQ` (5) | `1.999902.20.50.Q` (Trimmed Mean index SA, `obs_count=179`, `1982-Q1..2026-Q3`); `1.999901.20.50.Q` (All groups CPI SA, `obs_count=160`, `1986-Q4..2026-Q3`) | `3.999902.20.50.Q` (Trimmed Mean YoY SA, `lastNObservations=1` only; run `availableconstraint` before pinning) | `20` only (`1.999902.10.50.Q` returned HTTP 404) | `BASE_PERIOD` absent (`not_stated`); FY `2011-12` 4-quarter mean = `100.0` verified on both SA index keys (external ABS reference) | Declared/present (`CL_DECIMALS 1.0.0`), blank (`""`) in all sampled rows |
| `LF` | `1.0.0` (active; no `CEASED`) | `MEASURE.SEX.AGE.TSEST.REGION.FREQ` (6) | `M13.3.1599.20.AUS.M` (Unemployment rate SA, `PCT`, `UNIT_MULT=0`, `obs_count=585`, `1978-02..2026-10`); `M3.3.1599.20.AUS.M` (Employed persons SA, `NUM`, `UNIT_MULT=3`, `obs_count=585`, `1978-02..2026-10`) | `M13.3.1599.10.AUS.M` (Unemployment rate Original, `obs_count=585`, `1978-02..2026-10`) | `10`, `20`, `30` | `BASE_PERIOD` absent (non-index flow: rates in `PCT`, counts in thousands; no `=100` base check) | Declared/present (`CL_DECIMALS 1.0.0`), populated (`"1"`) in all sampled rows |
| `ANA_AGG` | `1.0.0` (active; no `CEASED`) | `MEASURE.DATA_ITEM.TSEST.REGION.FREQ` (5) | `M1.GPM.20.AUS.Q` (Real GDP CVM SA, `obs_count=269`, `1959-Q3..2026-Q3`); `M1.GPM.10.AUS.Q` (Real GDP CVM Original, `obs_count=269`, `1959-Q3..2026-Q3`); `M3.GPM.10.AUS.Q` (Nominal GDP Original, `obs_count=269`, `1959-Q3..2026-Q3`) — required, not optional: the in-place CVM reference-year check runs on Original `sum(M1.GPM) == sum(M3.GPM)`, so a config that omits `M3.GPM.10.AUS.Q` cannot reproduce the base check | — (none; no ANA_AGG key is optional) | `10`, `20`, `30` | `BASE_PERIOD` absent (`not_stated`); CVM `AUD` millions (`UNIT_MULT=6`); active CVM reference year empirically inferred as **`2024-25`** from Original `sum(M1.GPM) == sum(M3.GPM) == 2,788,754` (rolled in place from `2023-24` under unchanged `1.0.0`) | Absent in DSD & CSV |
| `WPI` | `1.2.0` (active; no `CEASED`) | `MEASURE.INDEX.SECTOR.INDUSTRY.TSEST.REGION.FREQ` (7) | `1.THRPEB.7.TOT.10.AUS.Q` (Quarterly Index Original, `obs_count=117`, `1997-Q3..2026-Q3`); `1.THRPEB.7.TOT.20.AUS.Q` (Quarterly Index SA, `obs_count=117`, `1997-Q3..2026-Q3`) | `3.THRPEB.7.TOT.20.AUS.Q` (YoY SA, `lastNObservations=1` only; run `availableconstraint` before pinning) | `10`, `20`, `30` | `BASE_PERIOD` declared (`CL_BASE_PERIOD 1.0.0`) & CSV column present, blank (`""`) in all sampled rows (`not_stated`); FY `2008-09` 4-quarter mean = `100.0` holds on `TSEST=10` Original only (SA mean = `100.125`) | Absent in DSD & CSV |

---

## 12. Tooling Setup

| Tool | Status | Notes |
|---|---|---|
| Claude Code CLI | ✅ Installed v2.1.330, authenticated via Pro account | `claude-sonnet-5-5` model pinned |
| Python | Available | Standard library + requests for API calls |
| Git | Available | Track project under `./ABSdataAPI` |
| Cron/journald | TBD | For scheduled polling |

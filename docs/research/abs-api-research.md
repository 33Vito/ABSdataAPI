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

---

## 12. Tooling Setup

| Tool | Status | Notes |
|---|---|---|
| Claude Code CLI | ✅ Installed v2.1.330, authenticated via Pro account | `claude-sonnet-5-5` model pinned |
| Python | Available | Standard library + requests for API calls |
| Git | Available | Track project under `./ABSdataAPI` |
| Cron/journald | TBD | For scheduled polling |

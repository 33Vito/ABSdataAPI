# ABSdataAPI — Multi-Channel Ingestion & Reconciliation Spec (Draft v0.1)

> Status: **draft for review**. Written 2026-11-29 on branch `spec/multi-channel-ingestion`.
> Every statement is tagged as one of the following:
> - **[V] verified**: backed by the research notes, which are linked rather than copied, per the [README evidence rules](../../README.md#evidence-rules)
> - **[P] proposal**: a design choice in this spec, open to change
> - **[Q] open question**: needs a decision from TL (see [§12](#12-open-questions))

---

## 1. Purpose

The project's end goal is to **migrate an Excel-based, manually refreshed ABS data system to an automated one**. This prototype exists to provide the evidence for that migration decision. It is not meant to be the production system itself.

The prototype answers three questions:

1. **Which channel should be primary for each dataset, and which should be the fallback?** Candidates are the ABS Data API, ABS time-series Excel, the Indicator API, web scraping and an agent-assisted path.
2. **Do the automated outputs reproduce what the current Excel process produces?** If not, why not, and is each difference harmless or a genuine problem?
3. **What will it cost to run and maintain?** This covers failure modes, latency on release day and how much human attention the system needs.

The final deliverables are a **channel × criteria decision matrix** ([§9](#9-channel-evaluation--decision-matrix)) and a **per-dataset reconciliation report**.

### Non-goals (Phase 1)

- Serving economists, which belongs to the consumption layer (Phase 3 in [abs-api-research §9](../research/abs-api-research.md#9-suggested-poc-architecture)).
- Splicing or chain-linking across series breaks. The lineage file only labels breaks ([continuity §5.7](../research/abs-series-continuity.md#5-what-phase-1-should-do)).
- Re-implementing RBA analytical series (`Source: RBA` columns).
- Agents writing observation values directly. See [§7](#7-agentic-channel-scope).

---

## 2. Design principles

1. **One interface, many channels [P].** Every channel implements the same `Channel` protocol and emits the same canonical observation schema. Adding a channel means writing one class, with no change to storage or reconciliation.
2. **Raw first, parse second [P].** Every byte fetched is saved with a manifest before anything is parsed. A parser can then be fixed and re-run without fetching again, and every reconciliation diff can be traced to a file and a hash.
3. **Codes are the data and labels are only for display [V].** Joins, diffs and identity use codes ([continuity §5.3](../research/abs-series-continuity.md#5-what-phase-1-should-do)).
4. **Series identity is explicit, never inferred from names [V].** For SDMX, identity is `(agency, dataflow, exact version, full key)` ([continuity §5.1](../research/abs-series-continuity.md#5-what-phase-1-should-do)). The Data API does not expose ABS Series IDs, so cross-channel identity goes through a curated mapping ([reconciliation §2](../research/published-table-reconciliation.md#2-structural-mechanics-of-cross-channel-linking)).
5. **Append-only vintages [P].** Observations are never overwritten. Each fetch run is a vintage, and revisions are diffs between vintages.
6. **Classify, don't just fail [V].** A diff is given a reason category from the [reconciliation taxonomy](../research/published-table-reconciliation.md#6-decision-taxonomy-justified-transformations-vs-comparability-problems) before anyone looks at it.
7. **Config, not code, for datasets [V/P].** Dataflows, versions, keys, canaries and mappings live in `config/`, as the README already plans.

---

## 3. Channels and their roles

| # | Channel | What it fetches | Planned role | Why |
|---|---|---|---|---|
| C1 | **ABS Data API** (SDMX 2.1 REST) | Bounded `startPeriod`/`endPeriod` slices for pinned `dataflow@version` | **Primary candidate** | Keyless, dimensional and covers all data [V]. It is Beta, has gateway limits and its release-day timing is undocumented [V]. |
| C2 | **ABS time-series Excel** (`*.xlsx` from release pages) | The same tables the current manual process uses | **Baseline / ground truth** and fallback for API coverage gaps | It is what the business trusts today. It carries ABS Series IDs. It holds data the API lacks, such as Non-market and Farm/Non-farm GDP [V]. |
| C3 | **ABS Time Series Directory** (`TSSearchServlet`) | Metadata: series ID → table, workbook URL, latest period | **Discovery for C2.** Resolves the current workbook URL instead of hardcoding it. | Keyless, XML metadata only [V]. |
| C4 | **ABS Indicator API** | Whole headline dataflows (`CPI_H`, `LF_H`, …) | **Release-day latency benchmark** (Phase 2) | Production status, publishes at embargo lift [V]. Needs a key [V] and has no filters. **[Q1]** |
| C5 | **RBA statistical tables** (CSV/XLSX) | G1, G4, H1, H5 and similar | **External cross-check (T+1)** | Economists currently consume these. Already shown to reconcile under defined rules [V]. |
| C6 | **Web scraping** (abs.gov.au HTML) | Release calendar, "latest release" key figures, workbook links | **Scheduling and smoke check only**, never a data source for full series | Fragile by nature. Its real value is the release calendar, which drives when to poll. [P] |
| C7 | **Agent-assisted** | See [§7](#7-agentic-channel-scope) | **Discovery, mapping proposals and diff triage**, evaluated as a channel | Tests whether an LLM agent can reduce the hardest manual work, which is mapping and explaining diffs. [P] |

> The project description lists "manual scraping → API → agentic". This spec reads "manual" as **C2, the current manual Excel download**, automated as-is, and gives HTML scraping (C6) a narrow scheduling role. **[Q4]**

---

## 4. Canonical data model

### 4.1 Observation (long format) [P]

| Column | Type | Notes |
|---|---|---|
| `run_id` | str | Fetch run (vintage) id, ULID |
| `channel` | enum | `data_api`, `ts_excel`, `indicator_api`, `rba`, `web`, `agent` |
| `source_ref` | str | e.g. `ABS,CPI,2.0.0` / `640101.xlsx` / `rba:g01hist` |
| `native_series_id` | str | SDMX key / ABS Series ID (`A2325846C`) / RBA mnemonic (`GCPIAG`) |
| `concept_id` | str \| null | Cross-channel id from the mapping (§5). Null if unmapped. |
| `freq` | enum | `M`, `Q`, `A`, … |
| `period` | str | Normalised `YYYY-MM` / `YYYY-Qn` / `YYYY` |
| `period_start` | date | For joins and sorting |
| `value_raw` | str | **Exactly as delivered**, used for exact half-up rounding ([reconciliation §6 A4](../research/published-table-reconciliation.md#6-decision-taxonomy-justified-transformations-vs-comparability-problems)) |
| `value` | float64 \| null | Parsed |
| `obs_status` | str \| null | e.g. `m` → excluded from completeness checks [V] |
| `unit`, `decimals`, `base_period` | str \| null | As delivered. `base_period` may be quarantined (§6). |
| `series_type` | str \| null | Original / SA / Trend (SDMX `TSEST`, Excel "Series Type") |
| `retrieved_at` | timestamptz | UTC |
| `raw_sha256` | str | Links to the raw file manifest |

### 4.2 Supporting tables [P]

- `fetch_runs`: run_id, channel, request (URL/params), HTTP status, bytes, duration, row counts (populated / `m`), error, trigger (`schedule` / `release_day` / `manual`).
- `series_registry`: one row per `(channel, source_ref, native_series_id)` with labels resolved against the **exact codelist version** ([continuity §5.2](../research/abs-series-continuity.md#5-what-phase-1-should-do)), first and last period, and status (`active` / `ceased` / `stale`).
- `series_map`: see §5.
- `lineage`: cross-version and cross-flow links ([continuity §5.7](../research/abs-series-continuity.md#5-what-phase-1-should-do)), read-only to the pipeline.
- `recon_results`: one row per compared observation pair with a classification (§6).

### 4.3 Storage [P]

```
outputs/                      (gitignored)
  raw/{channel}/{source}/{YYYY-MM-DD}/{run_id}.{csv|xlsx|xml|json|html}
  raw/{channel}/{source}/{YYYY-MM-DD}/{run_id}.manifest.json
  warehouse.duckdb            fetch_runs, observations, series_registry, recon_results
  parquet/observations/channel=…/source=…/   (export for R/Python users)
```

DuckDB + Parquet keeps the prototype file-based and serverless while staying queryable from R and Python. The migration target is a separate question. **[Q6]**

---

## 5. Series mapping: the core asset

The Data API has no ABS Series IDs [V], so linking C1 to C2, C4 and C5 needs a curated table. **This table, not the fetchers, is the hardest and most valuable piece of the project.**

`config/series-map.yaml` [P]:

```yaml
- concept_id: cpi.all_groups.aus.index.q.orig
  description: CPI All groups, Australia, index, quarterly, original
  members:
    data_api:  {source: "ABS,CPI,2.0.0", key: "1.10001.10.50.Q"}
    ts_excel:  {workbook: "640101.xlsx", series_id: "A2325846C"}   # example ID, verify
    rba:       {table: g01hist, series_id: GCPIAG}
  compare:
    published_decimals: 1          # explicit: DECIMALS is only populated in LF [V]
    transform: direct              # direct | yoy_pct | round_decimals
    valid_from: 2003-Q1
    tolerance: 1.0e-6
  evidence: "value-fingerprint match 2026-11-29, 0 diffs / 214 periods"
  status: verified                 # proposed | verified | inferred | broken
```

### 5.1 How mappings get built [P]

1. **Seed** with the canaries already reconciled in the research ([reconciliation §8 Tier 3](../research/published-table-reconciliation.md#tier-3--t1-canary-check-against-rba-csv-tables)).
2. **Value-fingerprint matching (automated):** for each unmapped Excel series, compare it on the overlap window against SDMX series in the same dataflow, frequency and series type, after rounding to the Excel precision. A unique exact match gives `proposed`. Several matches go to human or agent review.
3. **Agent proposals (C7):** for the remainder, the agent proposes a key from labels and metadata. **The proposal only counts once step 2 confirms it by value.**
4. A human promotes `proposed` to `verified`. Nothing is `verified` without a value check.

Every configured key is validated at startup for arity against the DSD and for data existence via `availableconstraint` ([reconciliation §8 Tier 1.4](../research/published-table-reconciliation.md#tier-1--every-poll-zero-external-downloads-fail-fast-invariants)) [V].

---

## 6. Reconciliation engine

### 6.1 Flow [P]

```
for each concept_id with ≥2 channel members:
    align on (freq, period) within valid_from .. min(max_period per side)
    if one side's latest period > the other's   → whole comparison = vintage_skew (retry later)
    normalise: drop obs_status=m, apply transform, round value_raw half-up to published_decimals
    classify each pair
write recon_results; summarise per dataset / per channel pair
```

### 6.2 Classification [V: taxonomy from research, labels P]

| Class | Meaning | Counts as failure? |
|---|---|---|
| `exact` | `abs(a-b) ≤ tolerance` on raw values | no |
| `rounded` | Equal after rounding to published precision | no |
| `rounding_edge` | One-unit last-digit diff, unrounded value within ~1e-3 of a boundary | no (logged) |
| `vintage_skew` | One side holds a newer release (`api_not_yet_updated` in the research) | no (retry) |
| `missing_left` / `missing_right` | Period present on one side only, inside the overlap window | **yes**, unless it is a known coverage gap |
| `excluded` | Out of scope by rule (`Source: RBA`, before `valid_from`) | no |
| `metadata_defect` | Values agree but metadata is wrong (e.g. `BASE_PERIOD` bug [V]) | flagged |
| `mismatch` | Anything else | **yes** |

### 6.3 Invariant checks per poll [V]

Run the Tier 1 checks from [reconciliation §8](../research/published-table-reconciliation.md#tier-1--every-poll-zero-external-downloads-fail-fast-invariants) and the structural, staleness and in-place-rebase checks from [continuity §5](../research/abs-series-continuity.md#5-what-phase-1-should-do). These checks are not copied here. Implement them as named, individually testable checks in `absdataapi.checks`.

---

## 7. Agentic channel scope

The agent is **evaluated as a channel**, but its output is metadata and explanations, never observation values.

| Task | Input | Output | Verified by |
|---|---|---|---|
| A1. Discovery | "monthly trimmed mean CPI, SA, Australia" | `dataflow@version` + key | `availableconstraint` + bounded probe |
| A2. Mapping proposals | Unmapped Excel series (ID, title, unit, type) | Candidate SDMX key(s) | Value fingerprint (§5.1) |
| A3. Diff triage | A `mismatch` / `missing_*` group + raw context | Proposed class + explanation + evidence links | Human review. Accuracy tracked over time. |
| A4. Structural change digest | Diff of dataflow/DSD/codelist snapshots | Plain-language change note | Human review |

Evaluation metrics: precision and recall against hand-labelled cases, cost per task, latency, and reproducibility (does the same input give the same output). Tools come from the pipeline's own read-only functions (search dataflows, get DSD, probe key, read recon diffs), exposed to the agent as tools. **[Q5]**

---

## 8. Package layout [P]

```
pyproject.toml
config/
  dataflows.yaml            pinned flows/versions (from research §5)
  series-map.yaml           §5
  lineage.yaml              continuity §5.7
  canaries.yaml             reconciliation Tier 2/3
src/absdataapi/
  models.py                 Observation, FetchRequest, RawPayload (pydantic / dataclasses, typed)
  channels/
    base.py                 Channel protocol: fetch() -> RawPayload; parse(RawPayload) -> DataFrame
    data_api.py             C1
    ts_excel.py             C2 (+ C3 discovery)
    indicator_api.py        C4 (stub until key)
    rba.py                  C5
    web.py                  C6 release calendar
  agent/                    C7 tools + task runners
  store.py                  raw manifests, DuckDB, Parquet export
  registry.py               codelist resolution, series_registry
  mapping.py                series-map load/validate, fingerprint matcher
  reconcile.py              §6
  checks.py                 invariants
  cli.py                    `absdata fetch|reconcile|report|map-suggest`
tests/
  fixtures/                 small recorded raw payloads per channel
```

The `Channel` protocol [P]:

```python
class Channel(Protocol):
    name: ChannelName
    def fetch(self, req: FetchRequest) -> RawPayload: ...      # network only, no parsing
    def parse(self, raw: RawPayload) -> pd.DataFrame: ...      # pure, tested on fixtures
```

Keeping `parse` pure means every parser can be tested offline from recorded fixtures. Phase 1 uses synchronous HTTP (`httpx`) with low concurrency because of the gateway limits [V]. Async can come later if fan-out needs it.

---

## 9. Channel evaluation & decision matrix

Each criterion is measured from logged runs, not estimated.

| Criterion | Measured as |
|---|---|
| **Fidelity** | % of mapped observations classed non-failure vs the C2 baseline |
| **Coverage** | % of baseline (current Excel) series obtainable |
| **Release-day latency** | Time from 11:30 Canberra to first availability of the new period (polling log) |
| **Revision/vintage fidelity** | Does the channel serve revised history consistently with the others on the same day? |
| **Metadata quality** | Defects found (base period, units, decimals, ceased flags) |
| **Reliability** | Failure rate, truncations, timeouts, schema or URL breakages over the trial window |
| **Maintenance cost** | Code and config changes needed per month to keep it working |
| **Access & governance** | Key required? SLA? Terms? |

Output: one matrix per dataset (CPI, LF, ANA, WPI, …) plus a recommended `primary / fallback / cross-check` assignment.

---

## 10. Milestones [P]

| M | Scope | Exit criterion |
|---|---|---|
| **M0** | Skeleton: package, config schema, `Channel` base, store, fixtures, CI (ruff, mypy, pytest) | `pytest` green offline |
| **M1** | C1 + C2 (+C3) for **CPI, LF, ANA, WPI** headline tables. Seed mapping. Reconcile. | First reconciliation report that reproduces the research's known results (e.g. LF 0% raw / 100% rounded) |
| **M2** | C5 RBA canaries. C6 release calendar. Release-day runs. | Latency measured on ≥2 real release days; `vintage_skew` logic validated live |
| **M3** | C7 agent tasks A1–A3; fingerprint matcher scaled to all baseline series | Agent precision measured on a labelled set |
| **M4** | C4 Indicator API (if key) | Indicator vs Data API parity + latency |
| **M5** | Decision matrix + migration recommendation | Doc reviewed by TL |

---

## 11. Risks

- **Release-day behaviour is unobserved** [V gap]. Most of the design is inferred until M2 runs on real release days.
- **Mapping effort scales with the baseline.** The fingerprint matcher is the mitigation, and an unknown baseline size is the risk. **[Q2]**
- **Excel layout drift** (sheet names, header rows). C2 parses the ABS time-series layout by its metadata rows (Series ID row and similar), not by fixed cell positions.
- **Beta API changes** (versions, codelists). Covered by the structural checks; the pipeline never auto-switches version [V].

---

## 12. Open questions

| # | Question | Default if unanswered |
|---|---|---|
| Q1 | Is there an Indicator API key, or should one be requested now (~1 week)? | Stub C4, defer to M4 |
| Q2 | What exactly is the current Excel process: which workbooks/series, and is there an inventory? | Use the 4–5 headline tables from the research |
| Q3 | Where will fetches run? This sandbox cannot reach `abs.gov.au` / `data.api.abs.gov.au`. | Build offline with fixtures; TL runs live |
| Q4 | Does "manual scraping" mean the Excel downloads (C2) or HTML scraping (C6)? | As in §3 |
| Q5 | Agent channel: which model/API, and is calling an LLM from this pipeline acceptable (data governance)? | Claude API, metadata only |
| Q6 | Is DuckDB/Parquet acceptable for the prototype, and is the migration target known (e.g. RBA EDP)? | DuckDB/Parquet |
| Q7 | Python only, or does any part need an R interface for economists? | Python; Parquet is readable from R |

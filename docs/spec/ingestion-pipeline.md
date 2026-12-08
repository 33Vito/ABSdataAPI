# ABSdataAPI — Phase 2 Multi-Channel Ingestion & Reconciliation Spec (Draft v0.2)

> Status: **draft for review**. v0.1 written 2026-11-29; v0.2 revised 2026-12-04 on branch `spec/multi-channel-ingestion` against the Phase 1 C1 pipeline merged from `feat/phase1-pipeline`.
> Scope: this spec designs **Phase 2**, channels C2–C7, series mapping, reconciliation and the decision matrix. It does **not** re-specify C1 (the ABS Data API pipeline). C1 is built and its behaviour is defined by the code in `src/absdataapi/`, `config/dataflows.yaml` and the ingestion invariants in [AGENTS.md](../../AGENTS.md#ingestion-invariants).
> Every statement is tagged as one of the following:
> - **[V] verified**: backed by a research note (linked, not copied, per the [README evidence rules](../../README.md#evidence-rules)) or by the built code (file named)
> - **[P] proposal**: a design choice in this spec, open to change
> - **[Q] open question**: needs a decision from TL (see [§12](#12-open-questions))

---

## 1. Purpose

**Owner's stated goal:** the end goal is to replace the existing system that uses ABS's Excel publications as its data source, because ABS has published its data via Excel for many years. This prototype provides the evidence for that replacement decision. It is not meant to be the production system itself.

The prototype answers three questions:

1. **Which channel should be primary for each dataset, and which should be the fallback?** Candidates are the ABS Data API (C1, built), ABS time-series Excel, the Indicator API, web scraping and an agent-assisted path.
2. **Do the automated outputs reproduce what the ABS Excel publications deliver?** If not, why not, and is each difference harmless or a genuine problem?
3. **What will it cost to run and maintain?** This covers failure modes, latency on release day and how much human attention the system needs.

The final deliverables are a **channel × criteria decision matrix** ([§9](#9-channel-evaluation--decision-matrix)) and a **per-dataset reconciliation report**.

### Non-goals (Phase 2)

- Re-specifying C1. Phase 2 changes to C1 are limited to what C2–C7 need to read from its outputs.
- Serving economists, which belongs to the consumption layer (Phase 3 in [abs-api-research §9](../research/abs-api-research.md#9-suggested-poc-architecture)).
- Splicing or chain-linking across series breaks. The lineage file only labels breaks ([continuity §5](../research/abs-series-continuity.md#5-what-phase-1-should-do)).
- Re-implementing RBA analytical series (`Source: RBA` columns).
- Agents writing observation values directly. See [§7](#7-agentic-channel-scope).
- A database engine. The CSV/Parquet revision store stays the source of truth (owner decision, 2026-12-04; see [§4.3](#43-storage)).

---

## 2. Design principles

1. **Two interfaces, many channels [P].** Channels that deliver observations (C1, C2, C4, C5) implement an **observation-channel** interface and emit rows that extend the built store schema ([§4.1](#41-observation-row-extends-the-built-store)). Channels that deliver metadata or events (C3, C6, C7) implement a **metadata/event** interface and never emit observations ([§8.1](#81-channel-interfaces-p)).
2. **Raw first, parse second [V].** Every response body is saved with its request, UTC fetch time and sha256 before parsing, and a run can be regenerated from the raw snapshot with the network disabled (`fetch.RawSnapshot`, `pipeline.regenerate`). Phase 2 channels reuse this unchanged.
3. **Codes are the data and labels are only for display [V].** Joins, diffs and identity use codes ([continuity §5](../research/abs-series-continuity.md#5-what-phase-1-should-do); built in `codelist.py` and `store.py`).
4. **Series identity is explicit, never inferred from names [V].** For SDMX, identity is `(agency, dataflow, exact version, full key)` (`revisions.IDENTITY`; [continuity §5](../research/abs-series-continuity.md#5-what-phase-1-should-do)). The Data API does not expose ABS Series IDs, so cross-channel identity goes through a curated mapping ([reconciliation §2](../research/published-table-reconciliation.md#absence-of-abs-series-ids-and-verified-codelist-resolution)).
5. **Append-only vintages [V].** Observations are never overwritten; a revision is a new row and replaying a snapshot adds no rows (`revisions.py`; AGENTS.md invariant 7). Phase 2 stores follow the same rule.
6. **Classify, don't just fail [V].** A diff gets a reason class from the [reconciliation taxonomy](../research/published-table-reconciliation.md#6-decision-taxonomy-justified-transformations-vs-comparability-problems) before anyone looks at it, and an unclassified finding blocks publication (`invariants.py` reconciliation gate; AGENTS.md invariant 8).
7. **Config, not code, for datasets [V].** Dataflows, versions, keys, canaries, precisions and mappings live in `config/`, and the loader rejects evidence-bearing entries without a locator and `verified_on` (`config.py`; AGENTS.md invariants 1–2).

---

## 3. Channels and their roles

| # | Channel | What it fetches | Planned role | Why |
|---|---|---|---|---|
| C1 | **ABS Data API** (SDMX 2.1 REST) — **built** | Bounded `startPeriod`/`endPeriod` slices for pinned `dataflow@version` | **Primary candidate** | Keyless and dimensional [V]. Coverage was audited against the headline Excel tables with **known gaps**: no ABS Series IDs, 18 Non-market series absent from `ANA_AGG`, Farm/Non-farm GDP absent from `ANA_*` flows ([reconciliation §3 Discrepancy 3](../research/published-table-reconciliation.md#followed-discrepancy-3-national-accounts-coverage-gaps-in-the-data-api), [§6 B6](../research/published-table-reconciliation.md#6-decision-taxonomy-justified-transformations-vs-comparability-problems)) [V]. It is Beta, has gateway limits and its release-day timing is undocumented ([README evidence rules](../../README.md#evidence-rules)) [V]. |
| C2 | **ABS time-series Excel** (`*.xlsx` from release pages) | The headline tables the existing system uses | **Baseline / ground truth** and fallback for C1 coverage gaps | It is the source the existing system is built on. It carries ABS Series IDs. It holds data the API lacks, such as Non-market and Farm/Non-farm GDP [V: same locators as C1]. |
| C3 | **ABS Time Series Directory** (`TSSearchServlet`) | XML metadata: catalogue numbers, table titles, series IDs ([abs-api-research §1](../research/abs-api-research.md#1-the-three-abs-apis)) [V] | **Series-ID discovery for C2** [P]. Whether it can also resolve the current workbook URL or latest period is **unproven** [Q8]. | Keyless, XML metadata only [V]. The research resolves workbook URLs by scraping the release HTML page (`resolve_abs_xlsx()` in [reconciliation §7](../research/published-table-reconciliation.md#7-reproducible-verification-example-r)) [V], so that is the fallback until Q8 is answered. |
| C4 | **ABS Indicator API** | Whole headline dataflows (`CPI_H`, `LF_H`, …) | **Release-day latency benchmark** | Production status, publishes at embargo lift ([README evidence rules](../../README.md#evidence-rules)) [V]. Needs a key and has no filters ([abs-api-research §1](../research/abs-api-research.md#1-the-three-abs-apis)) [V]. **[Q1]** |
| C5 | **RBA statistical tables** (CSV) | `g1-data.csv`, `g4-data.csv`, `h1-data.csv`, `h4-data.csv`, `h5-data.csv` | **External cross-check (T+1)** | Economists consume these. Already shown to reconcile under defined rules ([reconciliation §8 Tier 3](../research/published-table-reconciliation.md#tier-3--t1-canary-check-against-rba-csv-tables)) [V]. |
| C6 | **Web scraping** (abs.gov.au HTML) | Release calendar, release-page workbook links | **Scheduling and workbook-link resolution only**, never a data source for series | Fragile by nature. Its value is the release calendar (when to poll) and the workbook links the research already scrapes [P]. |
| C7 | **Agent-assisted** | See [§7](#7-agentic-channel-scope) | **Discovery, mapping proposals and diff triage**, evaluated as a channel | Tests whether an LLM agent can reduce the hardest manual work, which is mapping and explaining diffs. [P] |

> The project description lists "manual scraping → API → agentic". This spec reads "manual" as **C2, the ABS Excel publications the existing system uses**, automated as-is, and gives HTML scraping (C6) a narrow scheduling and link-resolution role. **[Q4]**

---

## 4. Canonical data model

### 4.1 Observation row: extends the built store

C1's append-only revision store (`outputs/store/observations.csv`) has these columns, from `revisions.store_columns()` [V]:

| Column | Notes |
|---|---|
| `agency_id`, `dataflow_id`, `dataflow_version`, `series_key` | The 4-part identity (`revisions.IDENTITY`) |
| `time_period` | SDMX period string (`YYYY-MM`, `YYYY-QN`) |
| `obs_value` | **String, exactly as delivered** (`store.py`: "Values are kept as delivered strings") |
| `obs_status` | e.g. `m`; missing rows are counted apart and never turned into zero (`invariants.py`) |
| tracked metadata columns | The SDMX attributes listed in config under `revision_store.tracked_metadata_attributes` |
| `fetched_at_utc`, `raw_sha256`, `run_id` | Provenance. `run_id` is `YYYYMMDDtHHMMSSz-hex6` (`pipeline.make_run_id`) |
| `revision_kind` | Value revision vs metadata-only revision (`revisions.py`) |

Phase 2 extensions [P]:

- **Non-SDMX observation channels (C2, C4, C5)** write the same column set to their own store files, mapping identity as follows. Values stay delivered strings; numeric parsing happens only inside reconciliation (§6).

  | Store column | C2 ABS Excel | C5 RBA CSV | C4 Indicator API |
  |---|---|---|---|
  | `agency_id` | `ABS` | `RBA` | `ABS` |
  | `dataflow_id` | workbook stem, e.g. `6401017` | table file stem, e.g. `g1-data` | Indicator dataflow, e.g. `CPI_H` |
  | `dataflow_version` | release reference period of the workbook, or `unknown` (AGENTS.md invariant 7: a version is not a vintage) | the table's `Publication date` row | as delivered, or `unknown` |
  | `series_key` | ABS Series ID, e.g. `A2325846C` | RBA series ID, e.g. `GCPIAG` | full key as delivered |
  | `time_period` | Excel date serial normalised to `YYYY-MM`/`YYYY-QN` ([reconciliation §2](../research/published-table-reconciliation.md#date-serials-spreadsheet-layout-and-trailing-placeholders)) | `DD/MM/YYYY` normalised the same way | as delivered |

- **New column `channel`** (`data_api`, `ts_excel`, `indicator_api`, `rba`) on Phase 2 store files. C1's existing store is left unchanged; its rows are read as `channel = data_api`.
- **Excel/RBA metadata** (unit, series type, the RBA `Source` row (`ABS`, `ABS / RBA`, `RBA`), `Publication date`) are stored as tracked metadata columns, so a metadata-only change is a `metadata` revision as in C1.

### 4.2 Supporting records [P]

- **Run manifest** per channel run: reuse `manifest.py` (requests with URL, status, bytes, sha256; `code_commit`; `config_sha256`; raw snapshot index sha256) [V: built]. Phase 2 adds only channel-specific fields (e.g. RBA `Publication date`).
- `series_registry`: one row per `(channel, agency_id, dataflow_id, series_key)` with labels resolved against the **exact codelist version** for SDMX ([continuity §5](../research/abs-series-continuity.md#5-what-phase-1-should-do)), first and last period, and status (`active` / `ceased` / `stale`).
- `series_map`: see §5.
- `lineage`: already in `config/lineage.yaml` and read only to warn and label [V].
- **Reconciliation results** (§6.4): one row per compared observation pair plus a reconciliation manifest. Every result carries the **mapping version** (`series-map.yaml` sha256 and its `map_version`), the **config sha256**, the **code commit** (reused from `manifest.code_commit`), and the **run ids and raw sha256s of both sides** [P].

### 4.3 Storage

Built layout [V: `pipeline.py`, `revisions.py`]:

```
outputs/                          (gitignored)
  raw/{run_id}/                   raw snapshot: response bodies + index (sha256 per request)
  data/{stem}.csv|.parquet        per-run published output
  data/{stem}.typed.parquet       typed view of the Parquet: decimal obs_value, real nulls;
                                  outside content_hash, never blocks publication
  data/{stem}.manifest.json       provenance manifest
  store/observations.csv          append-only revision store (C1), plus legacy segments
  regen/{run_id}/                 offline regeneration output
```

Phase 2 additions [P]:

```
outputs/
  store/{channel}/observations.csv   append-only store per Phase 2 observation channel
  recon/{recon_run_id}/results.csv|.parquet
  recon/{recon_run_id}/manifest.json
```

The CSV/Parquet store is the source of truth; there is no DuckDB and no pandas in the design (owner decision). A read-only query view over the Parquet files may be considered later; it would not be part of the pipeline. **[Q6]**

---

## 5. Series mapping: the core asset

The Data API has no ABS Series IDs ([reconciliation §2](../research/published-table-reconciliation.md#absence-of-abs-series-ids-and-verified-codelist-resolution)) [V], so linking C1 to C2, C4 and C5 needs a curated table. **This table, not the fetchers, is the hardest and most valuable piece of the project.**

`config/series-map.yaml` [P]. Each channel holds a **list of candidate sources**; more than one is allowed where the source attribution is uncertain.

```yaml
map_version: 1
concepts:
  - concept_id: cpi.all_groups.aus.index.q.orig
    description: CPI All groups, Australia, index, quarterly, original
    members:
      data_api:
        - {source: "ABS,CPI,2.0.0", key: "1.10001.10.50.Q"}
      ts_excel:
        - {workbook: "6401017.xlsx", series_id: "A2325846C"}
      rba:
        - {table: "g1-data.csv", series_id: "GCPIAG"}
    compare:                         # per channel pair
      data_api~ts_excel: {transform: direct, tolerance: 1.0e-6}
      data_api~rba:      {transform: direct, tolerance: 1.0e-6}
    valid_from: 1948-Q3              # G1 splices pre-ABS quarters before this
    evidence:
      - "published-table-reconciliation.md §4 Reconciliation Summary, rows 'Quarterly Original CPI vs 6401017.xlsx' and 'Quarterly Original CPI vs RBA Table G1 (g1-data.csv)'"
      - "published-table-reconciliation.md §7 Observed Output, line '[CPI-Q] CPI(2.0.0) 1.10001.Q vs 6401017 A2325846C: 313 qtrs, diffs=0; vs RBA G1 (29-Oct-2026) GCPIAG: 313 qtrs, diffs=0'"
    verified_on: null                # set only by the human promotion step (§5.1)
    status: proposed                 # proposed | verified | inferred | broken

  - concept_id: tot.goods_services.aus.index.q.sa
    description: Terms of trade, goods and services, SA (RBA H1 GOPITT)
    members:
      data_api:
        - {source: "ABS,BOP,1.0.0",     key: "4.130.20.Q",      role: primary}
        - {source: "ABS,ANA_AGG,1.0.0", key: "M5.TTR.20.AUS.Q", role: secondary}
      rba:
        - {table: "h1-data.csv", series_id: "GOPITT"}
    compare:
      data_api~rba: {transform: direct, tolerance: 1.0e-6, match: any_candidate}
    evidence:
      - "published-table-reconciliation.md §8 Tier 3, GOPITT two-candidate rule; §3 Followed Discrepancy 1"
    status: inferred                 # attribution rests on one discriminating quarter
```

Rules for multiple candidates [P, following [reconciliation §8 Tier 3](../research/published-table-reconciliation.md#tier-3--t1-canary-check-against-rba-csv-tables)]: with `match: any_candidate`, a pair passes if **either** candidate matches, and the result records **which** candidate matched (or both). A period where the candidates disagree is logged as a discriminating period, since it is the evidence that would settle the attribution.

The CPI example's evidence locators point at real research rows; the example is still `status: proposed` because it is a spec example.

### 5.1 How mappings get built [P]

**Nothing from a spec example is copied into `config/` as `verified`.** Config entries start `proposed` and are promoted only by step 4, with their own evidence locator and `verified_on` (which the built loader requires for evidence-bearing entries, `config.py`).

1. **Seed** with the canaries already reconciled in the research ([reconciliation §8 Tier 3](../research/published-table-reconciliation.md#tier-3--t1-canary-check-against-rba-csv-tables)), across `CPI`, `CPI_Q`, `ANA_AGG`, `BOP` (for `GOPITT`), `LF` and `WPI`.
2. **Value-fingerprint matching (automated):** for each unmapped Excel series, compare it on the overlap window against SDMX series in the same dataflow, frequency and series type with the §6.3 numeric comparison. A unique match gives `proposed`. Several matches go to human or agent review.
3. **Agent proposals (C7):** for the remainder, the agent proposes a key from labels and metadata. **The proposal only counts once step 2 confirms it by value.**
4. A human promotes `proposed` to `verified`, recording the evidence locator and `verified_on`. Nothing is `verified` without a value check.

Every configured SDMX key is validated for arity against the DSD and for data existence via `availableconstraint` or a bounded probe ([reconciliation §8 Tier 1](../research/published-table-reconciliation.md#tier-1--every-poll-zero-external-downloads-fail-fast-invariants); AGENTS.md invariant 1) [V].

---

## 6. Reconciliation engine

### 6.1 Flow [P]

```
for each concept_id with ≥ 2 channel members:
  for each member and candidate source:
    # cadence check (§6.2): latest period not advanced on the expected release cadence
    if latest period has not advanced by the cadence from the C6 calendar:
        record stale (failure) for that member

  for each configured channel pair (left, right), for each candidate source:
    # triggers: a scheduled poll, a new C1/C2 run, or an advance of an RBA table's
    # Publication date row (§8 Tier 3), which triggers a re-compare
    latest_l, latest_r = latest populated period on each side

    # release-state rules (§6.2): release_state returns pending | alert | ready
    state = release_state(pair, latest_l, latest_r, right.publication_date,
                          abs_release_date from the C6 calendar)
    if state is pending:                 # api_not_yet_updated, excel_behind
        record state with first_seen; apply its staleness bound (2 business days [P])
        continue                         # skip the comparison for now
    if state is alert:                   # rba_lag_exceeded
        record state with first_seen; apply its staleness bound (5 business days [P])
        # no continue: an RBA lag does not stop the overlap comparison

    window = valid_from .. min(latest_l, latest_r)
    drop rows with obs_status = m (counted separately, never zero)
    parse obs_value strings to Decimal; apply transform (direct | yoy_pct)
    classify each aligned pair (§6.3)
  write results + recon manifest (§6.4); summarise per dataset / per channel pair
```

### 6.2 Release-state rules and staleness [P, rules from research]

The comparison window is always `valid_from .. min(latest_l, latest_r)`. Whether a later period on one side blocks the comparison depends on the channel pair:

| Pair | Situation | State | Action | Source |
|---|---|---|---|---|
| C1 vs C2 (ABS Excel) | Excel latest period **later** than the API's | `api_not_yet_updated` (pending) | Do not compare history (seasonal revisions arrive with the new release, so every diff is expected). Retry; **do not fail.** | [reconciliation §8 Tier 2](../research/published-table-reconciliation.md#tier-2--release-day-t-canary-check-against-4-headline-abs-xlsx-tables), [§6 A9](../research/published-table-reconciliation.md#6-decision-taxonomy-justified-transformations-vs-comparability-problems) [V: rule; the state itself is a design inference not yet seen live] |
| C1 vs C2 | Latest periods equal | — | Compare the full window. | same |
| C1 vs C2 | API latest period later than Excel's | `excel_behind` (pending) | Not covered by the research; treat as pending and apply the staleness bound. | [P] |
| C1 vs C5 (RBA) | The table's `Publication date` row has not yet advanced after the ABS release, and it is still **within T+2 business days** of the release date (from the C6 calendar) | — (ready) | Normal lag (expected T+1). Compare the existing overlap up to `min(max_api, max_rba)` **normally** and do not alert. When the `Publication date` row advances, that event triggers a re-compare ([§8 Tier 3](../research/published-table-reconciliation.md#tier-3--t1-canary-check-against-rba-csv-tables)). | [reconciliation §6 A6](../research/published-table-reconciliation.md#6-decision-taxonomy-justified-transformations-vs-comparability-problems) [V] |
| C1 vs C5 | The table's `Publication date` row has **not advanced by T+2 business days** after the ABS release (from the C6 calendar) | `rba_lag_exceeded` (alert) | Alert, and still compare the existing overlap up to `min(max_api, max_rba)`. | [reconciliation §6 A6, §8 Tier 3](../research/published-table-reconciliation.md#tier-3--t1-canary-check-against-rba-csv-tables) [V] |

**Staleness escalation [P].** A pending state (`api_not_yet_updated`, `excel_behind`) or an alert state (`rba_lag_exceeded`) that persists past a configured bound becomes the failure class `stale`. Defaults, set in config per dataset: pending states escalate after **2 business days** from the release date in the C6 calendar [P]; `rba_lag_exceeded` escalates after **5 business days** from its `first_seen` [P]. The same `stale` class applies to any member whose latest period has not advanced by the expected release cadence (AGENTS.md invariant 6), which covers series that stop silently without a `CEASED` flag ([continuity F8](../research/abs-series-continuity.md#f8-counterexamples-beyond-cpi-in-place-rebases-and-silent-stops-without-version-bumps)).

### 6.3 Classification [V: taxonomy from research, labels P]

Numerics are compared first, on the unrounded delivered values; rounding is applied only on a copy and only for pairs configured with `published_decimals`.

1. `exact` if `abs(a - b) <= 1e-6` on the parsed delivered strings ([reconciliation §6 A2](../research/published-table-reconciliation.md#6-decision-taxonomy-justified-transformations-vs-comparability-problems)). `obs_value` itself is never rounded.
2. Only if the pair's `compare` block sets `published_decimals` (needed for, e.g., `LF` vs RBA H5 at 1 d.p., [§6 A4](../research/published-table-reconciliation.md#6-decision-taxonomy-justified-transformations-vs-comparability-problems)): round a **copy** of the higher-precision side's delivered string with exact decimal half-up to that many places, then compare → `rounded`. `DECIMALS` is populated only in `LF`, so the precision is set per pair in config, never inferred ([reconciliation §5](../research/published-table-reconciliation.md#5-cross-check-on-remaining-phase-1-dataflows-lf--wpi)) [V].
3. Otherwise apply the knife-edge rule → `rounding_edge`, else the remaining classes.

| Class | Meaning | Counts as |
|---|---|---|
| `exact` | `abs(a-b) ≤ 1e-6` on unrounded values | **passed** |
| `rounded` | Equal after half-up rounding of a copy to the pair's `published_decimals` | **passed** |
| `rounding_edge` | One-unit last-digit diff, unrounded value within ~1e-3 of a boundary | **passed** (logged) |
| `api_not_yet_updated`, `excel_behind` | Pending release state (§6.2) | **pending** (retry) |
| `rba_lag_exceeded` | RBA table's `Publication date` row not advanced by T+2 business days after the ABS release; the overlap is still compared | **alert** |
| `stale` | Pending/alert state past its bound, or series not advancing on cadence | **failure** |
| `missing_left` / `missing_right` | Period present on one side only, inside the window | **failure**, unless a known coverage gap |
| `excluded` | Out of scope by rule (`Source: RBA`, before `valid_from`, `obs_status = m`) | **excluded** |
| `metadata_defect` | Values agree but metadata is wrong (e.g. `BASE_PERIOD` bug, [reconciliation §4 Discrepancy 5](../research/published-table-reconciliation.md#followed-discrepancy-5-base_period25-metadata-bug-in-cpi200)) | flagged |
| `mismatch` | Anything else | **failure** |

### 6.4 Results and provenance [P]

`outputs/recon/{recon_run_id}/results.csv` has one row per aligned pair: `concept_id`, `pair`, `candidate` (which source matched, for multi-candidate members), `time_period`, `left_value`, `right_value` (delivered strings), `class`, `left_run_id`, `right_run_id`, `left_raw_sha256`, `right_raw_sha256`. Its `manifest.json` records `map_version`, the `series-map.yaml` sha256, `config_sha256`, `code_commit` (reused from `manifest.py`) and the per-class counts. `recon_run_id` uses `pipeline.make_run_id`.

### 6.5 Invariant checks per poll [V]

C1 already runs the Phase 1 checks (`structure.py`, `invariants.py`). Phase 2 channels run the applicable Tier 1 checks from [reconciliation §8](../research/published-table-reconciliation.md#tier-1--every-poll-zero-external-downloads-fail-fast-invariants) and the staleness and in-place-rebase checks from [continuity §5](../research/abs-series-continuity.md#5-what-phase-1-should-do), as named, individually testable checks added to `invariants.py`.

---

## 7. Agentic channel scope

The agent is **evaluated as a channel**, but its output is metadata and explanations, never observation values. It implements the metadata/event interface (§8.1).

| Task | Input | Output | Verified by |
|---|---|---|---|
| A1. Discovery | "monthly trimmed mean CPI, SA, Australia" | `dataflow@version` + key | `availableconstraint` + bounded probe |
| A2. Mapping proposals | Unmapped Excel series (ID, title, unit, type) | Candidate SDMX key(s) | Value fingerprint (§5.1) |
| A3. Diff triage | A `mismatch` / `missing_*` / `stale` group + raw context | Proposed class + explanation + evidence links | Human review. Accuracy tracked over time. |
| A4. Structural change digest | Diff of dataflow/DSD/codelist snapshots | Plain-language change note | Human review |

Evaluation metrics: precision and recall against hand-labelled cases, cost per task, latency, and reproducibility (does the same input give the same output). Tools come from the pipeline's own read-only functions (search dataflows, get DSD, probe key, read recon results), exposed to the agent as tools. **[Q5]**

---

## 8. Package layout

Built (Phase 1, C1) [V: `src/absdataapi/`, `pyproject.toml`]:

```
pyproject.toml              deps: httpx, pyarrow, pyyaml; dev: mypy (strict), ruff, pytest
config/
  dataflows.yaml            pinned flows/versions/keys with evidence (CPI, CPI_Q, LF, ANA_AGG, WPI)
  lineage.yaml
src/absdataapi/
  __main__.py               CLI: absdataapi run | regenerate | migrate-store
  config.py                 config loading and evidence validation
  fetch.py                  bounded requests, Transport, RawSnapshot (raw first, sha256)
  structure.py              structure checks before fetch
  codelist.py               versioned codelist resolution
  periods.py                period arithmetic
  invariants.py             completeness, base-type, reconciliation gate
  revisions.py              append-only revision store
  store.py                  output rows, CSV/Parquet writers, content hash
  manifest.py               run manifest, code_commit
  pipeline.py               live run, offline regeneration, make_run_id
tests/                      offline fixtures; test_live.py (pytest -m live)
```

Phase 2 additions [P], extending the same package:

| New module | Purpose | Reuses |
|---|---|---|
| `channels/base.py` | `ObservationChannel` and `MetadataSource` protocols (§8.1) | `fetch.Transport`, `fetch.RawSnapshot`, `fetch.RawRecord` |
| `channels/ts_excel.py` | C2: download workbook, parse `Data1` by its metadata rows (Series ID row), not fixed cells | `fetch`, `periods`, `revisions` (store), `manifest` |
| `channels/rba.py` | C5: parse RBA CSV, `Publication date`, `Source` row; strip padded rows | `fetch`, `periods`, `revisions`, `manifest` |
| `channels/indicator_api.py` | C4 (stub until a key exists) | `fetch`, `revisions`, `manifest` |
| `discovery/ts_directory.py` | C3 series-ID lookup | `fetch` (raw snapshot) |
| `discovery/release_pages.py` | C6 release calendar and workbook-link resolution | `fetch` (raw snapshot) |
| `mapping.py` | load/validate `series-map.yaml`, fingerprint matcher | `config` (evidence rules), `periods` |
| `reconcile.py` | §6 flow, release states, classification, results | `revisions` (read stores), `store.write_csv/write_parquet`, `manifest.code_commit`, `invariants` (reconciliation gate), `pipeline.make_run_id` |
| `agent/` | C7 tools and task runners | read-only functions of the modules above |

CLI additions [P]: `absdataapi fetch --channel ts_excel|rba|indicator_api`, `absdataapi reconcile`, `absdataapi map-suggest`. Excel parsing needs an `.xlsx` reader, which is not in the current dependencies. **[Q9]**

### 8.1 Channel interfaces [P]

```python
class ObservationChannel(Protocol):          # C1 (adapter over pipeline), C2, C4, C5
    name: ChannelName
    def fetch(self, req: ChannelRequest, snapshot: RawSnapshot) -> list[RawRecord]: ...  # network only
    def parse(self, snapshot: RawSnapshot, record: RawRecord) -> list[dict[str, str]]: ...  # pure; rows per §4.1

class MetadataSource(Protocol):               # C3, C6, C7
    name: ChannelName
    def fetch(self, req: ChannelRequest, snapshot: RawSnapshot) -> list[RawRecord]: ...
    def parse(self, snapshot: RawSnapshot, record: RawRecord) -> list[MetadataRecord]: ...
    # MetadataRecord: SeriesInfo (C3), ReleaseEvent / WorkbookLink (C6), Proposal (C7); never observations
```

Rows are plain `dict[str, str]`, as in the built store, so parsers stay pure and testable offline from recorded fixtures. HTTP stays synchronous (`httpx`) with low concurrency because of the gateway limits [V: `fetch.py`, README evidence rules].

---

## 9. Channel evaluation & decision matrix

Each criterion is measured from logged runs, not estimated.

| Criterion | Measured as |
|---|---|
| **Fidelity** | Reported as separate counts, each with its denominator: **passed / compared** (`exact` + `rounded` + `rounding_edge` over all pairs actually compared), **failed / compared**, and, outside that ratio, **pending**, **excluded** and **stale** counts over mapped observations in the window. Pending, excluded or skewed rows never enter the fidelity ratio. |
| **Coverage** | % of the series list from [Q2](#12-open-questions) obtainable from the channel |
| **Release-day latency** | Time from 11:30 Canberra to first availability of the new period (polling log) |
| **Revision/vintage fidelity** | Does the channel serve revised history consistently with the others on the same day? |
| **Metadata quality** | Defects found (base period, units, decimals, ceased flags) |
| **Reliability** | Failure rate, truncations, timeouts, schema or URL breakages, `stale` events over the trial window |
| **Maintenance cost** | Code and config changes needed per month to keep it working |
| **Access & governance** | Key required? SLA? Terms? |

Output: one matrix per dataset (CPI, CPI_Q, LF, ANA_AGG, BOP, WPI, …) plus a recommended `primary / fallback / cross-check` assignment.

---

## 10. Milestones [P]

M0/M1 are done on `feat/phase1-pipeline`: C1 for `CPI`, `CPI_Q`, `LF`, `ANA_AGG` and `WPI`, with raw snapshots, offline regeneration, the revision store and manifests [V: `config/dataflows.yaml`, `src/absdataapi/`]. Phase 2 starts at M2.

| M | Scope | Exit criterion |
|---|---|---|
| **M2** | C2 ABS Excel for the headline tables (`640101`, `6401017`, `64010Appendix1a`, `5206001_Key_Aggregates`, optionally `62020001`); C6 workbook-link resolution; `series-map.yaml` seeded; `reconcile.py` with §6.2 states | Reconciliation report that reproduces the research's known results (e.g. `6401017` `A2325846C`: 313 quarters, 0 diffs) offline from recorded fixtures |
| **M3** | C5 RBA canaries (`CPI`, `CPI_Q`, `ANA_AGG`, `BOP` for `GOPITT`, `LF`, `WPI`); add `BOP` to C1 config; C6 release calendar; release-day runs | Latency measured on ≥ 2 real release days; `api_not_yet_updated` and staleness escalation observed live |
| **M4** | C3 discovery (Q8); C7 agent tasks A1–A3; fingerprint matcher over the Q2 series list | Agent precision measured on a labelled set |
| **M5** | C4 Indicator API (if key) | Indicator vs Data API parity + latency |
| **M6** | Decision matrix + replacement recommendation | Doc reviewed by TL |

---

## 11. Risks

- **Release-day behaviour is unobserved** [V gap: [reconciliation §9](../research/published-table-reconciliation.md#remaining-unverified-gaps)]. The `api_not_yet_updated` rule is a design inference until M3 runs on real release days.
- **Mapping effort scales with the series list.** The series list is derived from the ABS Excel tables the existing system uses (Q2), so its size is not yet known. The fingerprint matcher is the mitigation.
- **Excel layout drift** (sheet names, header rows). C2 parses the ABS time-series layout by its metadata rows (Series ID row and similar), not by fixed cell positions.
- **Beta API changes** (versions, codelists). Covered by C1's structural checks; the pipeline never auto-switches version (`structure.py`; AGENTS.md invariant 3) [V].
- **Single-quarter attribution** for `GOPITT` ([reconciliation §3 Discrepancy 1](../research/published-table-reconciliation.md#followed-discrepancy-1-2010-q4-terms-of-trade-960-vs-961-and-imprecise-rba-attribution)) [V]. Mitigated by the two-candidate rule (§5).

---

## 12. Open questions

| # | Question | Default if unanswered |
|---|---|---|
| Q1 | Is there an Indicator API key, or should one be requested now (~1 week)? | Stub C4, defer to M5 |
| Q2 | **Open.** Which series does the existing system use? There is no Excel inventory; derive the series list from the ABS Excel tables the existing system uses, starting from the headline tables in the research. | Start from the research headline tables (§10 M2) |
| Q4 | Does "manual scraping" mean the Excel downloads (C2) or HTML scraping (C6)? | As in §3 |
| Q5 | Agent channel: which model/API, and is calling an LLM from this pipeline acceptable (data governance)? | Claude API, metadata only |
| Q6 | Is the migration target known (e.g. RBA EDP)? Is a read-only query view over the Parquet store wanted later? | CSV/Parquet store only; no query engine |
| Q7 | Python only, or does any part need an R interface for economists? | Python; Parquet is readable from R |
| Q8 | Can C3 (`TSSearchServlet`) resolve a workbook URL and latest period, or only series metadata? Needs a probe recorded in the research notes. | Resolve workbook URLs from release-page HTML (C6), as the research does |
| Q9 | Which `.xlsx` reader may be added as a dependency for C2 (e.g. `openpyxl`), or should C2 read the OOXML with the standard library? | Decide at M2; no dependency added until then |

Q3 (where fetches run) is closed: live access works and the built pipeline has a live test (`tests/test_live.py`).

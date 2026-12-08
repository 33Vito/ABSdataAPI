# ABSdataAPI: `data-dict.yaml` & `data-diff` Design

> **Status:** Proposed design (`research/data-dictionary-design`, branched from `spec/multi-channel-ingestion` @ `58f250b`).
> **Blindness note:** Blind independent opinion — sibling branches (`research/data-dictionary-research`, `research/data-dictionary-prototype`) were not inspected.
> **Authoring metadata:** Drafted by Design Bot (`2026-12-09`) for Chief Bot item 81; not a verified API fact or production pipeline change. Decision note below added by Coding Bot (Claude Opus 5.5) for Chief Bot item 88 on `feat/data-dictionary`, 2026-12-09.
>
> **Decisions applied (Tony, 2026-12-09).** (1) A typed Parquet *view* sits beside the unchanged string Parquet: it is a separate file with `obs_value` itself as `decimal128(38, 12)` and real nulls, not an added `obs_value_num` column. The pipeline publishes it as `{stem}.typed.parquet` next to the string Parquet and lists it in the manifest; it is outside `content_hash`, and a failure to write it never blocks publication (follow-up decision, 2026-12-09: "Add it to published outputs"). A snapshot copies it as `data.typed.parquet`. (2) `data-dict.yaml` is seeded once per dataflow (`absdataapi seed`), curated by hand and committed at `config/data-dict/<dataflow>.yaml`; runs only check against it. (3) Validation and the data diff are monitor/report only: they never block or change publication status, and the diff is not wired into alerts. (4) `NO CHANGES` follows §1 item 2 below (RevisionStore replay/unchanged, never `content_hash`). Where the text below says otherwise, the decisions win; the implementation record is [`research/data-dictionary/prototype.md` §0](../../../research/data-dictionary/prototype.md#0-decided-behaviour-tony-2026-12-09).

---

## 1. Recommendation

Adopt `data-dict.yaml` (`v0.1.0`) as the **human + AI semantic consumption contract**—mechanically seeded from pinned SDMX DSDs and `config/dataflows.yaml`, then human-curated for grain, caveats, reusable metric/filter definitions, glossary, and open `todo`s—and wrap Hadley Wickham's `data-diff` inside a **three-band ABS Release & Refresh Diff Report** (Verdict & Action -> ABS Domain Summary -> Provenance-Filtered `data-diff` Cell Evidence) keyed on `(agency_id, dataflow_id, dataflow_version, series_key, time_period)`.

Three design choices make both tools fit ABS economic time series without duplicating operational config or drowning economists in noise:

1. **Keep operational pins and semantic meaning strictly separated.** `config/dataflows.yaml` and `config/lineage.yaml` stay the single source of truth for transport, SHA-256 structure pins, bounds, and lineage; `data-dict.yaml` describes only the *emitted datasets* for economists and downstream AI agents.
2. **Project out run-instance provenance only for `data-diff` display; gate `NO CHANGES` on `RevisionStore`.** `config/dataflows.yaml:660` excludes **only `run_id`** from `content_hash`, so `content_hash` still covers `fetched_at_utc`, `raw_record_seq`, and `raw_sha256` (`store.py:121-130`) and verifies deterministic offline regeneration (`pipeline.regenerate`). Live refreshes gate `NO CHANGES` on `RevisionStore.apply()` (`revisions.py:13-17,221-245`), which treats `raw_sha256` matching the latest stored row as a `replayed` snapshot and skips unchanged values across all 5 tracked metadata attributes. Projecting out `fetched_at_utc`, `raw_record_seq`, `raw_sha256`, and `run_id` before running `data-diff` keeps visual diffing clean without altering `content_hash` or `RevisionStore`.
3. **Add a typed curated Parquet view (Phase 2/3) rather than weakening Phase 1 string preservation.** Phase 1 writes every Parquet column as `pa.string()` and absent fields as `""` (`[checked: src/absdataapi/store.py:145-150 @ 58f250b]`). Keeping `obs_value` as `type: string` honors Phase 1 today; adding a typed `obs_value_num` (`Decimal128`) and Arrow `null` for absent optional attributes unlocks numeric ranges, histograms, and strict `enum` checks in `data-dict` and lossless numeric/retype diffing in `data-diff`.

---

## 2. Context: Look Before Designing

- **Who uses this:**
  1. **Tony (curator / technical lead):** reviews release-day refreshes, resolves ABS metadata/lineage `todo`s, and approves config or schema changes.
  2. **RBA economists (downstream consumers in R, Python, or SQL):** need a readable, trustworthy reference explaining table grain, base-period quirks, `OBS_STATUS=m` blanks, and reusable filters without reading Python source code.
  3. **AI agents (Phase 2 `C7` agent channel and analysis assistants):** read `data-dict.yaml` before querying or proposing mappings (`[checked: docs/spec/ingestion-pipeline.md#7-agentic-channel-scope]`) and inspect `data-diff` alongside code changes (`[checked: https://www.youtube.com/watch?v=KcjzCG9B2UY 09:11–14:10, upload date 2026-12-08, checked 2026-12-09]`).
- **What they must get done:**
  1. **"Write shit down"**—record table grain, codelist meanings, unit rules, base-period defects, and open questions in one portable plain-text/HTML artifact (`[checked: https://github.com/tidyverse/data-dict/blob/main/site/spec.md (v0.1.0), checked 2026-12-09]`).
  2. **"Monitor how shit changed"**—on every ABS release refresh, pipeline code/cleaning change, or Phase 2 cross-channel comparison, distinguish expected new periods, routine seasonal revisions, metadata-only edits, silent in-place rebases, and `404 NoRecordsFound` release delays without scanning raw CSV/Parquet files manually (`[checked: https://github.com/hadley/data-diff/blob/main/design.md, checked 2026-12-09]`).
- **What exists now:**
  - **Built Phase 1 C1 pipeline (`src/absdataapi/`):** polls 5 verified flows (`CPI 2.0.0`, `CPI_Q 1.0.0`, `LF 1.0.0`, `ANA_AGG 1.0.0`, `WPI 1.2.0`), checks pinned DSD/codelist hashes (`structure.py`), enforces completeness and base-type invariants (`invariants.py`), writes sorted CSV/Parquet with `pa.string()` columns (`store.py:34-54,145-150`), appends to `outputs/store/observations.csv` with `revision_kind` (`new`, `revision`, `metadata`, `metadata_baseline`) and `rebase_suspected` alerts (`revisions.py:209-287`), logs codelist label diffs to `labels.json`, and emits `manifest.json` (`pipeline.py:354-511`) `[checked: src/absdataapi/*.py @ 58f250b]`.
  - **Operational config & research base:** `config/dataflows.yaml` pins all 5 flows with probe evidence; `config/lineage.yaml` records non-spliced predecessor/successor links; `docs/spec/ingestion-pipeline.md` defines Phase 2 channels `C2`–`C7`, `config/series-map.yaml`, and release states (`api_not_yet_updated`, `excel_behind`, `rba_lag_exceeded`, `stale`) `[checked: config/dataflows.yaml, config/lineage.yaml, docs/spec/ingestion-pipeline.md @ 58f250b]`.
  - **Gap today:** There is no economist-facing data dictionary (`data-dict.yaml`) summarizing columns, codelist `values`, caveats, and glossary across outputs, and no semantic row/column/cell diff report bridging `manifest.json` + `RevisionStore` + `data-diff` for human release triage.

---

## 3. System Boundary & Single Source of Truth (DDD Bounded Contexts)

Per `AGENTS.md`:
- `AGENTS.md:26` (`[checked: AGENTS.md:26 @ 58f250b]`): *"When a probe changes a fact, record it in the relevant specialist note, reconcile it into abs-api-research.md, then update README and any consuming config before code relies on it. ... operational API values stay in the owning evidence and the README summary."*
- `AGENTS.md:38` (`[checked: AGENTS.md:38 @ 58f250b]`): *"Dataflow IDs, versions, keys, slices, schedule and timezone, request limits, published decimals, canaries, tolerances and the lineage file all live in `config/`."*

To respect that boundary while letting `data-dict.yaml` remain standalone and validator-clean, split responsibilities across four bounded contexts without duplicating `config/` tables inside `data-dict.yaml`:

| Artifact | Bounded Context | Owner | What Lives Here | Never Put Here |
| :--- | :--- | :--- | :--- | :--- |
| `config/dataflows.yaml` & `config/lineage.yaml` (+ Phase 2 `config/series-map.yaml`) | **Ingestion Control Plane** | Coding Bot / Research Bot (`[checked: AGENTS.md#roles-and-routing]`) | Agency/ID/version pins, DSD & codelist SHA-256 hashes, series bounds, cadence rules, base-invariant configs, canary tolerances, evidence locators | Economist prose tutorials, UI display hints, SQL/R/Python consumer metrics |
| `data-dict.yaml` (decided: `config/data-dict/<dataflow>.yaml`, seeded once then curated) | **Semantic Consumption Contract** | Design Bot + Curator (mechanical seed from code) | Emitted dataset schemas, table grain & population, codelist `enum` label maps, row-level `assert`s, reusable `definitions` (filters/metrics), `glossary`, unresolved `todo`s, and pointers back to `config/` | Transport limits, polling schedules, live API URLs/timeouts, copied `config/` bounds/lineage tables, or unverified guesses |
| `outputs/data/{stem}.manifest.json` & `outputs/store/observations.csv` | **Immutable Run Provenance & Revision Log** | Pipeline runtime (gitignored, `[checked: README.md#repository-layout]`) | Per-run HTTP snapshots, hashes, invariant pass/fail counts, append-only `revision_kind` history | Hand-edited notes or git-committed data |
| **ABS Release & Refresh Diff Report** (Markdown + HTML) | **Human Decision & Triage Surface** | Pipeline post-run reporter / `C7` agent triage (read-only) | Combined verdict (`manifest` + `RevisionStore` + `data-dict` + projected `data-diff`), Δ/% tables, actionable checklist | Mutated observation values or spliced breaks |

### Auto-Seeded vs Curator-Owned Regions in `data-dict.yaml`

Hadley notes that YAML is "human readable, somewhat human writable, and token efficient for agents," so the bulk should be generated programmatically or agentically, then refined by hand (`[checked: https://www.youtube.com/watch?v=KcjzCG9B2UY 16:57–17:45]`). For ABSdataAPI, separate ownership by field so re-seeding on a codelist/schema update never clobbers curator notes:

- **Auto-seeded from pinned DSD + `config/dataflows.yaml` + `data-dict draft`:** `tables[].name`, `source.parquet`, `columns[].name`, `type`, `constraints: [primary_key, required]`, codelist `enum.values` maps, `version.date`, `examples` / `range`.
- **Curator-owned (human + interview-driven AI):** top-level `description` / `details`, table grain & population prose, column caveats (`description` / `details` explaining e.g. the `BASE_PERIOD=25` vs `2024-04=100` anomaly), SQL/R/Python `assert`s, `definitions` (filters/metrics), `relationships` & `conflicts`, `glossary`, and resolving/deleting `todo` items.

---

## 4. Curator Workflow: How "Write Shit Down" Works in Practice

Following the upstream `create-data-dict` skill (`[checked: https://github.com/tidyverse/data-dict/blob/main/crates/data-dict-cli/skills/create-data-dict.md]`), an agent **must never guess a meaning to sound authoritative**. Every unresolved ABS quirk becomes an explicit `todo:` anchored on the exact table or column it concerns.

```mermaid
flowchart TD
    S["1. Seed Skeleton<br/>Read pinned DSD + config/dataflows.yaml<br/>Run data-dict draft &lt;parquet&gt;"] --> I["2. Interview &amp; Curate<br/>Agent reads ABS research notes &amp; manifests<br/>Emits todo: for unresolved defects &amp; units"]
    I --> T{"Tony / Curator<br/>answers todo?"}
    T -- "Resolved" --> U["Promote answer into<br/>description / details / assert / glossary<br/>Delete resolved todo"]
    T -- "Still open in ABS" --> K["Keep todo: on exact column<br/>data-dict reports S31 warning only"]
    U --> V["3. Validate (3 levels)<br/>validate-spec -&gt; validate-meta -&gt; validate-data"]
    K --> V
    V -- "Error (E)" --> B["Report only: record in snapshot meta.json<br/>Publication status unchanged; inspect diagnostic / report.html"]
    V -- "Pass (with S31/M03 warnings)" --> R["4. Render &amp; Share<br/>data-dict render-spec -&gt; HTML catalog<br/>Agents load read-data-dict before querying"]
    R --> E["5. Evolve on Release / Cleaning<br/>Three-way review: code + data-dict.yaml + data-diff"]
```

### Day-to-Day Operating Loop

1. **Bootstrap a new dataflow (once per flow):** Run a deterministic seed script (which reads `config/dataflows.yaml` + `tests/fixtures/` or `outputs/data/` Parquet) + `data-dict draft`. The seeder populates all SDMX dimensions, exact codelist `values` maps from the pinned DSD, and `primary_key`.
2. **Curator interview (5–10 minutes):** The agent reads the dataflow's research notes (`docs/research/abs-series-continuity.md`, `published-table-reconciliation.md`) and presents concrete yes/no options for anything still open—for example: *"For `CPI 2.0.0`, `18` monthly SA series equal `100` at `2024-04` while carrying `BASE_PERIOD=25`; should I mark `obs_value` usable only via `is_usable_for_base_comparison` and keep a `todo`?"*
3. **Three-level check (monitor/report only, decision 3):**
   - `validate-spec` runs in CI on every branch touching `data-dict.yaml` (no data needed).
   - `validate-meta` runs after Parquet write (cheap footer check; catches `M01` type drift or `M03` new undocumented columns from ABS schema updates).
   - `validate-data` runs before promoting curated datasets (checks `primary_key` uniqueness, `enum` membership, and row `assert`s; emits HTML report on failures).
4. **Three-way diff on every change:** Whenever a pipeline transformation, schema clean-up, or ABS release changes output data, Tony reviews **code diff + `data-dict.yaml` diff + `data-diff` report** together—Hadley's core workflow (`[checked: https://www.youtube.com/watch?v=KcjzCG9B2UY 09:11–11:55]`).

---

## 5. Designing `data-dict.yaml` for ABS Datasets

A complete, spec-valid 2-table example for `ABS:CPI(2.0.0)` is mocked at [`mock-cpi-monthly-data-dict.yaml`](mock-cpi-monthly-data-dict.yaml). Following the `config/` boundary above, it covers **only the two Phase 1 emitted schemas** plus prose, constraints, definitions, and `glossary`—with no third table restating operational bounds or lineage from `config/`:
- `cpi_monthly_observations` (exact 37-column Phase 1 schema from `store.row_columns`, `[checked: src/absdataapi/store.py:34-54 @ 58f250b]`)
- `cpi_revision_history` (exact 16-column append-only store schema from `revisions.store_columns`, `[checked: src/absdataapi/revisions.py:65-76 @ 58f250b]`)

Operational slice bounds, roles, base-invariant parameters, and lineage links remain in `config/dataflows.yaml` and `config/lineage.yaml` (linked from `details:`). Cross-table `relationships:` will be wired once Phase 2 emits `series_registry` and `recon_results` Parquet outputs (`[checked: docs/spec/ingestion-pipeline.md#42-supporting-records-p]`).

### 5 Concrete Compatibility Findings (`ABSdataAPI` vs `tidyverse/data-dict` v0.1.0)

| # | ABSdataAPI Reality (`[checked: src/absdataapi/ @ 58f250b]`) | `data-dict` v0.1.0 Spec Rule (`[checked: site/spec.md, dev-validation.md]`) | Design Adaptation (Proposed) |
|---|---|---|---|
| **1. All-string Parquet** | `write_parquet` writes every column as `pa.string()` so delivered strings stay exact (`store.py:145-150`). | `M01` fails if `data-dict` declares `number(quantity)` or `date` over a `Utf8` Parquet column. Only `string` / `enum` match `Utf8`. | In Phase 1, declare `obs_value` as `type: string` with real fixture `examples` and an open `todo`. For Phase 2/3 consumption, emit a **curated typed Parquet** (`obs_value_num: Decimal128`, `fetched_at_utc: Timestamp`) alongside `obs_value: string` so `data-dict` gets numeric `range` and histograms without losing raw strings. |
| **2. Empty strings `""` vs `null`** | Absent SDMX attributes (`obs_status`, `decimals`, `obs_comment`, `inferred_base_*`) and `OBS_STATUS=m` values are written as `""` (`store.py:57-105`), not Arrow `null`. | `enum` checks `D04` require every non-null value to appear in `values`; `""` fails `enum` unless `""` is listed as a bogus category or stored as `null`. Also `CL_DECIMALS(1.0.0)` in `CPI 2.0.0` has `0` codes (`[checked: tests/fixtures/cpi-structure.json]`), and `S24` forbids empty `enum` `values: []`. | Keep `obs_status` as `type: string` + SQL `assert: obs_status = '' OR obs_status IN ('m', 'r')` in Phase 1 (with `todo:` to write Arrow `null` for absent attributes), and keep `decimals` / `decimals_label` as `type: string` (or name-only) when a codelist is empty. |
| **3. Multi-unit long SDMX tables** | Long flows like `LF(1.0.0)` mix `PCT` (`UNIT_MULT=0`, rates) and `NUM` (`UNIT_MULT=3`, thousands) inside `obs_value` (`[checked: config/dataflows.yaml:363-391]`). | `units` is a single string per `number(quantity)` column; you cannot declare conditional units per row. | Leave `units` unset on heterogeneous `obs_value` columns, explain `(unit_measure, unit_mult)` resolution in `obs_value.description`, and expose named `definitions` filters (e.g. `is_unemployment_rate`, `is_employed_persons_thousands`). |
| **4. Strict YAML schema (CLI error `Q-1-18`)** | `config/dataflows.yaml` uses custom keys like `evidence:`, `verified_on:`, `codelist_version:`. | `data-dict` rejects unrecognized keys (CLI 0.0.3 error `Q-1-18`, observed 2026-12-09 with `data-dict validate-spec`). | Never add custom keys to `data-dict.yaml`. Put `evidence:` pointers, `verified_on` dates, and codelist versions cleanly inside Markdown `details:` blocks and link back to `config/dataflows.yaml`. |
| **5. Cross-row vs row-level checks** | `invariants.py` checks `fy_mean_100`, `cvm_reference_year` companion sums, SHA-256 DSD pins, and `>50%` bulk-shift rebases. | `data-dict` assertions (`D07`) are row-level SQL/R/Python expressions (`[checked: site/validate.md#assertions]`); `definitions` aggregates cannot be used in row `assert`s. | Split checks cleanly (table below): `data-dict` validates schema, keys, enums, non-null rules, and single-row invariants; `absdataapi` retains multi-row, cross-series, hash-pin, and release-cadence gates. |

### Where Each ABSdataAPI Invariant Lives

| ABSdataAPI Invariant (`[checked: AGENTS.md#ingestion-invariants]`) | Enforced by `absdataapi` (`src/`) | Enforced / Documented by `data-dict.yaml` |
|---|---|---|
| 1–2. Source to config & evidence pins | `config.py` (rejects missing `evidence` / `verified_on`) | `details:` links back to `config/dataflows.yaml` |
| 3. DSD & codelist SHA-256 structure checks | `structure.py` (quarantines silent drift) | `validate-meta` catches column add/drop/retype (`M01`–`M03`) |
| 4. Bounded versioned fetch | `fetch.py` (`startPeriod`/`endPeriod`, sha256) | `origin: src/absdataapi/pipeline.py` + `version.date` |
| 5. Versioned codelist resolution | `codelist.py` (keyed by `(id, version)`) | `enum.values` holds exact code -> label map; `validate-data` catches unmapped codes (`D04`) |
| 6. Completeness & `OBS_STATUS=m` | `invariants.py` (period bounds, no gaps, `404` unresolved) | Row-level `assert: obs_value != '' OR obs_status = 'm'` + `required` / `primary_key` |
| 6b. Base-type invariants | `invariants.py` (`fy_mean_100`, `cvm_reference_year`, `declared_base`) | Row `assert` for `declared_base` (`TSEST=10` at `2025-09`); `definitions` filter `is_usable_for_base_comparison` excludes `quarantined` rows |
| 7. Append-only revisions & rebase detection | `revisions.py` (5-col + `run_id` history, `rebase_suspected`) | `cpi_revision_history` table contract + `data-diff` release report |
| 8. Cross-channel reconciliation gate | Phase 2 `reconcile.py` (`A1`–`A9`, `B1`–`B6`) | Phase 2 `recon_results` table + `glossary` terms |

---

## 6. Designing the ABS Release & Refresh Diff Report ("Monitor How Shit Changed")

Mocked outputs:
- Plain-text / Markdown report (3 key scenarios): [`mock-release-diff-report.md`](mock-release-diff-report.md)
- Interactive 6-state HTML viewer mockup: [`mock-release-diff-report.html`](mock-release-diff-report.html)

### How `data-diff` Integrates with `pipeline.py` and `RevisionStore`

Raw `data-diff old.parquet new.parquet` has two failure modes on `ABSdataAPI` outputs if run naively:
1. **100% provenance churn on `data-diff`:** Every live run stamps new `fetched_at_utc`, `raw_sha256`, `raw_record_seq`, and `run_id` (`[checked: src/absdataapi/store.py:49-53,108-112 @ 58f250b]`). Because `regeneration.non_deterministic_fields` excludes **only `run_id`** (`[checked: config/dataflows.yaml:660 @ 58f250b]`), `content_hash` still covers `fetched_at_utc`, `raw_record_seq`, and `raw_sha256` (`[checked: src/absdataapi/store.py:121-130 @ 58f250b]`): `content_hash` proves deterministic **offline regeneration** (`pipeline.regenerate`), NOT live re-poll equality. For live runs, `RevisionStore.apply()` (`[checked: src/absdataapi/revisions.py:13-17,221-245 @ 58f250b]`) gates no-change detection using **`raw_sha256`** as the replay key (`replayed` when matching the latest stored row) and comparing `obs_value`, `obs_status`, and all 5 `tracked_metadata_attributes` (`UNIT_MEASURE`, `UNIT_MULT`, `DECIMALS`, `OBS_COMMENT`, `BASE_PERIOD`, `[checked: config/dataflows.yaml:653 @ 58f250b]`). Projecting out the 4 run-instance columns (`fetched_at_utc`, `raw_record_seq`, `raw_sha256`, `run_id`) before calling `data-diff` suppresses visual churn without changing `content_hash` or bypassing `RevisionStore`.
2. **False `table_regenerate()` on bulk rebases:** If `data-diff` is invoked without `--key` and a rebase changes `>50%` of cells (as in `ANA_AGG` CVM reference-year rolls), `data-diff` withholds row details (`[checked: https://github.com/hadley/data-diff/blob/main/demo/README.md lines 81-91]`). Passing an explicit `--key` disables `table_regenerate()` so every cell change stays traceable, while our ABS summary band collapses bulk shifts into one readable rebase card.

```mermaid
flowchart LR
    OLD["Previous Published Parquet<br/>+ manifest.json"] --> PROJ["Project out run-instance provenance<br/>(fetched_at_utc, raw_sha256, raw_record_seq, run_id)<br/>Keep tracked SDMX attrs"]
    NEW["Candidate Run Parquet<br/>+ manifest.json + RevisionStore"] --> PROJ
    PROJ --> DD["Run data-diff<br/>--key agency_id,dataflow_id,dataflow_version,series_key,time_period"]
    DD --> JOIN["Merge with<br/>1) manifest invariants &amp; alerts<br/>2) RevisionStore (Δ, %, rebase_suspected)<br/>3) data-dict validate-meta/data"]
    JOIN --> RPT["Render 3-Band ABS Diff Report<br/>Band 1: Verdict &amp; Action<br/>Band 2: ABS Domain Summary<br/>Band 3: Filtered data-diff Evidence"]
```

### Three-Band Report Structure

- **Band 1 — Verdict & Action Bar (5-second scan):** Status badge (`READY`, `READY — KNOWN DEFECT`, `NO CHANGES`, `UNRESOLVED`, `BLOCKED — QUARANTINED`, `RESTRICTED`), dataset title + exact `run_id` / commit SHA, counts (`+new`, `revised`, `metadata`, `quarantined`, `errors`), and a plain-language **What happened / What it means / What to do next** card.
- **Band 2 — ABS Domain Summary (collapsible cards):**
  1. **Structure & Version Pins:** Served versions vs pinned version, `CEASED` scan, DSD/codelist hash match, `data-dict validate-meta` status.
  2. **New Observations:** Added periods (grouped by series key and range, e.g., `2026-11`).
  3. **Value Revisions & In-Place Rebase Collapse:** Ordinary revisions shown with `old -> new`, `Δ`, `%`, and `obs_status` transition; if `rebase_suspected == true`, collapses historical shifts into one summary banner (`share revised`, `ratio`, `inferred CVM year` transition) instead of dumping hundreds of rows.
  4. **Metadata & Codelist Changes:** Changes to `tracked_metadata_attributes` (`unit_measure`, `unit_mult`, `decimals`, `obs_comment`, `base_period`) and `labels.json` diffs.
  5. **Standing vs New Invariant Defects:** Separates expected pre-acknowledged issues (e.g., `CPI 2.0.0` `B1` on `1.999902.20.50.M`, collapsed with `"unchanged since 2026-12-04"`) from **new** quarantines.
  6. **Phase 2 Cross-Channel Hook (placeholder):** Reserves a slot for `C1` vs `C2`/`C5` parity counts (`exact`, `rounded`, `rounding_edge`, `api_not_yet_updated`, `rba_lag_exceeded`).
- **Band 3 — Raw `data-diff` Evidence Layer (Hadley UI pattern):** Interactive `Schema` / `By Column` / `By Row` / `All Changed Cells` views with `old | new` and `changed only | all` toggles, provenance-churn visibility toggle, and exact `data-diff` CLI line-grammar trace (`[checked: https://github.com/hadley/data-diff/blob/main/ui-design.md]`).

### States & Ready-to-Use Non-Technical Copy Matrix

| State | Trigger Condition | Badge & Tone | Ready-to-Use UI Copy (What happened / Meaning / Next step) |
|---|---|---|---|
| **1. Happy path (Routine refresh)** | `status = published`, `0` new quarantines, new periods or small revisions | `READY` (green) | **What happened:** ABS published new periods (`+2` rows) and revised `3` prior values. **What it means:** Structure and base checks passed; safe for downstream use. **Next:** Proceed with analysis or publish snapshot. |
| **2. Happy path + standing known defect** | `status = published` except pre-logged `B1` (`CPI 2.0.0` 18 SA series) | `READY — 1 KNOWN DEFECT` (amber) | **What happened:** `2` new months arrived; `1` standing base-period label mismatch (`B1` on `1.999902.20.50.M`) remains unresolved by ABS. **What it means:** Index values are unaffected if you read `2024-04 = 100` from `inferred_base_*`, not `BASE_PERIOD=25`. **Next:** Safe for routine CPI tracking; do not splice on `BASE_PERIOD`. |
| **3. Empty (Replay / No changes)** | `RevisionStore.apply()` reports `new = 0`, `revised = 0`, `metadata_revised = 0`, `metadata_baseline = 0` (all rows `replayed` via matching `raw_sha256` or `unchanged` across `obs_value`, `obs_status`, and all 5 tracked metadata attributes) and `0` alerts (`content_hash` also matches on offline `regenerate` runs) | `NO CHANGES` (neutral) | **What happened:** Today's live re-poll returned identical raw bytes (`raw_sha256` matched) or identical values and tracked metadata (`RevisionStore` added `0` rows); run-instance provenance was projected out of `data-diff`. **What it means:** No new ABS release or revision has landed (`content_hash` excludes only `run_id` and verifies offline regeneration). **Next:** No action needed. |
| **4. Loading / Pending (Release day / Lag)** | `404 NoRecordsFound` on release day (`status = unresolved`) or Phase 2 `api_not_yet_updated` | `PENDING — UNRESOLVED` (blue/amber) | **What happened:** The ABS Data API returned `NoRecordsFound` for `2026-11` at `12:05 AEDT` (website embargo lifted at `11:30`, Beta API propagation lags). **What it means:** No data was lost or dropped; the API has not published this period yet. **Next:** Pipeline will retry on the polling schedule; do not treat as zero or missing series. |
| **5. Error / Quarantined (In-place rebase or hash drift)** | `rebase_suspected = true` (`ANA_AGG` CVM roll) or DSD/codelist SHA-256 mismatch (`QUARANTINED`) | `BLOCKED — QUARANTINED` (red) | **What happened:** Every historical quarter (`1959-Q3..2026-Q2`) shifted by `~1.023x` under unchanged `ANA_AGG(1.0.0)`, and the `FY 2023-24` CVM check failed while `FY 2024-25` matched (`2,788,754`). **What it means:** ABS rolled the annual chain-volume reference year in place; mixing old and new vintages will distort dollar levels. **Next:** Confirm ABS National Accounts release note, update `config/dataflows.yaml` (`base_invariant` + `verified_on`), update `data-dict.yaml` `details`, and re-run. |
| **6. Schema / Cleaning migration** | Column types change (`obs_value: Utf8 -> Decimal128`) or `"" -> null`, `0` numeric edits | `SCHEMA MIGRATED — 0 VALUE CHANGES` (teal) | **What happened:** Output Parquet upgraded `obs_value` from text to exact `Decimal128(18, 8)` and normalized empty strings to `null`. **What it means:** All `72` observations compare numerically identical to the prior snapshot (`0` value changes); `data-dict` numeric ranges are now active. **Next:** Review code + `data-dict.yaml` + `data-diff` diffs together and approve migration. |
| **7. No permission / Restricted** | Indicator API (`C4`) key absent (`Q1`) or column marked `display: restricted` (embargo / pre-release) | `RESTRICTED / NO ACCESS` (purple/grey) | **What happened:** This extract requires an Indicator API key (not configured) or includes embargoed columns marked `display: restricted`. **What it means:** Restricted values are masked (`•••••`) in reports, summaries, and `data-dict` examples. **Next:** Request/configure the environment key or exclude restricted columns from non-cleared outputs. |
| **8. Mobile (`<= 768px`) & Light/Dark themes** | Responsive viewport & `prefers-color-scheme` + manual toggle | Adaptive layout | **Desktop:** sticky 2-column summary + pinned-key horizontal diff tables. **Mobile:** stacked verdict/summary cards + horizontally scrollable evidence tables with sticky `series_key` + `time_period` badges. **Light & Dark:** semantic status colors keep >= 4.5:1 contrast in both palettes. |

---

## 7. Checked & Assumptions

### Checked (with tool-verified locators)
- `[checked: https://www.youtube.com/watch?v=KcjzCG9B2UY (posit::conf 2026, upload date 2026-12-08, transcript extracted via yt-dlp on 2026-12-09)]` — Hadley Wickham's motivation ("write shit down & look at how shit changed"), YAML + agent interview workflow, SQL/R/Python expressions, three-way review (code + metadata + data), and Rust standalone architecture.
- `[checked: https://github.com/tidyverse/data-dict/blob/main/site/spec.md & site/dev-validation.md & crates/data-dict-cli/skills/{create,read}-data-dict.md (checked 2026-12-09)]` — `data-dict.yaml` v0.1.0 allowed keys, `$version`, `enum` string rules (`S24`), `conflicts` (`S05`), `todo` (`S31`), single-table `S16`, `display: restricted`, and `S01`–`S62` / `M01`–`M05` / `D01`–`D09`.
- `[checked: https://github.com/hadley/data-diff/blob/main/{README.md,design.md,ui-design.md,demo/README.md} (checked 2026-12-09)]` — CLI line grammar (`table_key`, `col_edit`, `row_add`, `row_edit`, `row_fanout`, `table_regenerate`), `--key`, `--hint`, cross-type comparison matrix (`Utf8 <-> Decimal128`), and 4-view UI design (`Schema`, `Columns`, `Rows`, `Cells`).
- `[checked: AGENTS.md:26,38 @ 58f250b]` — verbatim rules keeping operational API values in owning evidence/README and operational config (`dataflow IDs, versions, keys, slices, ... and the lineage file`) in `config/`.
- `[checked: src/absdataapi/store.py:24-150 @ 58f250b]` — exact `row_columns()` (37 columns for `CPI 2.0.0`), `content_hash()` (lines `121-130`), `pa.string()` Parquet schema, `""` for absent attributes.
- `[checked: src/absdataapi/revisions.py:13-17,47-287 @ 58f250b]` — 16-column `store_columns()`, `raw_sha256` replay detection and `tracked_metadata_attributes` unchanged check (`lines 221-245`), `revision_kind` values, `rebase_suspected` detection on `>50%` value revisions.
- `[checked: src/absdataapi/invariants.py:101-546 @ 58f250b]` — `check_completeness()`, `staleness_alert()`, `check_base()`, `publication_gate()`.
- `[checked: src/absdataapi/pipeline.py:206-512 @ 58f250b]` — `process_snapshot()`, `regenerate()`, `manifest.json` keys, `labels.json` tracking.
- `[checked: config/dataflows.yaml:1-660, config/lineage.yaml:1-43, tests/fixtures/cpi-structure.json, tests/fixtures/cpi-data-{original,sa}.csv @ 58f250b]` — verified `CPI(2.0.0)` codelist labels, `CL_DECIMALS(1.0.0)` empty code list, `ANA_AGG` FY `2024-25` sum `2,788,754`, `LF` `4.86483265` example, `revision_store.tracked_metadata_attributes` (`line 653`), and `regeneration.non_deterministic_fields: ["run_id"]` (`line 660`).
- `[checked: docs/research/abs-series-continuity.md:140-260, docs/research/published-table-reconciliation.md:200-278, docs/spec/ingestion-pipeline.md:1-396 @ 58f250b]` — `B1` (`18` SA series `2024-04=100` vs `BASE_PERIOD=25`), `F8` (`ANA_AGG` FY `2023-24` `2,680,025`), Phase 2 states and `C7` metadata-only scope.

### Assumptions (with how to test each)

| Assumption | How to Test |
|---|---|
| Upstream `data-dict` Rust binary (`v0.1.0`) accepts `mock-cpi-monthly-data-dict.yaml` with `0` errors and expected `S31` (`todo`) warnings only. | Install `data-dict` (`pip install data-dict` or Cargo build once available; not installed in this session) and run `data-dict validate-spec docs/research/data-dictionary/mock-cpi-monthly-data-dict.yaml`. |
| `data-diff` accepts a 5-column compound `--key agency_id,dataflow_id,dataflow_version,series_key,time_period` (plus a projected view excluding `fetched_at_utc,raw_sha256,raw_record_seq,run_id`) within its budget defaults. | Install `data-diff`, generate two `outputs/data/*.parquet` runs, strip the 4 provenance columns into temp Parquet files, and run `data-diff --key ... old.parquet new.parquet`. |
| Phase 2/3 can emit a typed Parquet view (`obs_value_num: Decimal128`, `null` for absent attributes) alongside or projected from Phase 1's all-string CSV/Parquet without breaking `content_hash`. | Prototype in a branch: confirm `content_hash` still reads raw string rows and `data-dict validate-data` passes against the typed Parquet view. |
| One `data-dict.yaml` per dataflow (`cpi-monthly`, `cpi-quarterly`, `lf-monthly`, `ana-agg-quarterly`, `wpi-quarterly`) is easier to maintain than one 180-column monolithic file covering all 5 dataflows. | Compare navigation & diff readability in `data-dict render-spec` with 1 flow vs 2 flows combined; confirm with Tony. |

---

## 8. Why (3 lines max)

ABS data defects—like `CPI(2.0.0)`'s silent `2024-04=100` vs `BASE_PERIOD=25` mismatch and `ANA_AGG(1.0.0)`'s in-place annual CVM rolls—break blind automation while remaining invisible in raw Parquet diffs.
Pairing `data-dict.yaml` (plain-text human/AI contract with living `todo`s) with a provenance-filtered, invariant-aware `data-diff` report turns each release into a fast, auditable three-way review.
Keeping operational pins in `config/` and semantic contracts in `data-dict.yaml` avoids duplicating facts while making every output immediately legible to economists and AI agents.

---

## 9. Open Questions for Tony

Status 2026-12-09: Q1 decided (one file per dataflow at `config/data-dict/<dataflow>.yaml`; the committed files describe the observations table only). Q2 decided (separate typed view file, see the decision note at the top). Q3 partly decided (seeded once, then curated by hand; who curates which fields is not yet stated). Q4 open; the prototype writes a Markdown report per snapshot only.

1. **Dictionary granularity & file path (recommended: one file per dataflow under `config/dicts/<flow>.data-dict.yaml`):** A 2-table dictionary per flow (emitted observations + revision history, linking to `config/` for operational bounds/lineage) stays concise and renders cleanly; a single repo-wide file merges all 5+ flows' differing DSD columns. Which layout do you prefer?
2. **Typed Parquet output for `data-dict` + `data-diff` (recommended: add typed curated Parquet or `obs_value_num: Decimal128` + Arrow `null` for Phase 2/3, keeping `obs_value` as verbatim string):** Phase 1's all-`pa.string()` Parquet with `""` blanks forces `data-dict` to treat numbers as strings and weakens `data-diff` numeric/null diffs. Should Phase 2 write typed Parquet columns alongside `obs_value`?
3. **Who owns `data-dict.yaml` edits vs `config/dataflows.yaml`? (recommended: auto-seed mechanical fields from `config/`, human/Design Bot curates prose/`definitions`/`glossary`):** Keeps operational API values and bounds in `config/` (`AGENTS.md:26,38`) so pins never drift or duplicate. Agree?
4. **Release Diff Report delivery channel (recommended: Markdown summary in run outputs + self-contained HTML artifact on demand / when `status != published` or revisions > 0):** Plain Markdown fits terminal/Slack/PRs; interactive HTML handles multi-series exploration (`mock-release-diff-report.html`). Which default format do you want after each release poll?

---

## 10. Handoff

- `need:` @Coding Bot — review the self-contained UI prototype `docs/research/data-dictionary/mock-release-diff-report.html` (and JS/CSS behavior in a real browser) once committed; done means commit-bound `PASS` or `blocks`.
- `review: yes` — check (1) `mock-cpi-monthly-data-dict.yaml` conformance to `tidyverse/data-dict` v0.1.0 and `src/absdataapi/store.py` / `revisions.py` schemas, (2) whether suppressing the 4 run-instance provenance columns while retaining tracked SDMX attributes matches `RevisionStore` semantics, and (3) single-source-of-truth boundaries between `config/dataflows.yaml` and `data-dict.yaml`.

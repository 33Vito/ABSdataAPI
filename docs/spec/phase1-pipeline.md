# Phase 1 pipeline (C1): architecture

> **Draft for Tony to read, revised 2026-12-10 after three reviews. Not a merge candidate.**
>
> **What this describes.** The pipeline code at commit `53767aa`, the tip of `feat/phase1-pipeline` (2026-12-04 22:50 +1030). That code is **not on `main` yet**.
>
> **How to read the references.**
> - `src/`, `config/` and `tests/` references are `path:line` at `53767aa`. A bare `name.py` means `src/absdataapi/name.py`.
> - `AGENTS.md` and research-note references are to `main` at `c016408`.
>
> **Scope.** C1 only, the ABS Data API pipeline. The multi-channel design (C2-C7) is a different document: `docs/spec/phase2-pipeline.md` v0.2 on `spec/multi-channel-ingestion`.

## 1. What it is

**Why it exists.** ABSdataAPI is a proof of concept that ingests ABS data for RBA economists. It makes bounded pulls from the ABS Data API, resolves codes to official labels, and writes CSV and Parquet with provenance (`AGENTS.md:7`). The owner's end goal is to replace an existing system that reads ABS's Excel publications (`docs/spec/phase2-pipeline.md:14` on `spec/multi-channel-ingestion`). Phase 1 is the API side of that comparison.

**How it is run.** The command is `python -m absdataapi` with one of three subcommands (`__main__.py:22-32`):
- `run --dataflow <name>`: a live, bounded run for one configured dataflow.
- `regenerate --dataflow <name> --run-id <id>`: rebuilds a past run from its raw snapshot, with the network disabled.
- `migrate-store`: moves a revision store written under an older header aside, byte for byte (see §5, invariant 7). It can itself refuse with exit 5 (`__main__.py:36-42`).

**First run.** From a `53767aa` checkout, with network access and no API key: `uv run python -m absdataapi run --dataflow cpi-monthly`. It writes under `outputs/` (§2.1) and prints `run_id`, `status`, the manifest path and `content_hash` (`__main__.py:57-60`).

**What it fetches** (`config/dataflows.yaml:78-636`):

| Config name | Dataflow (version) | Freq | Series keys | Base mode |
| :--- | :--- | :--- | :--- | :--- |
| `cpi-monthly` | `ABS:CPI(2.0.0)` | M | `1.10001.10.50.M`, `1.999902.20.50.M` | `declared_base` (2025-09) |
| `cpi-quarterly` | `ABS:CPI_Q(1.0.0)` | Q | `1.999902.20.50.Q`, `1.999901.20.50.Q` | `fy_mean_100` |
| `lf-monthly` | `ABS:LF(1.0.0)` | M | `M13.3.1599.20.AUS.M`, `M13.3.1599.10.AUS.M`, `M3.3.1599.20.AUS.M` | `non_index` |
| `ana-agg-quarterly` | `ABS:ANA_AGG(1.0.0)` | Q | `M1.GPM.20.AUS.Q`, `M1.GPM.10.AUS.Q`, `M3.GPM.10.AUS.Q` | `cvm_reference_year` |
| `wpi-quarterly` | `ABS:WPI(1.2.0)` | Q | `1.THRPEB.7.TOT.10.AUS.Q`, `1.THRPEB.7.TOT.20.AUS.Q` | `fy_mean_100` |

The configured series, with the config's own descriptions (`config/dataflows.yaml:142`, `149`, `261`, `268`, `373`, `380`, `387`, `476`, `483`, `490`, `593`, `600`):
- `1.10001.10.50.M`: Index numbers, All groups CPI, Original, Australia, Monthly.
- `1.999902.20.50.M`: Index numbers, Trimmed Mean, Seasonally Adjusted, Australia, Monthly.
- `1.999902.20.50.Q`: Index Numbers, Trimmed Mean, Seasonally Adjusted, Weighted average of eight capital cities, Quarterly.
- `1.999901.20.50.Q`: Index Numbers, All groups CPI, Seasonally Adjusted, Weighted average of eight capital cities, Quarterly.
- `M13.3.1599.20.AUS.M`: Unemployment rate, Persons, Total (age), Seasonally Adjusted, Australia, Monthly.
- `M13.3.1599.10.AUS.M`: Unemployment rate, Persons, Total (age), Original, Australia, Monthly.
- `M3.3.1599.20.AUS.M`: Employed persons, Persons, Total (age), Seasonally Adjusted, Australia, Monthly (thousands).
- `M1.GPM.20.AUS.Q`: Chain volume measures, Gross domestic product, Seasonally Adjusted, Australia, Quarterly (AUD millions).
- `M1.GPM.10.AUS.Q`: Chain volume measures, Gross domestic product, Original, Australia, Quarterly (AUD millions).
- `M3.GPM.10.AUS.Q`: Current prices, Gross domestic product, Original, Australia, Quarterly (AUD millions); companion for the CVM reference-year check.
- `1.THRPEB.7.TOT.10.AUS.Q`: Quarterly Index, Total hourly rates of pay excluding bonuses, Private and Public, All Industries, Original, Australia, Quarterly.
- `1.THRPEB.7.TOT.20.AUS.Q`: the same, Seasonally Adjusted.

ABS terms used here (dataflow, DSD, codelist, `TSEST`, `M1`/`M3` and others) are defined in §8. The base modes are explained in §4.2 and §5, invariant 8.

## 2. How a run works

### 2.1 Data flow

`run_live` (`pipeline.py:559-582`) fetches and then calls `process_snapshot`. `regenerate` (`pipeline.py:628-663`) calls the same `process_snapshot` on an existing raw snapshot. All checking and writing code is therefore shared between a live run and a rebuild.

```
config/dataflows.yaml + config/lineage.yaml
        │  load_config: evidence + verified_on required, key arity, bounds
        ▼
run_live(flow)                                          [one dataflow per run]
        │  revision store schema check: refuse (exit 5) before any network call
        ▼
GET dataflow versions ─┐
GET DSD + codelists  ──┴─► raw/<run_id>/NNN-*.json + index.json (URL, UTC, sha256)
        │
        ▼
check_structure: versions, CEASED, DSD ref, dims, attrs, object sha256 vs pin
        │ fail ──────────────────────────────────────► no data request; run quarantined
        ▼
per series: GET data/<agency>,<id>,<version>/<key>?startPeriod&endPeriod
        │  gateway limit → split window and refetch halves
        ▼
raw/<run_id>/NNN-data.csv + index.json
        │
        ▼
process_snapshot (same code for live and regenerate)
        │  re-read structure from snapshot
        │  per series: check_completeness → check_base → staleness alert → build rows
        │              (codes + *_label from DSD-pinned codelists; lineage label/warn)
        ▼
publication gate ──► quarantined | unresolved ──► manifest only
        │ published
        ▼
data/<stem>.csv + data/<stem>.parquet + content_hash
        │  live only: append to store/observations.csv, merge store/labels.json
        ▼
data/<stem>.manifest.json
```

**Output paths.** Everything goes under `outputs/`, which is gitignored:
- `raw/<run_id>/`: the raw snapshot.
- `data/<stem>.{csv,parquet,manifest.json}`.
- `store/observations.csv` and `store/labels.json`.
- `regen/<run_id>/`: rebuilds.

`<stem>` is `agency-id-version-frequency-run_id`, lower-cased, with `_` replaced by `-` (`pipeline.py:88-90`).

**Regeneration.** It replaces `socket.connect`, `create_connection` and `getaddrinfo` with functions that raise (`pipeline.py:93-107`), reruns `process_snapshot`, and compares three hashes with the live manifest:
- the raw index sha256;
- the config sha256;
- the content hash.

Once the rebuild reaches the comparison, exit 4 means the index sha256, the config sha256 or the content hash differs (`__main__.py:78-89`). It also occurs whenever the live run did not publish or its manifest is missing (`pipeline.py:618-621`, `640-641`, `660`), so regenerating a quarantined or unresolved run always exits 4. A modified or unreadable raw body stops the rebuild inside `process_snapshot` before any comparison or manifest (exit 1, `fetch.py:218-219`; `pipeline.py:227`, `645-656`); the empty `regen/<run_id>/` directory can remain. It never reads or writes the revision store (`pipeline.py:350-352`).

### 2.2 Stages and modules

| Stage | What it does | Where |
| :--- | :--- | :--- |
| Config load | Parses and validates both YAML files and hashes `dataflows.yaml`. Invalid config stops the run before any fetch. | `config.py:610-692` |
| Structure check | Fetches the version list and the DSD with its codelists, then compares them with the pin. A failure blocks the data fetch. | `fetch.py:297-300`, `structure.py:267-336`, `pipeline.py:147-172` |
| Fetch | One bounded, versioned request per series, with gateway limits and splitting. Every attempt is kept with its sha256. | `fetch.py:55-77`, `113-153`, `251-323` |
| Codelist resolution | Looks up each code's label in the codelists the DSD references, by exact version. | `codelist.py:33-76`, `store.py:57-114` |
| Completeness and base | Per series: coverage, parse, keys, bounds, duplicates, missing values, the reference-base check, staleness. | `invariants.py:101-207`, `251-541` |
| Publication gate | Decides `published`, `unresolved` or `quarantined`. | `invariants.py:544-546`, `pipeline.py:312-324` |
| Write and store | Published runs only: CSV and Parquet, content hash, then (live only) the revision store and the label log. | `pipeline.py:332-395` |
| Manifest | Written last, for every run whose `process_snapshot` completes. | `pipeline.py:398-510` |

## 3. Outcomes and what to do with them

### 3.1 Two different "quarantined"

The word appears at two levels. They mean different things:

- **Run-level `status = quarantined`** (exit 2). The run wrote **no CSV or Parquet file**. Only the manifest exists, and it says why.
- **Row-level `base_period_status = quarantined`.** The run **published** (exit 0). Some rows carry a base period that the data contradict. This comes only from a finding classified under taxonomy class B1 (`published-table-reconciliation.md:272`). On a non-asserted (not Original) series, an off-base 100 triggers a B1 flag; on an asserted series, missing the declared base is an unclassified, blocking finding (`invariants.py:490-527`). A B1 finding alone permits publication. The confirmed defect affects 18 monthly CPI SA series anchored at their April 2024 start, including the configured trimmed mean (`abs-series-continuity.md:139`). An isolated crossing requires investigation: three other SA series equal 100 in a single wrong month (`abs-series-continuity.md:149`; `published-table-reconciliation.md:750-754`). Every other base-check failure blocks the whole run instead (see §5, invariant 8).

### 3.2 What a consumer does

| Outcome | Exit | Files | Action |
| :--- | :--- | :--- | :--- |
| Run `published` | 0 | CSV, Parquet, manifest | Use the files. Check `alerts` in the manifest. |
| Run `unresolved` | 3 | manifest only | ABS returned `NoRecordsFound` for a slice. Check `series[].issues` first: within one series, `unresolved` overrides a quarantined slice and skips the gap check (`invariants.py:80-83`, `145`, `203`). Then rerun later; treat availability as unknown. The note's release-day steps are in §5, invariant 6. On or just after a scheduled release, this is a release-window retry. Outside a release window, a `NoRecordsFound` points first at a configured bound or key rather than at a late release; check those, but the cause is not established. Until a rerun publishes, the latest earlier `published` run for the same dataflow is still the usable output: its files stay in `data/` (nothing in `src/` deletes them), and its manifest's `generated_at_utc` and the series' latest period show how current it is. |
| Run `quarantined` | 2 | manifest only | Read `structure.check.quarantine`, `series[].issues` and `invariants.8_reconciliation_gate.blocking`. This run wrote no data files and did not touch the revision store (`pipeline.py:332`, `353`). For a structure quarantine, read `structure.check.quarantine`; `series` is empty (`pipeline.py:244`). A structure change needs a human decision and a pin or config change; a transport error or a limit hit can be retried; a blocking finding needs investigation. As for exit 3, the latest earlier `published` run stays the usable output. |
| Regeneration mismatch | 4 | rebuild in `regen/` | The index sha256, the config sha256 or the content hash differs, or the live run did not publish or has no manifest (§2.1). For a published live run, the raw snapshot, the config or the code output changed; investigate before trusting either. |
| Store schema refused | 5 | none | Run `migrate-store`, then rerun. `migrate-store` itself can also exit 5 (`__main__.py:36-42`). |
| Uncaught error | 1 | no manifest; raw files may remain | An unknown dataflow name, a config error, a refused request, or a raw body that is unreadable or whose sha256 does not match `index.json`. A live run can stop after its raw files are written (`pipeline.py:571-573`, `227`). Read the traceback (§4.3). |
| Alert in a published run | 0 | as published | Not blocking. A new ABS version, a staleness lag or `rebase_suspected` (a bulk shift of many stored periods at a near-constant ratio) needs a human decision; the data are kept as delivered. |
| Row `base_period_status = quarantined` | 0 | as published | Do not read `base_period` / `base_period_label` as the series' base. Read `base_period_note`. For `1.999902.20.50.M` the data equal 100 at 2024-04, not at the labelled Sep 2025 (`abs-series-continuity.md` §5 item 8, line 202). `base_period_note` is a warning, not a conversion factor. `obs_value` is still good for within-series growth rates taken from one consistent vintage, where the series' own scale cancels. A level comparison with another series needs a common base period that the reader picks and documents, and a compatible concept and adjustment. |
| Row `declared_only` | 0 | as published | The API's base label is uncontradicted but unconfirmed. Use it with that caveat. |
| Row `base_period_status = not_stated` | 0 | as published | The API states no base. For `fy_mean_100` and `cvm_reference_year` series, read `inferred_base_period` and `inferred_base_check`. They are filled only on the asserted keys, and `inferred_base_period` only when the check passes (`invariants.py:327-371`). |
| Row `obs_status = m` | 0 | as published | `obs_value` is intentionally empty ("not recorded"). Treat it as missing, never as zero (`invariants.py:182-184`). |

The exit codes are set at `__main__.py:14`, `54-56` and `87-89`.

**When a `cpi-monthly` run publishes with the committed config, the rows of its Seasonally Adjusted (SA) trimmed mean `1.999902.20.50.M` carry `base_period_status = quarantined`,** provided ABS delivers a base code for them. If no base code is delivered, `check_base` returns `not_stated` before the mislabel check (`invariants.py:455-458`). This row-level classification does not override the run-level publication checks: if any of them fails, the run is quarantined and writes no rows (`pipeline.py:317`). The key is listed in `known_mislabelled` (`config/dataflows.yaml:176-178`), and its values equal 100 at 2024-04. `tests/test_base_and_reconciliation.py:117-124` asserts the manifest's per-series status. For the same reason, `declared_only` never appears with the committed config. It appears only with a modified fixture (`tests/test_base_and_reconciliation.py:58`).

### 3.3 Worked example: `cpi-monthly`

This is an **offline fixture run, not a live run.** It used the test transport, with bounds narrowed to the fixtures' 2024-04..2025-10 (`tests/conftest.py:25`, `48-56`), and was run on 2026-12-10 at `53767aa`. The output:

```
status published   run_id 20261210t045205z-945c33
raw/20261210t045205z-945c33/{001-versions.json, 002-structure.json, 003-data.csv, 004-data.csv, index.json}
data/abs-cpi-2.0.0-m-20261210t045205z-945c33.{csv, parquet, manifest.json}   (38 rows)
store/observations.csv, store/labels.json
series 1.10001.10.50.M   19 expected / 19 actual   base_period_status=verified
series 1.999902.20.50.M  19 expected / 19 actual   base_period_status=quarantined
  finding: equals 100 at non-declared period(s) ['2024-04'] while base code 25 declares 2025-09  (B1, not blocking)

one row (1.10001.10.50.M, 2025-09):
agency_id=ABS dataflow_id=CPI dataflow_version=2.0.0 dataflow_name=Consumer Price Index (CPI)
series_key=1.10001.10.50.M measure=1 measure_label=Index numbers index=10001 index_label=All groups CPI
tsest=10 tsest_label=Original region=50 region_label=Australia freq=M freq_label=Monthly
time_period=2025-09 obs_value=100 unit_measure=IN unit_measure_label=Index Numbers
obs_status= obs_status_label= decimals= decimals_label= obs_comment=
base_period=25 base_period_label=Sep 2025 = 100.0
base_period_status=verified base_period_note=equals 100 at declared base 2025-09
inferred_base_period= inferred_base_method= inferred_base_check= vintage=unknown
lineage_relation=break from ABS:CPI_M(1.2.0) 1.10001.10.50.M
fetched_at_utc=2026-12-10T04:52:05.669148Z raw_record_seq=3
raw_sha256=2d8238e9…2425 run_id=20261210t045205z-945c33
```

## 4. Output contract as built

### 4.1 Columns, in order

`row_columns` builds the columns from the pinned DSD (`store.py:34-54`):

1. `agency_id`, `dataflow_id`, `dataflow_version`, `dataflow_name`, `series_key`.
2. For each DSD dimension, in DSD order: `<dim>` (the code) and `<dim>_label`.
3. `time_period`, then `obs_value` as the delivered string.
4. For each DSD attribute: `<attr>`, plus `<attr>_label` if the attribute is coded. An empty `base_period` is labelled `not stated in API` (`store.py:99`). The attribute columns differ by dataflow: `base_period`/`base_period_label` only for CPI and WPI; `decimals` not for ANA_AGG or WPI; `unit_mult` only for LF and ANA_AGG (`store.py:39-42`; `config/dataflows.yaml:104`, `555`). For CPI_Q, LF and ANA_AGG the "not stated in API" text appears only in `base_period_note` (`invariants.py:279`, `330`).
5. `base_period_status`, `base_period_note`.
6. `inferred_base_period`, `inferred_base_method`, `inferred_base_check`. These are on every dataflow, and empty where no check applies (`store.py:25-27`).
7. `vintage` (always `unknown`, `store.py:106`), `lineage_relation`.
8. `fetched_at_utc`, `raw_record_seq`, `raw_sha256`, `run_id`. Together they tie each row to the exact raw body it came from.

Other properties of the output files:
- Rows are sorted by `(series_key, time_period)`.
- **Parquet is all strings** (`store.py:145-149`). There is no typed view.
- No `derived_` column exists yet (`pipeline.py:497`).

**Reading the outputs.**
- `data/<stem>.*` is one run's snapshot: one row per series and period, as delivered in that run.
- `store/observations.csv` is the append-only store across live runs. It can hold several rows for one identity and period (`new`, then `revision`, `metadata` or `metadata_baseline` rows, each with its fetch time); the latest row is the current value (`revisions.py:1-36`, `200-256`).
- `store/labels.json` holds the last-seen label for each code, keyed by codelist and version, merged across dataflows (`pipeline.py:373-395`). Label changes are in the manifest's `label_changes`.
- Parquet stores every column as a string. To compute, parse populated `obs_value` strings into a numeric column, and keep explicitly missing blanks (`obs_status = m`) as missing, never zero.
- `content_hash` is a sha256 over the sorted rows, excluding `run_id`, the only non-deterministic field configured (`store.py:121-130`, `config/dataflows.yaml:660`).

### 4.2 `base_period_status`

The contract is at `AGENTS.md:49`; the values are set in `invariants.py:297-541`.

| Value | When |
| :--- | :--- |
| `verified` | `declared_base` mode, an asserted (Original) series, and the value equals 100 at the declared base period. |
| `declared_only` | `declared_base` mode, a non-asserted series. The API states a base, no contradiction check fails, and the adjustment does not allow confirming it. Not produced by the committed config (§3.2). |
| `quarantined` | `declared_base` mode, a non-asserted series, and the series carries a B1 flag: 100 at another period, or the key is recorded as mislabelled. A B1 finding alone does not block, so the run can still publish (`invariants.py:490-527`). |
| `not_stated` | The API states no base: modes `non_index`, `fy_mean_100` and `cvm_reference_year`, or no code delivered. An inferred base goes only in `inferred_base_*`. |

`check_base` can also return `quarantined` with an *unclassified* finding, such as more than one base code, a code that differs from config, or an Original series off its declared base. Those block the run (§5, invariant 8), so no row ever carries them.

### 4.3 Manifest

The manifest is built at `pipeline.py:398-509`. It is written for **every run whose `process_snapshot` completes**. A run stops without one in these cases:
- a store-schema refusal before any fetch (`pipeline.py:569`, exit 5);
- a `RequestError` from the request builder, which the CLI does not catch (`fetch.py:55-77`; `__main__.py:45-56` catches only `StoreSchemaError`);
- a config error at load (`__main__.py:35`);
- an unknown `--dataflow` name: `ConfigError` from `config.py:249-253`, called at `pipeline.py:567`;
- a raw body whose sha256 does not match `index.json`: `ValueError` from `fetch.py:218-219`, which `_structure` does not catch (`pipeline.py:129`, `138`). It is raised inside `process_snapshot` (`pipeline.py:227`), after a live run has written its raw files (`pipeline.py:571-573`).

Every case except the store-schema refusal ends in a Python traceback with exit 1 (§3.2).

| Field | Content |
| :--- | :--- |
| `manifest_version`, `run_id`, `mode`, `source_run_id`, `generated_at_utc`, `status` | Identification. `mode` is `live` or `regenerate`. |
| `dataset_title`, `dataflow` | Official name, `[agency:id(version)]` and scope (`manifest.py:32-33`), null when the DSD could not be read (`pipeline.py:405`); the dataflow's evidence and `verified_on`. |
| `code_commit`, `config_sha256` | Producing commit and whether the tree was dirty (`manifest.py:14-29`); hash of `dataflows.yaml`. |
| `schedule` | Timezone, poll start, local start time, whether the run started at or after the poll start. |
| `response_formats`, `requests` | Every HTTP attempt: URL, UTC time, outcome, HTTP status, bytes, sha256, raw path, bounds (`manifest.py:61-80`). |
| `raw_snapshot` | Raw directory, `index.json` and its sha256. |
| `structure` | Check result, served vs pinned hashes, served versions, DSD reference, codelists with versions. |
| `expected_coverage` | Basis and evidence. |
| `series` | Per series: status, issues, expected, actual, populated and missing rows, gaps, base status and note, inferred base, lineage, staleness. Empty when the structure check fails (`pipeline.py:244`). |
| `invariants` | Results for 1 and 3-8. Invariant 2 is checked by a test, not at run time. |
| `derived_columns`, `inferred_base` | Empty list; the base mode and its formula. |
| `lineage_warnings`, `label_changes`, `alerts` | Non-blocking records. |
| `rights_and_attribution` | Creator, source, licence, terms, citation guide, modification notice; `product_rights_checked: false` (`manifest.py:36-58`). |
| `outputs` | File paths and sha256, row count, columns, `content_hash`. Empty unless published. |

### 4.4 `run_id`

`YYYYMMDDtHHMMSSz-<6 hex>`: the UTC start time plus 3 random bytes (`pipeline.py:83-85`), for example `20261210t045205z-945c33`. For a live run it names the raw directory. It is part of every output stem, so a row's `run_id` resolves to one manifest. A regenerate run's `run_id` names `regen/<run_id>/`; the raw directory is the source run's, linked by `source_run_id` (`pipeline.py:642-656`).

## 5. The eight invariants

The rules are in `AGENTS.md:37-44`. Each subsection gives:
- the rule;
- what it prevents;
- where it is enforced;
- what happens on failure;
- the tests that implement its "Check:".

All 233 offline tests pass at `53767aa` (`uv run --extra dev pytest -q -m 'not live'`, 2026-12-10).

### Invariant 1: Source to config

**Rule** (`AGENTS.md:37`). Only evidenced, probed dataflows and keys enter `config/`.

**Prevents.** A candidate dataflow ID entering production because it looked right. A key with the wrong number of positions; an earlier six-position WPI key returned HTTP 403 (`published-table-reconciliation.md:756`). A key that is valid in the codelist but has no data.

**Where enforced.**
- `_evidence` (`config.py:269-283`) refuses any evidence-bearing block without `evidence` or `verified_on`.
- `_dataflow` (`config.py:497-508`) refuses a key-validation block without evidence, a dimension count that differs from the pin, and any key of the wrong arity.
- The bounded probes are recorded in `key_validation.probes`, for example WPI at `config/dataflows.yaml:581-586`. **The loader does not run them.**
- Tier 1 recommends validating key availability at startup (`published-table-reconciliation.md:755-758`). C1 checks arity at load and relies on recorded onboarding probes for evidence that each key has data.

**On failure.** `ConfigError` at load, so nothing runs. The manifest's `1_source_to_config` is therefore always `pass` (`pipeline.py:465`).

**Tests.** `tests/test_config.py:26`, `:35`, `:54`, `:64`.

### Invariant 2: Config, not code

**Rule** (`AGENTS.md:38`). Operational values live in `config/`, never as literals in `src/`.

**Prevents.** A version bump or new key needing a code change. One value pinned in two places drifting apart.

**Where enforced.**
- The loader is the only path for these values (`config.py:610-680`).
- A test scans `src/` for a **fixed subset** of config values (`tests/test_config.py:133-171`):
  - top level: base URL and host, endpoints, timeout and maximum bytes, timezone, poll time, licence URL;
  - per dataflow: ID, version, base attribute, base periods and reference window, base pairs, `lag_days`, keys and their positions, series bounds, pinned component and codelist IDs with versions, and available versions.
- **Only these are scanned; every other config value is not.** For example, not scanned:
  - the rebase tolerances (`rebase_min_share`, `rebase_ratio_tolerance`) and `staleness_cycles`;
  - `min_slice_periods`, `gateway_limit_statuses` and `forbidden_params`;
  - the CSV column names and the missing-status code;
  - the taxonomy, `declared_base_code`, `base_value` and the tracked attributes;
  - the query parameter names and formats, `no_records_marker`, `user_agent` and `ceased_marker` (`config/dataflows.yaml:19-30`, `44-45`, `92`);
  - `volatile_fields`, the pinned sha256 values, `assert_codes`, and every rights field except `licence_url`.

  `AGENTS.md:38` names tolerances, so that part of the rule is not enforced by the check.

**On failure.** The test fails. There is no run-time check.

**Tests.** `tests/test_config.py:190` (scan), `:175` (the scan covers all five dataflows).

### Invariant 3: Structural checks

**Rule** (`AGENTS.md:39`). Compare the served structure with the pins before fetching. A newly available version raises an alert. The contract quarantines an incompatible or unexplained change to the pin, and C1 blocks the data fetch whenever a pinned structure object's hash differs (`config/dataflows.yaml:106-116`).

**Prevents.** ABS changing a DSD or codelist without changing its version string. Superseded versions freezing with no `CEASED` prefix (`abs-series-continuity.md` §5 item 4, line 185). A silent version switch, which would change series identity.

**Where enforced.** `check_structure` (`structure.py:267-336`):

| Condition | Result | Lines |
| :--- | :--- | :--- |
| Pinned version no longer listed | quarantine | `:277-280` |
| New version available | alert only; the request stays pinned | `:281-286` |
| A previously listed version, other than the selected one, no longer served | alert | `:287-289` (a vanished selected version is the first row, quarantine, `:277-280`) |
| Version listing or DSD not retrieved or unparseable | quarantine | `:299-301`, `:325-327`; `pipeline.py:125-143` |
| `CEASED` on the selected version | quarantine | `:290-298` |
| `CEASED` on another version | alert | `:290-298` |
| Different DSD reference | quarantine | `:302-306` |
| Dimensions or their codelists changed | quarantine | `:307-311` |
| Attributes changed | quarantine | `:312-318` |
| A referenced codelist missing from the response | quarantine | `:319-324` |
| An object's sha256 differs from the pin under the same version | quarantine | `:328-335` |

The hashes are over canonical JSON with volatile fields dropped (`structure.py:164-189`). The pins are per dataflow, for example `config/dataflows.yaml:120-128`. `NonProductionDataflow` is ignored (`structure.py:9`).

**On failure.** No data request is sent (`pipeline.py:158-159`). The run is quarantined, and `structure.check` lists the reasons.

**Tests.** `tests/test_structure.py:122` (the Check), `:48`, `:72`, `:138`, `:149`, `:158`, `:168`.

### Invariant 4: Bounded, versioned fetch

**Rule** (`AGENTS.md:40`). Every request is versioned and bounded, never `updatedAfter`; limit hits split the slice; every response is kept with its sha256.

**Prevents.**
- `updatedAfter`, which the research found unreliable (`abs-api-research.md` §2).
- An unbounded pull hitting the gateway's limits and returning a truncated body. ABS documents a 30-second timeout and a 10 MB response limit (`abs-api-research.md:70`, `225`).
- A request drifting to a different version.
- Output that cannot be traced to its bytes.

**Where enforced.**
- `build_data_url` (`fetch.py:55-77`) refuses a missing agency, dataflow, version, key or bound, and the forbidden parameter `updatedAfter` (`config/dataflows.yaml:32`).
- `HttpxTransport.get` (`fetch.py:123-153`) stops at the size and time limits and flags a body shorter than its `Content-Length`. C1 treats HTTP 413 and 504 as split triggers, although the gateway's status at either limit is unverified (`config/dataflows.yaml:39-42`).
- `fetch_series` (`fetch.py:302-323`) halves the window on a limit hit and recurses. At one period it marks the record `unsplittable`.
- `RawSnapshot.add` and `RawSnapshot.body` (`fetch.py:196-220`) write each body with its sha256 and re-check the sha256 when the body is read back.

**On failure.**
- A bad request raises `RequestError` before any network call. The CLI does not catch it, so there is no manifest (§4.3).
- An unsplittable limit hit or a transport error quarantines the series (`invariants.py:123-129`).
- The manifest's `4_bounded_versioned_fetch.result` can say `fail`, but it does not set the run status (`pipeline.py:467-473`). The request builder makes that case unreachable.

**Tests.** `tests/test_fetch.py:42` (the Check), `:48`, `:59`, `:73`, `:101`, `:115`.

### Invariant 5: Codelist resolution

**Rule** (`AGENTS.md:41`). Resolve labels by exact codelist version from the pinned DSD; store codes; log label changes.

**Prevents.** One code getting different labels under two codelist versions, such as `CL_CPI_MEASURES` 1.1.0 for CPI and 1.0.0 for CPI_Q (`config/dataflows.yaml:95`, `:218`), and resolving to the wrong one. A label edit splitting one series into two.

**Where enforced.**
- `CodelistRegistry` refuses an empty or "latest"-style version (`codelist.py:13`, `50-56`) and loads only the DSD response's codelists (`codelist.py:37-42`).
- `build_row` keeps codes in code columns and builds `series_key` from codes only (`store.py:88`).
- `label_changes` (`codelist.py:79-93`) compares labels with the previous `store/labels.json` (`pipeline.py:373-395`).

**On failure.** A code missing from its codelist gets the label `unresolved code X`, which quarantines the run (`pipeline.py:313-317`, `474-477`). A label change is only logged, in `label_changes`.

**Tests.** `tests/test_codelist.py:45` (the Check), `:63`.

### Invariant 6: Completeness

**Rule** (`AGENTS.md:42`). Publish only complete, well-formed slices; count explicit missing values apart; `NoRecordsFound` is unresolved; alert on staleness.

**Prevents.**
- A truncated response published as complete. HTTP 200 and a parse prove neither completeness nor anything else on their own (`AGENTS.md:30`).
- Wrong-dataflow, wrong-key, out-of-bounds or duplicate rows.
- Missing values becoming zeros.
- A real gap confused with a value ABS marks as missing. `OBS_STATUS=m` ("not recorded") marks an observation that is intentionally empty. The audited ANA_AGG(1.0.0) SA comparison through 2026-Q2 included 16 blank rows marked `m` (`published-table-reconciliation.md:109-113`, `264`). Tier 1 item 1 (line 748) says to count a delivered blank with that marker separately from populated rows and from periods for which no row arrived.

**Where enforced.** `check_completeness` (`invariants.py:101-207`):
- The only coverage basis supported is `every_period_in_bounds`: every period between the series' bounds must have a row. Any other basis quarantines (`:111-113`).
- A transport outcome other than `completed` quarantines (`:122-130`).
- **HTTP 404 with `NoRecordsFound` sets the series `unresolved` on any day.** The code does not check whether it is a release day (`:140-147`). On a release-day `NoRecordsFound`, the note recommends recording the series as ended if structure shows `CEASED`, otherwise retrying within the polling window and alerting when the latest period is more than one scheduled release cycle behind (`abs-series-continuity.md:189`).
- Any other non-200 status, a parse error, missing columns, or a body without a final newline quarantines (`:148-158`, `fetch.py:333-360`).
- Each row must carry `DATAFLOW` = `ABS:<id>(<version>)`, the configured key, a period inside its request's bounds, and no repeated period (`:164-179`).
- An empty value with `OBS_STATUS=m` is counted as missing. An empty value without it, or a non-numeric value, quarantines (`:180-195`).
- Uncovered periods, and covered periods with no row, quarantine (`:200-206`).
- `staleness_alert` (`invariants.py:251-276`) raises an alert only. A series is stale when its latest populated period lags the latest period the cadence rule says should be out by the run date (capped at the series' end bound) by more than `staleness_cycles` periods (1 in every flow), or when it has no observations. The rules are "last Wednesday of the following month" for CPI monthly and a fixed lag after period end for CPI_Q (35 days) and ANA_AGG (63 days) (`invariants.py:216-241`; `config/dataflows.yaml:158-160`, `277-281`, `499-503`). LF releases monthly and WPI quarterly (`abs-api-research.md:193-199`). The notes supply no release day or lag for these checks, so C1 skips staleness evaluation for both flows: their cadence rule is `not_documented` (`config/dataflows.yaml:396-401`, `609-614`; `:398`, `:611`).

**On failure.**
- A quarantined series makes the run quarantined (exit 2).
- **In plain words, for a split window.** A limit hit halves the window, and each half becomes its own record. Halves that complete count normally. A half that returns `NoRecordsFound` makes the series unresolved. A half that is a transport error, or a one-period slice that still hits the limit, quarantines it. When both kinds occur, the rule below decides.
- **Within one series, `unresolved` overrides quarantine.** Once a series is `unresolved`, later quarantine calls leave it unresolved, and a `NoRecordsFound` record sets `unresolved` even after an earlier quarantine. The gap check is also skipped (`invariants.py:80-83`, `145`, `203`). So a series with one `NoRecordsFound` slice and one transport error, or a limit hit on a one-period slice, ends `unresolved` and its defects are listed only in `series[].issues`. The run exits 3 only if it has no independent blocker (`pipeline.py:317-320`).
- The run is still quarantined if another series is quarantined or a finding blocks (`pipeline.py:317`).

**Tests.** `tests/test_completeness.py:72` (the Check), `:85`, `:102`, `:129`.

### Invariant 7: Revisions and lineage

**Rule** (`AGENTS.md:43`). Append-only revisions within one identity (agency, dataflow, version, key); replay adds nothing; flag in-place rebases; never splice.

**Prevents.**
- Losing an earlier value when ABS revises it.
- A version change reported as mass revisions. For example, CPI 1.1.0 to 2.0.0 rebases Australia All groups quarterly Original CPI, key `1.10001.10.50.Q`, by a factor of 0.6945; cities and components have their own factors (`abs-series-continuity.md` §5 item 7, lines 191-195; `config/lineage.yaml:8-16`).
- Double counting on replay.
- A quiet re-referencing within one version.

**Where enforced.** `RevisionStore` (`revisions.py:157-287`) appends to `store/observations.csv` (`open("a")`, `:282`). Rows are keyed on `IDENTITY` (`:47`), the four identity columns, plus the period. Each incoming row is classified:

| Kind | When | Written? | Lines |
| :--- | :--- | :--- | :--- |
| replay | The raw sha256 equals the latest stored row's. | no | `revisions.py:225-229` |
| `new` | No earlier row. | yes | `revisions.py:236-238` |
| `revision` | The value or status changed. | yes | `revisions.py:250-254` |
| `metadata` | Same value and status, but `UNIT_MEASURE`, `UNIT_MULT`, `DECIMALS`, `OBS_COMMENT` or `BASE_PERIOD` changed (`config/dataflows.yaml:653`). | yes | `revisions.py:246-249` |
| `metadata_baseline` | The latest stored row lacks a tracked attribute (a legacy-segment row) and the value and status are equal. Written once. | yes | `revisions.py:239-242` |
| unchanged | Same value, status and tracked metadata as the latest stored row. | no | `revisions.py:243-245` |

A legacy store segment is an older store file moved aside, unchanged, by `migrate-store`. Its rows lack the tracked metadata columns. The first later fetch of such a period with the same value and status is written once as `metadata_baseline`, so a new row can exist without any value revision; later rows are compared on every tracked attribute (`revisions.py:29-35`).

- **Rebase detection** (`:257-276`). It flags `rebase_suspected` when more than half of an identity's stored periods are value-revised at a near-constant ratio.
  - The ratio tolerance (0.0005) is set per dataflow, for example WPI at `config/dataflows.yaml:629-635`; `cpi-monthly`'s block starts at `:179`.
  - It is `mode: proposed`: the notes give no tolerance, and the loader accepts no other mode (`config.py:29`).
  - Continuity also recommends flagging an in-place rebase when Original GDP's `M1.GPM` and `M3.GPM` annual sums become equal in a different financial year, independently of the ratio test (`abs-series-continuity.md:190`). C1 has no such detector; its `cvm_reference_year` check fails instead when the configured year stops matching (invariant 8).
- **Vintage.** Always `unknown` (`store.py:106`).
- **Lineage.** `_lineage` (`pipeline.py:175-198`) fills `lineage_relation` and adds a warning. When the configured series is a link's target, the warning ends "not spliced" (`pipeline.py:189-193`). When it is a link's source, the warning is "has a successor (...)" (`pipeline.py:197`); no configured series is a source in the committed lineage.
- **Schema guard.** A store with an old header is refused before any network call (`pipeline.py:569`, `revisions.py:174-189`).

**On failure.** Nothing here blocks publication. `rebase_suspected` is an alert, and the rows stay ordinary revisions. A schema mismatch exits 5. A regeneration that publishes reports `7_revisions` as not evaluated (`pipeline.py:71`); a non-published rebuild reports `not_applied` (`pipeline.py:330`, `350-352`).

**Tests.** `tests/test_revisions.py:62`, `:86`, `:106`, `:149` (together, the Check), `:202`.

### Invariant 8: Reconciliation

**Rule** (`AGENTS.md:44`).
- Compare compatible data and classify differences with the taxonomy in `published-table-reconciliation.md` §6. The taxonomy's A1-A9 cover transformations, comparison windows, rounding edges and timing differences; B1-B6 cover problems that call for flagging, failing or excluding a comparison (lines 261-277).
- If the published table is ahead, record a **suspected** `api_not_yet_updated` and defer parity until the vintages align. Tier 2 compares latest periods first and recommends retrying when Excel is ahead, and calls its vintage explanation an inference (`published-table-reconciliation.md:766-771`). AGENTS makes `api_not_yet_updated` provisional and leaves the cause of older differences unresolved until vintages align (`AGENTS.md:44`).
- Any unclassified problem prevents publication.

**Prevents.** Publishing data with a known, unnamed comparability problem, such as a stated base that contradicts the values.

**Terms used here.**
- *Zero-download check*: a check on the API data the run already fetched, with no published table downloaded.
- *B1*: the taxonomy class for the API's `BASE_PERIOD` metadata bug (`published-table-reconciliation.md:272`). It is the only class C1 assigns.
- *Asserted adjustments* (`assert_codes`): the `TSEST` codes on which a base is checked as a hard rule: `10` (Original) for CPI monthly and WPI, `20` (SA) for CPI_Q (`config/dataflows.yaml:173`, `293`, `622`).
- *The gate*: any finding without a class among the fifteen configured ones quarantines the run.

**Where enforced.** Only the zero-download base-period checks of Tier 1 item 3 (`published-table-reconciliation.md:750`) and the gate. `check_base` (`invariants.py:297-371`) runs one check per base mode:

- **`declared_base`** (CPI monthly, `invariants.py:445-541`).
  - Asserted series (`TSEST=10`, Original) must equal 100 at 2025-09 (`verified`); otherwise the finding is unclassified.
  - Non-asserted series are B1 if they equal 100 at another period, or are listed in `known_mislabelled` (`config/dataflows.yaml:176-178`); otherwise they are `declared_only`.
  - Several base codes, or a code that differs from config, is unclassified.
- **`fy_mean_100`** (`invariants.py:404-417`). The mean over the reference financial year must equal 100 exactly, on the configured adjustment codes only:
  - CPI_Q: SA keys (`assert_codes: ["20"]`), FY 2011-12 (`config/dataflows.yaml:292-295`).
  - WPI: Original key (`["10"]`), FY 2008-09 (`config/dataflows.yaml:621-624`).

  A failure is unclassified.
- **`cvm_reference_year`** (ANA_AGG, `invariants.py:420-442`). Over FY 2024-25, the sum of `M1.GPM.10.AUS.Q` (chain volume) must equal the sum of `M3.GPM.10.AUS.Q` (current prices) (`config/dataflows.yaml:514-518`). A failure is unclassified.
- **`non_index`** (LF). No check.
- **`non_index`, `fy_mean_100` and `cvm_reference_year`.** Any delivered base code is an unclassified, blocking finding (`invariants.py:314-326`); `declared_base` returns before this branch (`invariants.py:311-312`). WPI's DSD carries `BASE_PERIOD` (`config/dataflows.yaml:555`), so a `wpi-quarterly` run quarantines when a non-empty `BASE_PERIOD` reaches a configured key's observations inside the requested slice.

`publication_gate` (`invariants.py:544-546`) returns every finding whose class is not among the fifteen configured classes, A1-A9 and B1-B6 (`config/dataflows.yaml:640`). In practice that means a finding with no class.

**On failure.** An unclassified finding blocks: the run is quarantined and the finding is listed in `8_reconciliation_gate.blocking` (`pipeline.py:490-495`). A B1 finding does not block: the run publishes with row-level `quarantined` (§3.1), which follows `AGENTS.md:52`. No comparison with a published table runs (`pipeline.py:494`); see §6.

**Tests.** `tests/test_base_and_reconciliation.py:92`, `:110`; `tests/test_new_dataflows.py:391`, `:454`.

## 6. Deliberately not built

- **Definition of done item 4, the reconciliation canaries** (`AGENTS.md:88`). There is no canary config and no canary code. The manifest says "not configured in Phase 1 thin slice".
- **Tier 2: the release-day check against ABS `.xlsx` tables** (`published-table-reconciliation.md:760`), including the suspected `api_not_yet_updated` rule.
- **Tier 3: the RBA CSV canaries** (line 773). When built, they should trigger when the RBA table's `Publication date` row advances, not at a fixed T+1. The observed next-day lag was n = 1 per table (line 781). Future RBA equality checks apply to `Source: ABS` and eligible post-2003-Q1 `Source: ABS / RBA` series, with per-series validity bounds and published precision; `Source: RBA` analytical series are excluded (lines 775-781).
- **Any published-table comparison, tolerance or precision rule.**
- **Scheduling.** There is no cron job or daemon.
- **Vintage tracking and derived columns.**
- **Multi-channel C2-C7.** They cover ABS time-series Excel, the ABS Time Series Directory, the ABS Indicator API, RBA statistical tables, web scraping for release calendars and workbook links, and agent-assisted work (`docs/spec/phase2-pipeline.md:52-57` at `78b8c93`). Their design is `docs/spec/phase2-pipeline.md` v0.2 on `spec/multi-channel-ingestion`, which treats C1 as "defined by the code in `src/absdataapi/`".

## 7. Where the notes and the code differ

**Against the §9 sketch** (`abs-api-research.md` lines 247-274):

| §9 sketch | Code |
| :--- | :--- |
| `cron: M-F 12:00pm Canberra` (poll after 12:00, accept variable latency) | No scheduler. The sketch shows a weekday cron entry (line 249). On release days the guidance is to poll from noon Canberra time and allow for variable Data API arrival (`abs-api-research.md:202-204`). C1 records whether a run started at or after the configured time (`pipeline.py:418-424`, `config/dataflows.yaml:57-63`). |
| `CPI(2.0.0) FREQ=Q` headline quarterly | Not configured. CPI 2.0.0 is configured monthly only (`config/dataflows.yaml:78-83`). A pipeline serving both Original headline quarterly CPI and the older-basis quarterly SA measures needs both feeds. The configured CPI_Q(1.0.0) keys supply only the latter; the headline Original requires CPI(2.0.0) at FREQ=Q (`abs-api-research.md:137-146`, `253-255`; `published-table-reconciliation.md:273`). |
| Store and compare first, then write, then validate | Validation first. Files and the store are written only after the gate passes (`pipeline.py:312-395`). |
| No structure step | The pre-fetch comparison is proposed in `abs-series-continuity.md` §5 item 4 (line 184). But the note says alert and keep fetching the pinned version (line 187). The contract quarantines an incompatible or unexplained change to the pin (`AGENTS.md:39`), and C1 blocks the data fetch whenever a pinned structure object's hash differs (`config/dataflows.yaml:106-116`). |
| Provenance `response_size` | Bytes, sha256, URL, status and outcome per attempt (`manifest.py:61-80`). |
| "Log gateway limit warnings" | The window is split; an unsplittable slice quarantines the series. |

**Against the other notes:**
- **The probe evidence is not on `main`.** Config evidence for CPI_Q, LF, ANA_AGG and WPI cites a "§11 four-dataflow addendum" (for example `config/dataflows.yaml:594`). On `53767aa` that is a subsection of `abs-api-research.md` §11 Primary Sources, "Phase 1 four-dataflow probe addendum", at line 381. `main`'s copy has no such subsection.
- **The ANA_AGG reference year.** Continuity §5 item 8 (line 204) asks to infer the active CVM reference year on each release from the minimum absolute difference between the four-quarter Original `M1.GPM` and `M3.GPM` sums across Australian financial years. Reconciliation Tier 1 item 3 (line 753) asks to compute the Original `sum(M1.GPM) - sum(M3.GPM)` by financial year and stamp the reference year. The code checks equality only in the one configured year, FY 2024-25, so it is not that search.
- **Which year is the reference year.** The two are dated results. The November audit identified FY 2023-24: reconciliation Tier 1 item 3 (line 753) stamps 2023-24, and its table shows 2023-24 equal and FY 2024-25 differing by -61,970 (`published-table-reconciliation.md:144-145`, audit 2026-11-23). In December, only FY 2024-25 among four years tested had equal sums of 2,788,754, and the probe says the year rolled in place from 2023-24 under unchanged version 1.0.0 (`abs-api-research.md:498`, `568` at `53767aa`, probe 2026-12-04). The config checks that single year (`config/dataflows.yaml:507`, `514-522`). That probe is in the feature-branch addendum only. The sources also give different sums for the same years: FY 2023-24 is 2,680,025 for both measures in the 2026-11-23 table, and 2,745,387 (`M1`) and 2,683,267 (`M3`) in the 2026-12-04 probe.
- **The rebase tolerance.** Continuity §5 item 6 (line 190) gives ">50%" and a "near-constant ratio" with no number. The 0.0005 tolerance is proposed.
- **`declared_only`.** The status exists in the code and the contract but is not produced with the committed config (§3.2).
- **Invariant 8.** It describes classifying differences against published tables. The code classifies only its own base-period findings.

## 8. Glossary

| Term | Meaning |
| :--- | :--- |
| SDMX | The statistical data exchange standard the ABS Data API follows. |
| Dataflow | One published dataset, addressed as `agency:ID(version)`, for example `ABS:CPI(2.0.0)`. |
| DSD | Data structure definition: a dataflow's components (dimensions and attributes) and their representations, including the codelist each coded dimension or attribute uses. Some attributes have no codelist, for example `OBS_COMMENT` (`tests/fixtures/cpi-structure.json:65-66`, `config/dataflows.yaml:104`). |
| Codelist | A versioned list of codes and their labels, for example `CL_TSEST(1.0.0)`. |
| Series key | One code per DSD dimension, joined with dots, for example `1.10001.10.50.M`. |
| Key arity | The number of dot-separated positions in a series key; it must equal the DSD's dimension count (`config.py:497-508`). |
| `CEASED` | A prefix on a dataflow version's description marking it ceased (`structure.py:290-298`, `config/dataflows.yaml:92`). |
| Hashed objects | The pinned DSD and the codelists it references; each is hashed and compared with its pin (`structure.py:164-189`, `328-335`). |
| `TSEST` | Adjustment type. The pinned `CL_TSEST(1.0.0)` includes 10 Original, 20 Seasonally Adjusted (SA) and 30 Trend, among other codes, such as 40 and 50 (`abs-api-research.md:565` at `53767aa`). Availability depends on the dataflow; the CPI_Q probe returned only 20 (line 467 there). |
| `OBS_STATUS=m` | Observation status "not recorded": the value is intentionally empty. |
| `BASE_PERIOD` | The source-declared base code, interpreted through the exact codelist version the pinned DSD references. For CPI 2.0.0, `CL_BASE_PERIOD` 1.1.0 code 25 means "Sep 2025 = 100.0" (`tests/fixtures/cpi-structure.json:182`); the same code can mean a different period in another version (`abs-series-continuity.md:122-140`, `182`). The label can still be contradicted by the series' observations (§3.1). |
| `M1` / `M3` (ANA_AGG) | For ANA_AGG GDP, `M1.GPM` is chain volume measures and `M3.GPM` is current prices. Their Original (`TSEST=10`) annual financial-year sums coincide in the reference FY. This is not a quarter-by-quarter or SA equality (`published-table-reconciliation.md:136-148`, `753`; `invariants.py:436-438`). |
| CVM reference year | The financial year identified by that annual Original comparison: the FY with the smallest absolute difference between the four-quarter Original sums of `M1.GPM` and `M3.GPM` across Australian financial years (`abs-series-continuity.md:204`). In the recorded audits the difference in that year is zero, and the config checks exact equality in one configured year (`config/dataflows.yaml:509-511`). |
| Vintage | The source release a value belongs to. This Phase 1 implementation records it as `unknown` rather than inferring it from fetch time (`AGENTS.md:43`, `49`; `store.py:106`). |
| Taxonomy (A1-A9, B1-B6) | The classes in `published-table-reconciliation.md` §6 (lines 261-277). A1-A9 cover transformations, comparison windows, rounding edges and timing differences. B1-B6 cover problems that call for flagging, failing or excluding a comparison. C1's gate blocks a finding without a configured class (`invariants.py:544-546`, `config/dataflows.yaml:637-642`). |

## 9. Where to look first

1. `AGENTS.md:33-52`: the invariants and the output contract.
2. `config/dataflows.yaml`: what is fetched, with evidence for each value. The config also marks unverified and proposed settings, such as the gateway statuses (lines 39-42) and the 0.0005 ratio tolerance (lines 182-183). Start with `cpi-monthly` (lines 78-190).
3. `src/absdataapi/pipeline.py`: `run_live`, `process_snapshot`, `regenerate`.
4. `src/absdataapi/invariants.py`: completeness, base checks, the gate.
5. `src/absdataapi/structure.py`, `src/absdataapi/fetch.py`: what happens before any data is trusted.
6. `src/absdataapi/revisions.py`: the docstring (lines 1-36) explains the store.
7. `tests/test_pipeline.py:50`: one test walking the whole output contract.
8. Research background: `abs-api-research.md` §5, §8, §9; `abs-series-continuity.md` §5 (lines 177-205); `published-table-reconciliation.md` §6 and §8.

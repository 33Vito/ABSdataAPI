# Phase 1 pipeline (C1): architecture

> **Draft for Tony to read, 2026-12-10. Not a merge candidate.**
>
> **What this describes.** The pipeline code at commit `53767aa`, the tip of `feat/phase1-pipeline` (2026-12-04 22:50 +1030). That code is **not on `main`**: `git ls-tree origin/main -- src config tests` is empty at `c016408`. The code also reaches `spec/multi-channel-ingestion` and the `feat/data-dictionary` line by merges.
>
> **How to read the references.**
> - `src/`, `config/` and `tests/` references are `path:line` at `53767aa`.
> - `AGENTS.md` references are `path:line` on `main` at `c016408`. Lines 37-44 (the invariants) are the same at `53767aa`.
> - Research-note references are to sections and lines on `main`.
>
> **Scope.** C1 only: the ABS Data API pipeline. The multi-channel design (C2-C7) is in `docs/spec/ingestion-pipeline.md` v0.2 on `spec/multi-channel-ingestion`, and it is not part of this document.

## 1. What it is

The pipeline is a command-line program, `python -m absdataapi`.

**One run takes one configured dataflow** (`src/absdataapi/__main__.py:23-24`). For each configured series, the run:
- checks that the dataflow's published structure still matches what was pinned;
- fetches a bounded time window, naming the exact version;
- keeps every response byte with its hash;
- checks completeness and the reference base;
- either publishes CSV and Parquet files with a manifest, or quarantines the run with only a manifest.

Every live run can be rebuilt later from its raw snapshot with the network switched off.

The five dataflows configured (`config/dataflows.yaml:78-636`):

| Config name | Dataflow (version) | Freq | Series keys | Base mode |
| :--- | :--- | :--- | :--- | :--- |
| `cpi-monthly` | `ABS:CPI(2.0.0)` | M | `1.10001.10.50.M`, `1.999902.20.50.M` | `declared_base` (2025-09) |
| `cpi-quarterly` | `ABS:CPI_Q(1.0.0)` | Q | `1.999902.20.50.Q`, `1.999901.20.50.Q` | `fy_mean_100` |
| `lf-monthly` | `ABS:LF(1.0.0)` | M | `M13.3.1599.20.AUS.M`, `M13.3.1599.10.AUS.M`, `M3.3.1599.20.AUS.M` | `non_index` |
| `ana-agg-quarterly` | `ABS:ANA_AGG(1.0.0)` | Q | `M1.GPM.20.AUS.Q`, `M1.GPM.10.AUS.Q`, `M3.GPM.10.AUS.Q` | `cvm_reference_year` |
| `wpi-quarterly` | `ABS:WPI(1.2.0)` | Q | `1.THRPEB.7.TOT.10.AUS.Q`, `1.THRPEB.7.TOT.20.AUS.Q` | `fy_mean_100` |

Each run ends in one of three statuses, decided at `src/absdataapi/pipeline.py:312-324`:

| Status | Exit code | Meaning |
| :--- | :--- | :--- |
| `published` | 0 | Every series is complete and nothing blocks publication. |
| `quarantined` | 2 | Something failed. No data files are written; the manifest says why. |
| `unresolved` | 3 | A `NoRecordsFound` response leaves availability open. No data files are written. |

The exit codes are set at `__main__.py:14`. Two more exist:
- Exit 4: a regeneration whose hashes differ from the live run's.
- Exit 5: a revision store written under another schema.

## 2. The stages, in the order the code runs them

The top-level functions:
- `run_live` (`pipeline.py:559-582`) calls `fetch_live`, then `process_snapshot`.
- `regenerate` (`pipeline.py:628-663`) calls only `process_snapshot`, on an existing raw snapshot.

Both paths share all checking and writing code.

### 2.1 Config load: `config.py`

`load_config` (`config.py:683-692`) reads `config/dataflows.yaml` and `config/lineage.yaml`, then hashes the dataflows file. That sha256 goes into every manifest as `config_sha256` (`pipeline.py:417`).

`parse_config` (`config.py:610-680`) builds typed, frozen objects. It refuses any block that has no evidence locator or no `verified_on` date (`_evidence`, `config.py:269-283`).

It also checks internal consistency, including:
- **Key arity.** Each key has as many positions as the pinned DSD has dimensions (`config.py:497-508`).
- **Bounds.** `start_period` is not after `end_period` (`config.py:512`).
- **Base windows.** An asserted series' bounds cover its declared base or reference window (`config.py:434`, `464`, `479`).
- **Hashes.** Every referenced codelist has a pinned hash.

Nothing is fetched while the config is invalid.

### 2.2 Structure check: `structure.py`, called from `pipeline.py:_structure`

`fetch_live` first fetches two structure documents (`fetch.py:297-300`):
- the dataflow's version listing;
- the selected version's DSD, with all referenced codelists (`references` and `detail` come from config).

`check_structure` (`structure.py:267-336`) compares them with `pinned_structure` in config. It checks:
- the served versions;
- the `CEASED` marker;
- the DSD reference;
- the order of the dimensions and their codelist references;
- the attributes;
- the sha256 of the DSD object and of each referenced codelist object. Volatile message fields are dropped first, and each object is hashed in canonical JSON (`structure.py:164-189`).

If the check fails, **no data request is sent** (`pipeline.py:158-159`).

### 2.3 Fetch: `fetch.py`

For each configured series, `fetch_live` builds one `DataRequest` (`pipeline.py:160-171`).

`build_data_url` (`fetch.py:55-77`) refuses the request if:
- it lacks agency, dataflow, version or key;
- it lacks either period bound;
- it carries any parameter listed as forbidden. The only forbidden parameter is `updatedAfter` (`config/dataflows.yaml:32`).

`HttpxTransport` (`fetch.py:113-153`) enforces the configured gateway limits while streaming: 30 s and 10,485,760 bytes (`config/dataflows.yaml:34-43`). It marks a body incomplete when its length differs from `Content-Length`.

`Fetcher._get` (`fetch.py:251-295`) writes every attempt to the raw snapshot, including failed ones. Each attempt gets a sequence number, URL, UTC time, outcome, HTTP status, byte count and sha256.

A gateway-limit outcome splits the period window in half and fetches each half (`fetch.py:302-323`). A slice that cannot be split further is marked `unsplittable`.

### 2.4 Codelist resolution: `codelist.py`

`CodelistRegistry.from_dsd` loads only the codelists in the structure response, keyed by `(codelist_id, codelist_version)` (`codelist.py:37-47`). Any lookup without an exact version raises an error (`codelist.py:50-56`).

`store.build_row` writes each code as delivered and its label in a paired `*_label` column (`store.py:90-100`). A code not in the pinned codelist gets the label `unresolved code <code>` (`store.py:57-63`). That quarantines the run (`pipeline.py:313-317`).

### 2.5 Completeness and base checks: `invariants.py`

`check_completeness` (`invariants.py:101-207`) runs once per series, reading only the raw snapshot.

**Missing values.** It uses `OBS_STATUS=m` (`missing_status_code`, `config/dataflows.yaml:54`) as follows:
- An empty value marked `m` is counted as explicitly missing.
- An empty value without that mark quarantines the run (`invariants.py:180-188`).

`check_base` (`invariants.py:297-371`) then applies the reference-base rule for the dataflow's base mode (§4).

`staleness_alert` (`invariants.py:251-276`) compares the latest populated period with the configured release cadence. It only raises an alert; it never blocks.

### 2.6 Publication gate: `invariants.publication_gate` and `pipeline.py:312-324`

`publication_gate` (`invariants.py:544-546`) returns the findings that have no class from the configured taxonomy (`config/dataflows.yaml:640`).

The run is `quarantined` if any of these holds:
- the structure check failed;
- any series is quarantined;
- any finding blocks;
- any code is unresolved.

Otherwise the run is `unresolved` if any series is unresolved, and `published` if every series is complete.

### 2.7 Store: `store.py`, `revisions.py`

Only a `published` run writes data.

**Output files** (`pipeline.py:332-349`) are a CSV and a Parquet file with the same columns and rows, sorted by `(series_key, time_period)`:
- The Parquet schema is **all strings** (`store.py:145-149`). Values stay as delivered.
- There is no typed view.

**Content hash** (`store.py:121-130`). A sha256 over the sorted rows, leaving out `run_id`, which is the only field config lists as non-deterministic (`config/dataflows.yaml:660`).

**Revision store** (`pipeline.py:353-395`). A live published run then appends to `outputs/store/observations.csv`. The store keeps every value it has seen (§4, invariant 7). The run also merges the codelist labels into `outputs/store/labels.json`, to detect label changes.

A regeneration does not touch the store.

### 2.8 Manifest: `pipeline.py:398-510`, `manifest.py`

**Every run writes a manifest**, including quarantined and unresolved runs. Its fields are listed in §5.3.

**Regeneration** (`pipeline.py:628-663`):
- It opens a past run's raw snapshot.
- It replaces `socket.connect`, `create_connection` and `getaddrinfo` with functions that raise (`pipeline.py:93-107`).
- It reruns `process_snapshot`.
- It compares three hashes with the live manifest: `raw_snapshot.index_sha256`, `config_sha256` and `content_hash`.

Any mismatch exits 4 (`__main__.py:78-89`).

## 3. Data flow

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
        │ fail ──────────────────────────────────────► no data request; status quarantined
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

**Output paths.** Under `outputs/`, which is gitignored:
- `raw/<run_id>/`: the raw snapshot.
- `data/<stem>.*`: data files and the manifest.
- `store/`: the revision store and label log.
- `regen/<run_id>/`: regenerations.

`<stem>` is `agency-id-version-frequency-run_id`, lower-cased, with `_` replaced by `-` (`pipeline.py:88-90`).

### Where the code differs from the §9 sketch

`docs/research/abs-api-research.md` §9, lines 247-274 on `main`, sketches the Phase 1 pipeline. The code differs from it in these ways:

| §9 sketch | Code |
| :--- | :--- |
| `cron: M-F 12:00pm Canberra` | There is no scheduler. The CLI runs one dataflow when invoked. The manifest only records the configured poll time and whether the run started at or after it (`pipeline.py:418-424`). |
| `CPI(2.0.0) FREQ=Q` headline quarterly | Not configured. CPI 2.0.0 is configured as monthly only (`config/dataflows.yaml:78-83`). |
| Store and compare first, then write, then validate row counts | Validation comes first. Files are written and the store is updated only after the gate passes (`pipeline.py:312-395`). |
| No structure step | A structure check before every data fetch blocks the fetch on failure. It comes from `abs-series-continuity.md` §5 item 4 (line 184), not from §9. |
| Provenance: `response_size` | The manifest records bytes, sha256, URL, HTTP status and outcome for every attempt (`manifest.py:61-80`). |
| "Log gateway limit warnings" | A limit hit splits the window. A minimum-size slice that still fails quarantines the run. |

## 4. The eight invariants

The rules are stated in `AGENTS.md:37-44`. Each subsection covers four things:
- what the rule says;
- what it prevents;
- where the code enforces it;
- what happens when it fails.

The test that implements each rule's "Check:" line is named. All 233 offline tests pass at `53767aa` (`uv run --extra dev pytest -q -m 'not live'`: 233 passed, 1 deselected, run on 2026-12-10).

### Invariant 1: Source to config

**Rule** (`AGENTS.md:37`). Only dataflows that the owning research note lists as verified enter `config/`. Each entry has:
- agency, ID and version;
- series keys;
- an evidence locator and `verified_on`.

Key arity is validated against the DSD. A bounded probe must show that the series has data, because a code being in a codelist does not prove the series has data.

**What it prevents:**
- A candidate dataflow ID entering production because it looked right.
- A key with the wrong number of positions. An earlier six-position WPI key returned HTTP 403 (`published-table-reconciliation.md` §8 Tier 1 item 4, line 746 onward).
- A key that is valid in the codelist but has no data.

**Where enforced:**
- `_evidence` (`config.py:269-283`) refuses any dataflow, series or evidence-bearing block without `evidence` or `verified_on`.
- `_dataflow` (`config.py:497-508`) refuses a `key_validation` block without evidence. It also refuses a `dsd_dimension_count` that differs from the pinned dimensions, and any key with the wrong number of positions.
- Each dataflow's `key_validation.probes` records the bounded probes (for example `config/dataflows.yaml:577-585` for WPI). The probes are run by hand and recorded. **The loader does not run them.**

**On failure.** `ConfigError` at load time. Nothing runs. The manifest's `1_source_to_config` is always `pass`, because a run cannot start otherwise (`pipeline.py:465`).

**Tests:**
- `tests/test_config.py:26` and `:35`: rejects a dataflow or a series without evidence or `verified_on`.
- `tests/test_config.py:54`: rejects an evidence block without `verified_on`.
- `tests/test_config.py:64`: rejects a key with the wrong arity.

### Invariant 2: Config, not code

**Rule** (`AGENTS.md:38`). Dataflow IDs, versions, keys, slices, schedule and timezone, request limits, published decimals, canaries, tolerances and the lineage file all live in `config/`. `src/` contains none of them as literals.

**What it prevents:**
- A version bump or a new key that needs a code change.
- A value pinned in two places that drift apart.

**Where enforced:**
- **By the loader.** It is the only path for these values: `parse_config` (`config.py:610-680`) reads endpoints, query parameters, limits, the CSV column names, the missing-status code, the schedule, rights, the taxonomy and non-deterministic fields.
- **By a test, not at run time.** `tests/test_config.py:190` (`test_src_has_no_config_literals`) collects every value from the committed config and fails if any appears in a `src/` file. Those values include IDs, versions, keys and key positions, bounds, endpoints, limits, timezone, poll time, base periods and pinned versions. `tests/test_config.py:175` confirms the scan covers all five dataflows.

**On failure.** The test fails. Nothing happens at run time.

### Invariant 3: Structural checks

**Rule** (`AGENTS.md:39`):
- Before ingestion, compare the available versions, status markers, and the selected version's DSD and codelists with the pinned snapshots.
- A new version raises an alert and does not switch the request.
- An incompatible or unexplained change to the selected version quarantines ingestion.
- `NonProductionDataflow` is not a currentness test.

**What it prevents:**
- ABS changing a DSD or codelist **without changing its version string**. `AGENTS.md:39` calls this an "in-place metadata change".
- Superseded versions that freeze silently, with no `CEASED` prefix (`abs-series-continuity.md` §5 item 4, line 185).
- The pipeline then joining or labelling against a structure it was never validated on.
- Silently switching to a new version, which would change series identity.

**Where enforced** (`check_structure`, `structure.py:267-336`):
- The pinned version missing from the served list quarantines (`:277-280`).
- New versions raise an alert only, and the request stays pinned (`:281-286`).
- `CEASED` on the selected version quarantines; on another version it raises an alert (`:290-298`).
- A different DSD reference quarantines (`:302-306`).
- A change to the dimensions, their order or their codelist references quarantines (`:307-311`).
- A change to the attributes quarantines (`:312-318`).
- A referenced codelist missing from the response quarantines (`:319-324`).
- **A sha256 that differs from the pin under the same version quarantines (`:328-335`).** This is the check that catches a body changed in place.

The pins are in `pinned_structure.content_hashes` per dataflow, for example `config/dataflows.yaml:120-128` for CPI. The `NonProductionDataflow` annotation is not read at all (`structure.py:9`).

**On failure.** No data request is sent (`pipeline.py:158-159`). The run is `quarantined` (exit 2). `manifest.structure.check` lists every reason and the served versus pinned hashes.

**Tests:**
- `tests/test_structure.py:122`: newer version versus in-place change. This is the Check line.
- `tests/test_structure.py:48` and `:72`: codelist and DSD body changed in place.
- `tests/test_structure.py:138`: a new version never switches the request.
- `tests/test_structure.py:149`: an in-place change blocks the data fetch.
- `tests/test_structure.py:158`: `CEASED`.
- `tests/test_structure.py:168`: the `NonProductionDataflow` annotation.

### Invariant 4: Bounded, versioned fetch

**Rule** (`AGENTS.md:40`):
- Every request names agency, ID and exact version, with `startPeriod` and `endPeriod`.
- No `updatedAfter`, and no unversioned request.
- Size requests to the documented gateway limits.
- On a limit, split the slice instead of repeating it.
- Keep each raw response with its request, UTC time and sha256.

**What it prevents:**
- **`updatedAfter`,** which the research found unreliable (`abs-api-research.md` §2, "updatedAfter — experimental, not production-ready").
- **An unbounded pull** that hits the 30 s / 10 MB gateway limits and returns a truncated body that looks complete.
- **A request that silently follows "latest" to a different version.**
- **Outputs that cannot be traced to the bytes they came from.**

**Where enforced:**
- **Request builder.** `build_data_url` (`fetch.py:55-77`) refuses a missing agency, dataflow, version or key; a missing or invalid bound; and a forbidden parameter. The structure URL also requires a version (`fetch.py:86-88`).
- **Limits.** `HttpxTransport.get` (`fetch.py:123-153`) stops at the configured size and time limits and flags a body shorter than `Content-Length`. HTTP 413 and 504 count as limit hits (`config/dataflows.yaml:42`).
- **Splitting.** `Fetcher.fetch_series` (`fetch.py:302-323`) halves the window on a limit hit and recurses. At `min_slice_periods` (1) it marks the record `unsplittable`.
- **Raw records.** `RawSnapshot.add` (`fetch.py:196-205`) writes each body as `NNN-kind.ext` and records its sha256 in `index.json`. `RawSnapshot.body` (`fetch.py:214-220`) re-checks the sha256 whenever a body is read back.

**On failure:**
- A request that breaks the rule raises `RequestError` before any network call. The CLI does not catch it, so the run stops with a traceback and writes no manifest. In practice the config loader already guarantees the fields.
- An `unsplittable` limit hit or a transport error quarantines the series (`invariants.py:123-129`).
- The manifest's `4_bounded_versioned_fetch` records the number of data requests and splits (`pipeline.py:467-473`).
- **Its `result: fail` is reported but does not by itself set the run status.** The request builder makes that case unreachable.

**Tests:**
- `tests/test_fetch.py:42`: a missing version or bound. This is the Check line.
- `tests/test_fetch.py:48`: `updatedAfter`.
- `tests/test_fetch.py:59`: raw response with URL, time and sha256.
- `tests/test_fetch.py:73` and `:101`: splitting.
- `tests/test_fetch.py:115`: unsplittable quarantines.

### Invariant 5: Codelist resolution

**Rule** (`AGENTS.md:41`):
- Resolve codes against the codelists the pinned DSD references, keyed by `(codelist_id, codelist_version)`, never "latest".
- Codes are the stored values and labels are derived.
- A label change is logged, not treated as a new series.

**What it prevents:**
- **Wrong labels.** Two active versions of one codelist (for example `CL_CPI_MEASURES` 1.1.0 for CPI and 1.0.0 for CPI_Q, `config/dataflows.yaml:95`, `:218`) can give a code different labels. Resolving against "latest" would mislabel one dataflow.
- **A broken series history.** If labels were stored as identity, a label edit would split one series into two.

**Where enforced:**
- `CodelistRegistry` (`codelist.py:33-76`) refuses an empty, `latest`, `*`, `+`, `~` or `all` version (`:13`, `:50-56`), and is loaded only from the DSD response (`:37-42`).
- `store.build_row` (`store.py:66-114`) writes the code in the code column and the label in `*_label`. `series_key` is built from codes only (`store.py:88`).
- `label_changes` (`codelist.py:79-93`) compares the labels with `outputs/store/labels.json` from earlier runs. The changes go to `manifest.label_changes` (`pipeline.py:373-395`).

**On failure:**
- A code not found in the pinned codelist becomes `unresolved code X` in its label column. The run is quarantined and the manifest lists the codes under `5_codelists.unresolved_codes` (`pipeline.py:313-317`, `:474-477`).
- An unversioned lookup raises `UnversionedLookupError`.
- A label change does not fail anything; it is logged.

**Tests:**
- `tests/test_codelist.py:45`: two versions resolve to the DSD-pinned label, and an unversioned lookup is refused.
- `tests/test_codelist.py:63`: a label change is logged and the series key is unchanged.

### Invariant 6: Completeness

**Rule** (`AGENTS.md:42`):
- Require completed transport, successful parsing, matching keys and period bounds, and expected coverage from a recorded basis.
- Count populated and explicitly missing rows separately, and never turn a missing value into zero.
- Quarantine unexplained coverage differences.
- A release-day `NoRecordsFound` leaves availability unresolved.
- Raise an alert against the expected release cadence.

**What it prevents:**
- **A truncated or partial response published as if it were the whole series.** HTTP 200 and a parse are not proof of completeness (`AGENTS.md:30`).
- **Rows from the wrong dataflow, key or period, and duplicates.**
- **Missing values turning into zeros.**
- **A real gap mistaken for a missing value.** `ANA_AGG` has genuinely missing observations marked `OBS_STATUS=m` (`published-table-reconciliation.md` §8 Tier 1 item 1).
- **A release-day "no data yet" treated as a failure, or as "no change".**

**Where enforced** (`check_completeness`, `invariants.py:101-207`):
- The only coverage basis supported is `every_period_in_bounds`; any other basis quarantines (`:111-113`). The basis and its evidence are configured per dataflow and copied to the manifest (`pipeline.py:459-462`).
- A transport outcome other than `completed` quarantines (`:122-130`).
- HTTP 404 with a body containing `NoRecordsFound` sets the series `unresolved` (`:140-147`).
- Any other non-200 status quarantines (`:148-150`).
- CSV parse errors quarantine. So do missing required columns and a body without a trailing newline (`fetch.py:333-360`, `invariants.py:151-158`).
- Each row must:
  - carry `DATAFLOW` equal to `ABS:<id>(<version>)`;
  - have the configured series key;
  - fall inside its request's bounds;
  - not repeat a period.

  Otherwise it quarantines (`:164-179`).
- An empty value with status `m` is counted in `missing_explicit_rows`. An empty value without it quarantines, and so does a non-numeric value (`:180-195`).
- Expected periods not covered by any completed response quarantine. So do covered periods with no row, the "unexplained gaps" (`:200-206`).
- `staleness_alert` (`invariants.py:251-276`) checks the cadence. It is not evaluated for `lf-monthly` and `wpi-quarterly`, whose rule is `not_documented` because the notes record no release lag (`config/dataflows.yaml:398`, `:611`). The manifest says so per series (`pipeline.py:279-283`).

**On failure:**
- A quarantined series makes the run `quarantined` (exit 2).
- An `unresolved` series makes it `unresolved` (exit 3).
- Neither writes data files.
- Per series, the manifest records expected rows, actual rows, populated rows, explicitly missing rows, gap periods and issues (`invariants.py:85-98`).
- A staleness finding is only an alert.

**Tests:**
- `tests/test_completeness.py:72`: wrong-period rows, duplicates and gaps. This is the Check line.
- `tests/test_completeness.py:85`: truncated transport.
- `tests/test_completeness.py:102`: missing rows counted, not zero.
- `tests/test_completeness.py:129`: `NoRecordsFound` is unresolved.

### Invariant 7: Revisions and lineage

**Rule** (`AGENTS.md:43`):
- Identity is (agency, dataflow ID, exact version, full series key).
- A version is not a vintage: record the vintage when known, otherwise "unknown".
- Compare revisions only within one identity.
- A revision is added with its fetch time and never overwrites the earlier value.
- Replaying a snapshot adds no rows.
- A bulk shift within one version is flagged as an in-place rebase.
- Never splice across versions or dataflows; the lineage file is only for warnings and labels.

**What it prevents:**
- **Losing the earlier value** when ABS revises a number.
- **A version change reported as thousands of "revisions".** CPI 1.1.0 to 2.0.0 is a rebase by a factor of about 0.6945 (`abs-series-continuity.md` §5 item 6, line 190; `config/lineage.yaml:8-16`).
- **Double counting when a run is replayed.**
- **A quiet re-referencing within one version** passing as ordinary revisions.
- **A spliced series** that mixes bases without saying so.

**Where enforced:**
- **Store layout.** `RevisionStore` (`revisions.py:157-287`) keys rows on `IDENTITY` (`revisions.py:47`) and the period. The file is append-only: `open("a")` at `revisions.py:282`.
- **Each incoming row is one of:**
  - a **replay**, if its raw sha256 equals the latest stored row's for that identity and period. It writes nothing (`:225-229`).
  - **`new`**.
  - **`revision`**, when the value or status changed.
  - **`metadata`**, when the value and status are the same but a tracked attribute changed. The tracked attributes are `UNIT_MEASURE`, `UNIT_MULT`, `DECIMALS`, `OBS_COMMENT` and `BASE_PERIOD` (`config/dataflows.yaml:653`).
  - **`metadata_baseline`**, written once for rows from a legacy store segment.
  - **unchanged**, which writes nothing (`:236-255`).
- **Rebase detection** (`:257-276`) flags `rebase_suspected` when more than half of an identity's stored periods are value-revised at a near-constant ratio. The tolerance (0.0005) is **proposed, not evidenced**: the notes give the 50% share but no tolerance (`config/dataflows.yaml:629-635`). The config loader accepts only the mode `proposed` (`config.py:29`).
- **Vintage.** Every row is written with `vintage = "unknown"` (`store.py:106`). **The code never knows a vintage.**
- **Lineage.** `_lineage` (`pipeline.py:175-198`) matches the series against `config/lineage.yaml`. It fills `lineage_relation` and adds a `lineage_warnings` entry ending "not spliced". No value is ever read across a link.
- **Schema guard.** A store written under another header is refused before any network call (`pipeline.py:569`, `revisions.py:174-189`). `migrate-store` moves the old file aside, byte for byte.

**On failure.** Nothing here blocks publication:
- Revisions are recorded, which is the purpose of the store.
- `rebase_suspected` is an alert in `manifest.alerts` and `7_revisions.rebase_suspected`. The rows stay ordinary revisions and are never relabelled.
- A store-schema mismatch refuses the run (exit 5).
- A regeneration does not apply the store and reports `7_revisions` as not evaluated (`pipeline.py:71`, `:350-352`).

**Tests:**
- `tests/test_revisions.py:62`: replay adds no rows.
- `tests/test_revisions.py:86`: both values kept.
- `tests/test_revisions.py:106`: another version or dataflow is not a revision.
- `tests/test_revisions.py:149`: bulk shift flagged, not relabelled.
- `tests/test_revisions.py:202`: lineage only labels and warns.

### Invariant 8: Reconciliation

**Rule** (`AGENTS.md:44`):
- Compare compatible periods, vintages, units, adjustments and bases with documented precision and tolerance.
- Classify differences with the taxonomy in `published-table-reconciliation.md` §6.
- If the published table is ahead, record `api_not_yet_updated` and defer.
- Any unclassified comparability problem prevents publication.

**What it prevents:**
- **Publishing a dataset with a known comparability problem that nobody has named.** One example is a series whose stated base contradicts its values.

**What is built.** Only the "every poll, zero downloads" part, Tier 1 item 3 of `published-table-reconciliation.md` §8 (line 746 onward). That is the base-period check on the data the pipeline already holds, plus the gate. **No comparison with a published ABS or RBA table is built.**

Where enforced:
- `check_base` (`invariants.py:297-371`) chooses a check by the dataflow's base mode:
  - **`declared_base`** (CPI monthly, `invariants.py:445-541`):
    - On Original series (`TSEST=10`), the value at the declared base period 2025-09 must equal 100 (`status=verified`). If it does not, the finding is unclassified and blocks.
    - On other series, a value of exactly 100 at another period is a `B1` finding.
    - Keys the notes record as mislabelled (`config/dataflows.yaml:176`) are also `B1` findings.
    - An uncontradicted series that cannot be confirmed from its values is `declared_only`.
    - More than one delivered base code, or a code that differs from the configured one, is an unclassified finding.
  - **`fy_mean_100`** (CPI_Q, WPI, `invariants.py:404-417`). On asserted Original keys, the mean over the reference financial year must equal 100 exactly, in decimal arithmetic. The status stays `not_stated`, because the API states no base. The inferred result goes in the `inferred_base_*` columns. A failure is an unclassified finding.
  - **`cvm_reference_year`** (ANA_AGG, `invariants.py:420-442`). The sum of `M1` over the reference year must equal the sum of its companion `M3` exactly. The status and failure handling are the same as `fy_mean_100`.
  - **`non_index`** (LF). There is no check, and the status is `not_stated`.
  - **Any mode.** A base code delivered where the mode configures none is an unclassified finding (`invariants.py:314-326`).
- `publication_gate` (`invariants.py:544-546`) returns every finding whose `taxonomy` is empty or not in the configured list A1-A9 and B1-B6 (`config/dataflows.yaml:640`).

**On failure:**
- **An unclassified finding blocks.** The run is `quarantined` and `8_reconciliation_gate.blocking` lists the findings (`pipeline.py:490-495`).
- **A classified finding (`B1`) does not block.** The run publishes, and the affected rows carry `base_period_status = quarantined` with the reason in `base_period_note`. That follows the output contract: keep the delivered value, mark it, log it (`AGENTS.md:52`).
- The manifest records `canaries: "not configured in Phase 1 thin slice"` (`pipeline.py:494`).

**Tests:**
- `tests/test_base_and_reconciliation.py:92`: an unclassified finding prevents publication.
- `tests/test_base_and_reconciliation.py:110`: a classified finding does not block.
- `tests/test_new_dataflows.py:391` and `:454`: the `fy_mean_100` and `cvm_reference_year` failures block.

**Not built:**
- The `api_not_yet_updated` rule.
- Any comparison with the published table.
- Any tolerance or precision rule.

See §6.

## 5. Output contract as built

### 5.1 Columns on every row

`row_columns` (`store.py:34-54`) builds the columns from the pinned DSD, in this order:

1. `agency_id`, `dataflow_id`, `dataflow_version`, `dataflow_name`, `series_key`.
2. For each DSD dimension, in DSD order: `<dim>` (the code) and `<dim>_label`.
3. `time_period`, `obs_value`. The value is kept as the delivered string.
4. For each DSD attribute: `<attr>`, plus `<attr>_label` when the attribute is coded. Examples are `obs_status` and `obs_status_label`, `unit_measure`, `decimals`, `base_period`. An empty `base_period` gets the label `not stated in API` (`store.py:99`).
5. `base_period_status`, `base_period_note`.
6. `inferred_base_period`, `inferred_base_method`, `inferred_base_check`. These are present on every dataflow and empty where no check applies (`store.py:25-27`).
7. `vintage` (always `unknown`), `lineage_relation`.
8. `fetched_at_utc`, `raw_record_seq`, `raw_sha256`, `run_id`.

`raw_record_seq` and `raw_sha256` point each row at the exact raw body it came from.

**No `derived_` column exists yet.** The manifest's `derived_columns` is `[]` (`pipeline.py:497`).

### 5.2 `base_period_status`

The four values are set in `invariants.py`. The contract is at `AGENTS.md:49`.

| Value | When |
| :--- | :--- |
| `verified` | `declared_base` mode, Original series, value equals 100 at the declared base period. |
| `declared_only` | `declared_base` mode, non-Original series. The API states a base, no contradiction check fails, and the adjustment does not allow confirming it from the values. |
| `quarantined` | The delivered base is contradicted: 100 at another period, recorded as mislabelled, more than one code, or a code that differs from config. The delivered `base_period` code stays in the row. |
| `not_stated` | The API states no base: `non_index`, `fy_mean_100` and `cvm_reference_year` modes, or no code delivered. An inferred base never goes here, only in `inferred_base_*`. |

### 5.3 Manifest fields

`pipeline.py:398-509`, written for every run:

- **Identification:**
  - `manifest_version`, `run_id`, `mode` (`live` or `regenerate`), `source_run_id`, `generated_at_utc`, `status`.
  - `dataset_title`: official name, `[agency:id(version)]` and scope (`manifest.py:32-33`).
  - `dataflow`: agency, id, version, official name, description, frequency, evidence, `verified_on`.
- **Code and config:**
  - `code_commit`: the sha and whether the working tree was dirty (`manifest.py:14-29`).
  - `config_sha256`.
- **Schedule.** Timezone, poll start, local start time, and whether the run started at or after the poll start.
- **Requests.** `response_formats`, and `requests` with every HTTP attempt: seq, kind, URL, UTC time, outcome, HTTP status, content type, bytes, sha256, raw path, series key, bounds, detail.
- **Raw snapshot.** `raw_snapshot`: the directory, `index.json` and its sha256.
- **Structure.** `structure`: the check result with served versus pinned hashes, served versions, selected version, DSD reference, how the pinned hashes were computed, and the referenced codelists with versions.
- **Coverage.** `expected_coverage`: the basis and its evidence.
- **Series.** `series`: one entry per series with:
  - status, issues, and expected, actual, populated and explicitly missing rows;
  - gap periods and raw records;
  - base status and note, and the inferred-base fields;
  - lineage relation, description, evidence;
  - staleness alert, and whether staleness was evaluated.
- **Invariant results.** `invariants`: results for 1 and 3-8. **Invariant 2 has no run-time entry,** because it is enforced by a test.
- **Derived and inferred values:**
  - `derived_columns`: empty.
  - `inferred_base`: mode, formula and evidence.
- **Warnings and changes.** `lineage_warnings`, `label_changes`, `alerts`.
- **Rights.** `rights_and_attribution`: creator, source title and dataflow, URL, access dates, licence and its URL, scope note, terms, citation guide, modification notice. `product_rights_checked: false` (`manifest.py:36-58`).
- **Outputs.** `outputs`: file paths and their sha256, row count, columns, `content_hash` with its definition and exclusions. Empty when the run is not published.

### 5.4 `run_id`

`run_id` is `YYYYMMDDtHHMMSSz-<6 hex>`: the UTC start time plus 3 random bytes (`pipeline.py:83-85`). An example is `20261204t071512z-a3f09c`.

It names the raw directory and is part of every output file stem, so a row's `run_id` resolves to exactly one manifest.

## 6. Deliberately not built

- **Definition of done item 4: reconciliation canaries** (`AGENTS.md:88`). These would rerun the published-table canaries after a change to parsing, labels, transforms or provenance. There is no canary config and no canary code. The manifest says "not configured in Phase 1 thin slice".
- **Tier 2: release-day check against the ABS `.xlsx` tables** (`published-table-reconciliation.md` §8, line 760). This is also where `api_not_yet_updated` would be recorded. Not built.
- **Tier 3: next-day check against the RBA CSV tables** (line 773), including `config/reconciliation_canaries.yaml`. Not built.
- **Scheduling.** There is no cron or daemon. A run happens when someone invokes the CLI.
- **Vintage tracking.** Always `unknown`.
- **Derived columns.** None.
- **Multi-channel ingestion, C2-C7.** Out of scope for this document. C2-C7 are the ABS time-series Excel files, the Indicator API, the RBA tables, the release calendar and agent tasks. Their design is `docs/spec/ingestion-pipeline.md` v0.2 on `spec/multi-channel-ingestion`. That spec scopes itself to Phase 2 and treats C1 as "defined by the code in `src/absdataapi/`".

## 7. Where the notes and the code differ

- **Evidence that is not on `main`.** The config's evidence for CPI_Q, LF, ANA_AGG and WPI cites the "§11 four-dataflow addendum" of `abs-api-research.md` (for example `config/dataflows.yaml:594`). That addendum exists only on the `feat/phase1-pipeline` copy of the note. `main`'s copy has no such section, and its §11 is "Primary Sources".
- **The §9 sketch.** See the table at the end of §3.
- **The structure check.** `abs-series-continuity.md` §5 item 4 (line 187) says "on any difference, alert and keep fetching the pinned version". The code follows the stricter `AGENTS.md:39` instead: a new version raises an alert, but a changed DSD, attribute set, codelist reference or object hash on the selected version quarantines the run and blocks the fetch.
- **The rebase tolerance.** `abs-series-continuity.md` §5 item 6 gives a >50% share and a "near-constant ratio" with no number. The 0.0005 tolerance is the code's proposal and is labelled `proposed` in config.
- **Invariant 8.** The rule describes classifying differences against published tables. The code classifies only the base-period findings it produces itself (§4, invariant 8).

## 8. Where to look first

1. `AGENTS.md:33-52`: the invariants and the output contract. These are the rules this code follows.
2. `config/dataflows.yaml`: what is fetched, with the evidence for every value. Start with the `cpi-monthly` block (lines 78-202).
3. `src/absdataapi/pipeline.py`: `run_live`, `process_snapshot` and `regenerate`. It is the whole run on one page.
4. `src/absdataapi/invariants.py`: completeness, the base checks and the gate.
5. `src/absdataapi/structure.py` and `src/absdataapi/fetch.py`: what happens before any data is trusted.
6. `src/absdataapi/revisions.py`: the module docstring (lines 1-36) explains the store.
7. `tests/test_pipeline.py:50`: one test that walks the whole output contract.
8. Research background: `abs-api-research.md` §5, §8 and §9; `abs-series-continuity.md` §5 (lines 177-205, item 8 at line 201); `published-table-reconciliation.md` §6 and §8.

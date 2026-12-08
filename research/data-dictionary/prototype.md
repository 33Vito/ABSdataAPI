# data-dict.yaml and data-diff prototype for ABS Data API pulls

Authoring metadata: Coding Bot (Claude Opus 5.5), task item 82 for Chief Bot item 81, branch `research/data-dictionary-prototype`, 2026-12-09; updated by Coding Bot (Claude Opus 5.5), task items 89 and 90 for Chief Bot item 88, branch `feat/data-dictionary`, 2026-12-09. Status: **prototype (proposed design)**. It is not part of the Phase 1 publication gate, and by decision never will be (§0, decision 3).

## 0. Decided behaviour (Tony, 2026-12-09)

This section describes how the code on `feat/data-dictionary` behaves. Where §1 to §6 below describe the first prototype (a dict regenerated on every run), §0 wins; those sections are kept as the record of what was first built and run.

| # | Decision | What the code does now | Where |
| :--- | :--- | :--- | :--- |
| 1 | Typed Parquet **view** beside the string Parquet, **published by the pipeline** (follow-up decision, 2026-12-09: "Add it to published outputs") | Every published run (live `run` and offline `regenerate`, both through `pipeline.process_snapshot`) writes `{stem}.typed.parquet` next to `{stem}.parquet`, from the string Parquet just written. The manifest lists it as `outputs.files.typed_parquet` (path, sha256) and describes it in `outputs.typed_view` (`status: written`, typed column types, null rule). It is not part of `content_hash`, whose definition and inputs are unchanged, and the string CSV/Parquet bytes are unchanged (checked against a pre-change run with a fixed clock and run id: same CSV, Parquet and `content_hash` sha256). A failure to write it never blocks or changes publication: the file is written to a temporary name and renamed, so a failure leaves no file; the manifest says `outputs.typed_view: {status: not_written, error}`; nothing is added to `alerts`. A snapshot copies the published file, bytes unchanged, as `data.typed.parquet` (`meta.json` `typed_view.source: published`); only a run published before this change gets the view derived in the snapshot. `regenerate` compares the rebuilt typed view with the live one as tables without the non-deterministic fields (`run_id` is a row column, so the bytes differ) and prints `typed_view_equal`; a `False` fails the regeneration like a `content_hash` mismatch, and so does any one-sided result (the live run wrote a typed file and the rebuild did not, or the reverse), a recorded live file that is missing, or a typed file Arrow cannot read; only a live run published before the typed view existed (no `outputs.typed_view` record, `None`) is not compared. The view itself: `obs_value` is `decimal128(38, 12)`, every other column stays a string, and every `""` becomes a real null. The published CSV/Parquet, their string columns and `content_hash` inputs are untouched (`pipeline.py`, `store.py` unchanged). A separate file was chosen over added columns because added columns would change the published Parquet and its column list. Decimal rather than float: it keeps the delivered digits exactly, so `104.91` never diffs as `104.91000000000000369`. Scale 12 is above the most decimals the live pulls delivered (LF 8, CPI 4; §0.2 runs), and precision 38 leaves 26 integer digits (largest live value: 14818.56773245, LF). A value that needs more scale raises `TypedViewError`, never a rounding; the manifest then records the view as not written, and the snapshot records that and checks the string Parquet instead | `typedview.py`, `pipeline.process_snapshot`, `snapshots._typed_view` |
| 2 | Dict **seeded once**, curated by hand, committed; runs only check | `absdataapi seed --dataflow D --run-id R` writes `config/data-dict/D.yaml` from a published run's raw structure response and rows, and refuses to overwrite an existing file without `--force` (exit 7). The seed holds no per-pull text in the dataset or data columns: no retrieval time, run id, request URLs, row count, data hash or observed value range (`obs_value.range` is open, `[-.inf, .inf]`, with prose). The one exception is the `examples` of the four per-pull provenance columns (`fetched_at_utc`, `raw_record_seq`, `raw_sha256`, `run_id`): they are taken from the seeding run, each column's description says so ("The examples come from the seeding run."), and later runs never rewrite them, so they cause no dict diff. A column with no value in the seeding run gets codelist labels as examples (marked as such) or a `todo`, never an invented example. `run --snapshot` and `snapshot` never write a dict: they copy the curated file, bytes unchanged, into the snapshot and record its path and sha256 in `meta.json` | `datadict.seed`, `__main__._seed`, `snapshots.snapshot_run` |
| 3 | Check and data-diff are **monitor/report only** | `run --snapshot` returns the run's own exit code whatever the snapshot, check or diff finds, and a snapshot exception is printed to stderr, not raised. Nothing is written to the manifest or its `alerts`. Tests: `test_a_failing_check_still_publishes_and_raises_no_alert`, `test_a_snapshot_error_does_not_change_the_run_exit_code` | `__main__.main` (`run`) |
| 4 | Identical re-poll ⇒ **"no changes"** | The verdict is "no changes" only when the RevisionStore added no row for the new run (all rows `replayed` via a matching `raw_sha256`, or `unchanged`), the keyed table diff with per-pull provenance ignored is empty, and the dict diff is empty. `content_hash` is never used for it: it covers `fetched_at_utc` and differs on every live pull. With a curated dict, the `dict_edit(details)` seen in the first prototype is gone. Test: `test_identical_pulls_differing_only_in_run_id_and_fetch_time_report_no_changes` | `snapshots.diff_snapshots`, `store_counts` |
| 5 | Label fix | The closed-schema rule is data-dict CLI 0.0.3 error **Q-1-18**, not S64 [command + output: `data-dict validate-spec` on a dict with a top-level `bogus:` key printed `Error[Q-1-18]: An object may only contain the properties its schema defines.`, 2026-12-09] | §1.1, `tests/test_datadict.py` |

Also changed (found later):

- Snapshots are ordered by their run's last retrieval time, then name. Run ids carry a second-resolution timestamp plus a random suffix, so two runs within one second sorted wrongly by name and picked the wrong "previous" snapshot (`snapshots.list_snapshots`).
- The seed wrote `''` as the example of a label column that was empty in the seeding run (`decimals_label` in CPI, `obs_status_label` in LF). Fixed in `datadict._label_column` and `_coded_column`.
- `design.md` gave the closed-schema rule as `S60`–`S62`; fixed to Q-1-18 there as well.

### 0.1 Commands

```sh
python -m absdataapi run --dataflow cpi-monthly                 # publish once
python -m absdataapi seed --dataflow cpi-monthly --run-id <id>  # once: writes config/data-dict/cpi-monthly.yaml
# curate config/data-dict/cpi-monthly.yaml by hand, commit it
python -m absdataapi run --dataflow cpi-monthly --snapshot      # every run: publish, then check + diff (report only)
uvx --from data-dict-yaml data-dict validate-data <snapshot>/data-dict.yaml   # official check of the typed view
```

The curated dict's `tables[].source.parquet` is `data.typed.parquet`, so the copy inside a snapshot resolves to that snapshot's typed view. `--dict PATH` overrides the default `CONFIG_DIR/data-dict/DATAFLOW.yaml`. `absdataapi regenerate` is unrelated: it rebuilds a pipeline run from its raw snapshot offline.

Snapshot layout (`outputs/snapshots`, gitignored):

```
{data_dir}/{agency}-{dataflow}-{version}/{run_id}/
  data.parquet          the run's published Parquet, bytes unchanged
  data.typed.parquet    the run's published typed view, bytes unchanged (decision 1)
  data-dict.yaml        byte copy of the curated dict the run was checked against
  meta.json             requests, manifest path+sha256, data sha256, content_hash (recorded, not
                        used for the verdict), typed view types, dict path+sha256, check result,
                        RevisionStore counts, code commit
  diff-from-previous.md when a previous snapshot exists
```

### 0.2 Live record on this branch

Environment: macOS, Python 3.12 venv. Code commit `1f5a7a8` (`code_commit.dirty=false` in each manifest below). Seeding runs used `4442264` (same pipeline; the LF dict was re-seeded with the working tree that became `1f5a7a8`). `$S` is a session scratch directory outside the repo; no data is committed.

```sh
python -m absdataapi --outputs $S/out run --dataflow cpi-monthly                                   # seed run
python -m absdataapi --outputs $S/out seed --dataflow cpi-monthly --run-id 20261208t173444z-41833f
# hand curation of config/data-dict/cpi-monthly.yaml, commit 1f5a7a8
python -m absdataapi --outputs $S/out run --dataflow cpi-monthly --snapshot                        # C1
python -m absdataapi --outputs $S/out run --dataflow cpi-monthly --snapshot                        # C2
# same for lf-monthly: seed run 20261208t173523z-f9a093, then L1 and L2
```

| Run | Run id | Requests (HTTP) | Rows | content_hash | RevisionStore (new / replayed) | Check vs curated dict | Exit |
| :--- | :--- | :--- | ---: | :--- | :--- | :--- | :--- |
| CPI seed | 20261208t173444z-41833f | versions, structure, data ×2: all 200 | 62 | 19dcacd3fcc2… | 62 / 0 | (no snapshot) | 0 |
| CPI C1 | 20261208t173655z-018420 | same, all 200 | 62 | 8eaa13f5b1f1… | 0 / 62 | pass, 0 errors, 0 warnings | 0 |
| CPI C2 | 20261208t173656z-7e60c6 | same, all 200 | 62 | 6d6acf8ae17f… | 0 / 62 | pass, 0 errors, 0 warnings | 0 |
| LF seed | 20261208t173523z-f9a093 | versions, structure, data ×3: all 200 | 72 | 0a44321be66c… | 72 / 0 | (no snapshot) | 0 |
| LF L1 | 20261208t173657z-7210ba | same, all 200 | 72 | 942c77b2e84d… | 0 / 72 | pass | 0 |
| LF L2 | 20261208t173659z-7decab | same, all 200 | 72 | bc5197892553… | 0 / 72 | pass | 0 |

Every run was published with no manifest alerts. `content_hash` differs on every pull of identical data, as expected, and the verdict ignores it.

C2 console output (abridged):

```
run_id=20261208t173656z-7e60c6 status=published
dict=config/data-dict/cpi-monthly.yaml dict_sha256=e57f9695e7cb12c8acc81d6f9eeaa4dee8e6d53ab5ae54907736c5066ff0f87b
typed_view=data.typed.parquet
check=pass file=data.typed.parquet errors=0 warnings=0 (report only)
previous_snapshot=$S/out/snapshots/abs-cpi-2.0.0/20261208t173655z-018420
> table_key([series_key, time_period], basis: declared)
revision_store_added=0 replayed=62 unchanged=0
diff_verdict=no changes
```

LF L2 gave the same verdict (`replayed=72`, `diff_verdict=no changes`, dict sha256 `6a945ced733de696ac71f9f20b4489a512f9788e39419e161f341854cdb2464d`). The `table_key(...)` line is the diff's header (data-diff grammar), not a change.

Official data-dict CLI on the typed view (`uvx --from data-dict-yaml data-dict <cmd> <snapshot>/data-dict.yaml`, `data-dict 0.0.3`):

| Snapshot | validate-spec | validate-meta | validate-data |
| :--- | :--- | :--- | :--- |
| CPI C2 | `ok`, exit 0 | `ok`, exit 0 | `ok`, exit 0 |
| LF L2 | `ok`, exit 0 | `ok`, exit 0 | `ok`, exit 0 |

This closes the §3.4 failures: M01 on `obs_value` (now `decimal128(38, 12)` against `number(quantity)`) and D04 on `""` in enum columns (now null; CPI C2 typed view has 33 null `obs_status` of 62 rows).

Offline: `.venv/bin/python -m pytest -q` → `253 passed, 1 deselected`; `.venv/bin/ruff check` → `All checks passed!`; `.venv/bin/mypy` → `Success: no issues found in 28 source files` [@ 1f5a7a8].

### 0.2.1 Typed view as a published output (task item 90)

Decision (Tony, 2026-12-09, verbatim): "Add it to published outputs". Code commit `1be79ec` (`code_commit.dirty=false` in both manifests). The C2 output above predates it: the snapshot line is now `snapshot_typed_view=... source=published`, and `run` prints the published `typed_view=` path and sha256.

```sh
python -m absdataapi --outputs $S/out90 run --dataflow cpi-monthly --snapshot   # T1, then again: T2
python -m absdataapi --outputs $S/out90 regenerate --dataflow cpi-monthly --run-id 20261208t175318z-f39053
```

| Run | Run id | Requests (HTTP) | Rows | Typed file sha256 (manifest `outputs.files.typed_parquet`) | `outputs.typed_view` | Check | Diff | Exit |
| :--- | :--- | :--- | ---: | :--- | :--- | :--- | :--- | :--- |
| T1 | 20261208t175318z-f39053 | 4 × 200 | 62 | 8a30d1264a53… | written, `obs_value: decimal128(38, 12)` | pass on `data.typed.parquet` | (first snapshot) | 0 |
| T2 | 20261208t175319z-f3c8cc | 4 × 200 | 62 | 0846bab98330… | written, same | pass on `data.typed.parquet` | `revision_store_added=0 replayed=62`, `diff_verdict=no changes` | 0 |

Both runs published with `alerts: []`. Each snapshot's `data.typed.parquet` is byte-identical to the run's published `*.typed.parquet` (`cmp`). Regeneration of T1 (offline, exit 0): `hashes_equal=True`, `index_sha256_equal=True config_sha256_equal=True`, `typed_view_equal=True`. The rebuilt typed file's sha256 (`ce1c07f0f6a6…`) differs from T1's because `run_id` is a row column and a rebuild has its own run id; the comparison leaves `run_id` out, as `content_hash` does. With the same run id the bytes match (`test_regeneration_with_the_same_run_id_reproduces_the_typed_file_bytes`).

String outputs unchanged: a fixture run with a fixed clock and run id gave the same CSV sha256 (`133211632ea4…`), Parquet sha256 (`4d38dbd67c84…`) and `content_hash` (`f2e9221ea73a…`) at `882c40f` (before) and with this change.

Offline: `.venv/bin/python -m pytest -q` → `262 passed, 1 deselected`; `ruff check .` → `All checks passed!`; `mypy` → `Success: no issues found in 29 source files` [@ 1be79ec]. New tests: `tests/test_typed_view.py`.

### 0.3 Open items

- The curated dicts were seeded on 2026-12-08 UTC with no ABS release since, so a real revision between two checked runs has only been simulated (`test_second_snapshot_diffs_a_revision_against_the_same_curated_dict`).
- CPI's `CL_DECIMALS(1.0.0)` came with codes in the live structure response but no `DECIMALS` value on any row; the curated `decimals_label` examples are codelist labels and say so.
- A curated dict goes stale when the DSD or a referenced codelist version changes. The structure check (invariant 3) quarantines that run before the snapshot step, so the check never runs against a stale dict silently; re-seeding with `--force` and carrying the hand edits over is manual.
- Final location of this write-up (§6 Q4) and the spec placement (§6 Q6) are still open.
- The typed view is published, but no consumer outside the data-dict check reads it yet (the spec's storage layout, `docs/spec/ingestion-pipeline.md` §4.3, now lists it); whether downstream users should read it in place of the string Parquet is not decided.
- Only `cpi-monthly` and `lf-monthly` have curated dicts. Other dataflows record `check=skipped` until seeded.

## First prototype findings (2026-12-08 run, superseded where §0 says so)

1. A working prototype is built on top of the C1 pipeline. It generates a `data-dict.yaml` for each published run, validates rows against it, stores a snapshot (Parquet, dict and meta.json), and diffs two snapshots. The diff covers schema, rows by key, value revisions and dictionary changes. [path: `src/absdataapi/datadict.py`, `datadiff.py`, `snapshots.py` @ 44ee378]
2. It ran against the real ABS Data API for CPI 2.0.0 (three pulls) and LF 1.0.0 (one pull). Every request returned HTTP 200, every run was published, and each pull passed validation against its own dict and against the previous dict. [command + output in §3]
3. The generated dicts pass the official `data-dict validate-spec` (CLI 0.0.3), so the format is the real tidyverse spec and not an imitation. [command + output in §3.4]
4. The official `validate-meta` and `validate-data` fail on two real gaps in the pipeline's Parquet output. `obs_value` is stored as a Parquet string. Absent attribute values are written as `""`, not null. These are owner decisions (§6). The prototype's own validator treats `""` as null and checks numbers on the strings.
5. The diff found a real, non-obvious behaviour. When only the request window changes, `base_period_note` changes on 22 rows of the trimmed-mean series while `base_period_status` does not. The base-check note depends on the request window. [§3.3]
6. A perturbed copy shows that every drift class the task names is detected: added and dropped columns, an unknown code, an added row, two value revisions, and codes added, removed and relabelled in the dict. [§3.5]
7. Plug-in point: after `process_snapshot` publishes, as a non-blocking step (`absdataapi run --snapshot`). Phase 2 should feed its dict diff to the spec's agent task A4, "Structural change digest". [§2.3]
8. Offline: 243 tests pass (10 of them new), and ruff and mypy strict pass. No new dependencies.

## 1. What the references do, and what was copied or adapted

Sources read on 2026-12-09:

- tidyverse/data-dict [checked: https://github.com/tidyverse/data-dict `README.md`, `schema.yaml`, `site/spec.md`, `site/validate.md`, `site/dev-validation.md` @ 2c3a0814 (commit date 2026-11-26), read 2026-12-09].
- hadley/data-diff [checked: https://github.com/hadley/data-diff `README.md` and the `design.md` outline @ d28e2396 (commit date 2026-11-19), read 2026-12-09].
- The video https://www.youtube.com/watch?v=KcjzCG9B2UY was not watched [unverified]. Nothing here relies on it.

### 1.1 data-dict (copied in spirit and in format)

| data-dict idea | In this prototype | Copied or adapted |
| :--- | :--- | :--- |
| A single YAML file. `$version: 0.1.0`, `$learn_more`, dataset `name`/`label`/`description`/`details`/`origin`/`version`, `tables[].source.parquet`, `columns[]` | Same keys. First prototype: generated per run. Now: seeded once (`seed`), curated, committed (§0) | **Copied.** The official CLI accepts it (`validate-spec: ok`) |
| Types: `enum` with `values` map, `string` with `examples`, `number(quantity)` with `units` and `range` | Dimension and attribute codes become `enum` over the DSD-pinned codelist (code → ABS label). `obs_value` becomes `number(quantity)`. Labels and provenance are `string` | **Copied**, mapped from SDMX |
| `constraints: [primary_key, required]` | `series_key` + `time_period` form the primary key. Dimensions and identity columns are `required` | **Copied** |
| `examples`: 5 evenly spaced sorted unique values | Same rule (`_examples`, `datadict.py:44`) | **Copied** |
| A single-table dataset is described at the top level (S16) | Done | **Copied** |
| `version: {hash: …}` identifies the data | First prototype: hash of rows excluding per-pull provenance columns. **Removed** by decision 2: a curated dict is not tied to one pull; snapshots record the dict's sha256 instead | **Not used** (§0) |
| Closed schema: unknown keys are errors (CLI error Q-1-18) | Fixed ABS provenance (DSD and codelist versions, licence) goes into dataset `details` and column `details` as text, not into extra keys. Per-pull provenance (request URLs, retrieval times, hashes) stays in each run's manifest and the snapshot's `meta.json`; `details` only points there | **Adapted** to stay spec-valid |
| `validate-meta` / `validate-data` with codes M01–M05 and D01–D09; error vs warning | Own Python validator. It uses the same codes for the checks it implements: M01, M02, M03 (warning), D01, D02, D04. Since §0 it checks the typed view, and the official CLI passes on the same file | **Adapted.** It has no Rust CLI dependency; on the string Parquet it treats `""` as null |
| `assert` expressions in SQL/R/Python, `relationships`, `glossary`, HTML render, LSP | Not used | **Not copied** (beyond a prototype) |

### 1.2 data-diff (vocabulary copied, inference left out)

| data-diff idea | In this prototype | Copied or adapted |
| :--- | :--- | :--- |
| Summary lines: `table_key(...)`, `col_add`, `col_drop`, `col_edit`, `row_add`, `row_drop`, `row_edit(rows, changes, columns)` | Same line grammar (`TableDiff.lines`, `datadiff.py:37`) | **Copied** |
| `row_edit` groups rows by the set of changed columns | Same grouping (`diff_tables`, `datadiff.py:77`) | **Copied** |
| `--key` declared, or guessed, or row position | Always declared: the dict's `primary_key` | **Adapted**: SDMX identity is known, so guessing adds risk and no value |
| Renames, swaps, reorders, fan-out, parsimony solver, hints, UI | Not implemented. Output columns are fixed by the DSD, so a column change is reported as add or drop | **Not copied** |
| Ignore nothing | Per-pull provenance columns (`run_id`, `fetched_at_utc`, `raw_record_seq`, `raw_sha256`) are left out of cell comparison | **Added** |
| Not in data-diff: comparing two dictionaries | `dict_edit`, `dict_col_add/drop`, `dict_col_edit` (type, constraints, units), `codes_add/drop/relabel`, `dict_col_doc` (prose, range) | **Added** |
| Not in data-diff: validating the new pull against the old contract | `validate(new vs old dict)` lines in the diff | **Added** (data-dict validation applied across time) |

## 2. Design

### 2.1 Formats

> Superseded by §0 (decisions 1, 2 and 4). This subsection records the first prototype.

On-disk snapshot, under a configurable data dir (default `outputs/snapshots`, gitignored) [`snapshots.py:1-14`]:

```
{data_dir}/{agency}-{dataflow}-{version}/{run_id}/
  data.parquet          copy of the run's published Parquet, bytes unchanged
  data-dict.yaml        data-dict spec 0.1.0, generated from the structure response + rows
  meta.json             requests (URL, UTC time, HTTP status, sha256), manifest path+sha256,
                        data sha256, rows, columns, Parquet types, content_hash, data_hash
                        (+ excluded columns), dict sha256, validation results, code commit
  diff-from-previous.md written by `run --snapshot` / `snapshot` when a previous snapshot exists
```

Run ids start with a UTC timestamp, so directory order is time order.

The dict's `version.hash` is the first 12 hex digits of a data hash. It uses the pipeline's `store.content_hash`, but with config's `non_deterministic_fields` plus `fetched_at_utc`, `raw_record_seq` and `raw_sha256` excluded [`snapshots.py:40`]. The pipeline's own `content_hash` excludes only `run_id`, so it changes on every pull even when the data is identical. This was observed live (§3.1, pulls L1 and L2: `content_hash` c19ad424… vs 4fd3050c…, while the dict version stayed the same).

### 2.2 Modules

> First prototype. Now: `datadict.seed` replaces `generate` (no `data_hash`), `snapshots.snapshot_run` takes the curated dict path and copies the run's published typed view, and `typedview.py` is new; the pipeline publishes the typed view (§0, decision 1).

| Module | Role | Reuses |
| :--- | :--- | :--- |
| `datadict.py` | `generate(structure_body, dsd, rows, columns, manifest, data_hash)` → dict; `dump`/`load`; `validate(doc, rows, columns)` → `Problem` list; `summary` | `structure.Dsd`/`Component` (DSD-pinned codelists, invariant 5), manifest fields |
| `datadiff.py` | `diff_tables` (keyed row/column diff), `diff_dicts`, `render_report` (markdown) | none |
| `snapshots.py` | `snapshot_run` (manifest + raw structure + Parquet → snapshot, validating against its own and the previous dict); `diff_snapshots`; `list_snapshots` | `pipeline.stem_for`, `fetch.RawSnapshot` (verifies the raw body sha256), `structure.parse_dsd`, `store.content_hash` |
| `__main__.py` | CLI: `run --snapshot [--data-dir]`, `snapshot --dataflow --run-id`, `validate --dict --data`, `diff OLD NEW [--report]` | existing parser |

No new dependencies: pyyaml and pyarrow were already present. No literals from `config/` were added to `src/`; the existing `test_src_has_no_config_literals` caught three on the first try, and they were removed.

### 2.3 Where it plugs into the pipeline and the Phase 2 spec

> Steps 1 and 2 of the first prototype below are superseded by §0: a snapshot no longer generates a dict, and checks the typed view against the curated dict only. The stage (after publication, report only) is unchanged.

```
run_live → fetch_live (structure check, invariant 3) → process_snapshot (invariants 4–8)
   └─ status == published → outputs/data/{stem}.parquet + manifest
        └─ [prototype] snapshot_run            # absdataapi run --snapshot
             1. generate data-dict.yaml from the run's raw structure response + rows
             2. validate rows vs own dict (generator sanity) and vs previous dict (contract drift)
             3. store snapshot
             4. diff vs previous snapshot → diff-from-previous.md
```

- Stage: after publication (`pipeline.py:332`, `if status == PUBLISHED`), next to the revision store. It reads only files already written (manifest, raw snapshot, Parquet), so it never touches the network and works the same after `regenerate`. Wiring: `__main__.py:94` (`run --snapshot`) and `_snapshot`/`_diff` at `__main__.py:131` and `:151`.
- It does not block publication. Check and diff results go to `meta.json` and the report only. Decided 2026-12-09 (§0, decision 3): this stays report only; a check failure never quarantines a run and the diff is not wired into alerts.
- Phase 2 spec: the dict diff is the input that agent task **A4 "Structural change digest"** needs ("Diff of dataflow/DSD/codelist snapshots") [`docs/spec/ingestion-pipeline.md:275`]. The table diff gives reconciliation (§6.1) a readable revisions view between two C1 runs. For Phase 2 channels (C2 Excel, C5 RBA CSV), the same `validate`/`diff_tables` work on any rows with a declared key. Only `generate` is SDMX-specific.
- Relation to invariant 3: the pipeline already quarantines on DSD or codelist hash changes before fetch. The dict diff adds a human-readable view of what changed (codes added, removed or relabelled) at the level of output columns.

## 3. What was run against the real API, and what came back

> First prototype run (commit 787916d, dict regenerated per run). The run on the decided behaviour is §0.2.

Environment: macOS, Python 3.12.8 venv (`uv venv .venv && uv pip install -e '.[dev]'`). Live runs used commit **787916d** (`code_commit.dirty=false` in every manifest). The diff reports in §3.3 to §3.5 were rendered by the working tree that became **44ee378**, which only changes `render_report` (multi-line `details` shown line by line). `$S` = a session scratch directory outside the repo, so no data is committed.

### 3.1 Three CPI pulls and one LF pull

```sh
python -m absdataapi --outputs $S/out run --dataflow cpi-monthly --snapshot            # L1
python -m absdataapi --outputs $S/out run --dataflow cpi-monthly --snapshot            # L2
# L3: copy of config/ with both cpi-monthly series start_period 2024-04 -> 2025-01
python -m absdataapi --config $S/cfg/dataflows.yaml --outputs $S/out run --dataflow cpi-monthly --snapshot
python -m absdataapi --outputs $S/out run --dataflow lf-monthly --snapshot             # L4
```

| Pull | UTC start | Run id | Requests (HTTP) | Rows per series (status) | Rows | dict version | Validation: own / previous dict |
| :--- | :--- | :--- | :--- | :--- | ---: | :--- | :--- |
| L1 CPI 2.0.0, 2024-04..2026-10 | 2026-12-08T16:47:25Z | 20261208t164725z-4ea6b2 | versions 200, structure 200, data 200 ×2 | 1.10001.10.50.M 31, 1.999902.20.50.M 31 (complete) | 62 | 8593ba7ee951 | pass 0/0 / none |
| L2 CPI, same window | 16:47:28Z | 20261208t164728z-8ee120 | same, all 200 | 31, 31 (complete) | 62 | 8593ba7ee951 | pass / pass 0 errors 0 warnings |
| L3 CPI, 2025-01..2026-10 | 16:47:29Z | 20261208t164729z-32665b | same, all 200 | 22, 22 (complete) | 44 | 9ab83c0bcd20 | pass / pass |
| L4 LF 1.0.0, 2024-11..2026-10 | 16:47:32Z | 20261208t164732z-b87a6e | versions, structure, data ×3, all 200 | M13.3.1599.20.AUS.M 24, M13.3.1599.10.AUS.M 24, M3.3.1599.20.AUS.M 24 (complete) | 72 | 26c1be49ba5e | pass / none |

Key console output (L2, abridged) [command above + output]:

```
run_id=20261208t164728z-8ee120 status=published
content_hash=4fd3050c562bf478bd5e6c7c0fc77c613bd0be30eb185bab10f1109738810c0b
snapshot=$S/out/snapshots/abs-cpi-2.0.0/20261208t164728z-8ee120
dict_sha256=ed80ad1123c8037e1704dd27ff47e3096392a03fb05242d4cfc0a2a0b4d1a6b4 rows=62
validate_own_dict=pass errors=0 warnings=0
previous_snapshot=$S/out/snapshots/abs-cpi-2.0.0/20261208t164725z-4ea6b2
validate_previous_dict=pass errors=0 warnings=0
> table_key([series_key, time_period], basis: declared)
> dict_edit(details)
```

The L1 `content_hash` was c19ad4240feb…. L2 differed (4fd3050c562b…) although no row value changed. That is why the dict version uses its own data hash (§2.1).

### 3.2 Generated dict (CPI, excerpt)

The CPI dict has 630 lines and the LF dict 519. The size comes mostly from the full `values` maps of the partial codelists, for example `index` from `CL_CPI_INDEX(1.0.0)`.

```yaml
$version: 0.1.0
$learn_more: https://data-dict.tidyverse.org/
name: abs-cpi-2.0.0
label: Consumer Price Index (CPI) [ABS:CPI(2.0.0)], monthly
description: 'Dataset: CPI. The Consumer Price Index (CPI) measures changes in the price of a ''basket'' ...'
details: |
  - Source: ABS Data API, dataflow `ABS:CPI(2.0.0)`, DSD `ABS:CPI(2.0.0)`.
  - Retrieved (UTC): 2026-12-08T16:46:09.027989Z to 2026-12-08T16:46:12.145386Z; run `20261208t164609z-9e119a`.
  - Data requests:
    - https://data.api.abs.gov.au/rest/data/ABS,CPI,2.0.0/1.10001.10.50.M?format=csv&startPeriod=2024-04&endPeriod=2026-10 (HTTP 200)
    - https://data.api.abs.gov.au/rest/data/ABS,CPI,2.0.0/1.999902.20.50.M?format=csv&startPeriod=2024-04&endPeriod=2026-10 (HTTP 200)
  - Codelists: `CL_BASE_PERIOD(1.1.0)`, `CL_CPI_INDEX(1.0.0)`, `CL_CPI_MEASURES(1.1.0)`, ...
  - Grain: one row per (series_key, time_period); 62 rows.
  - Licence: CC BY 4.0; creator: Australian Bureau of Statistics.
origin: src/absdataapi/pipeline.py
version:
  hash: ...
tables:
- name: observations
  source:
    parquet: data.parquet
  columns:
  - name: series_key
    type: string
    constraints: [primary_key]
  - name: tsest
    label: Adjustment Type
    type: enum
    values: {'10': Original, '20': Seasonally Adjusted, '30': Trend, '40': Sensitivity Upper, '50': Sensitivity Lower}
    details: SDMX dimension `TSEST`, codelist `ABS:CL_TSEST(1.0.0)`. Position 3 in the series key.
    constraints: [required]
  - name: obs_value
    label: Observation Value
    type: number(quantity)
    details: SDMX measure `OBS_VALUE`, declared text type `Double`. Read with `unit_measure` and `unit_mult`.
    units: Index Numbers
    range: [96.17, 108.917]
```

The excerpt is from the first exploratory pull (20261208t164609z-9e119a, an earlier scratch dir, made before the data-hash change), with flow-style lists added for brevity. Labels such as "Adjustment Type" and "Observation Value" come from concept schemes in the live structure response; the committed test fixture has none. For LF, units differ by series, so `units` is omitted and `details` says "Units differ by series: Number; Percent."

### 3.3 Diff L2 → L3 (a real window change)

```sh
python -m absdataapi diff $S/out/snapshots/abs-cpi-2.0.0/20261208t164728z-8ee120 \
                          $S/out/snapshots/abs-cpi-2.0.0/20261208t164729z-32665b --report $S/diff-l2-l3.md
```

```
> table_key([series_key, time_period], basis: declared)
> row_drop(rows: 18)
> row_edit(rows: 22, changes: 22, columns: [base_period_note])
> dict_edit(details)
> dict_edit(version)
> dict_col_doc(obs_value, range)
```

The report shows 18 dropped rows (2024-04..2024-12 for both series), as expected. It also shows this, which was not expected:

```
| 1.999902.20.50.M | 2025-01 | base_period_note | equals 100 at ['2024-04'] | notes record the base label as wrong |
```

`base_period_status` does not appear in the diff, so it stayed the same. This is consistent with `check_base` returning a different quarantine reason once 2024-04 is outside the window [inferred from `invariants.py` `check_base`, not probed further]. In the dictionary diff, `details` shows the changed request URLs (`startPeriod=2024-04` → `2025-01`) and the row count (62 → 44), line by line.

L1 → L2 (same window, 3 s apart) gave only `table_key(...)` and `dict_edit(details)`: the retrieval-time line changed, no rows or values changed, and the version was unchanged.

### 3.4 Conformance with the official data-dict CLI

```sh
uvx --from data-dict-yaml data-dict --version        # data-dict 0.0.3
uvx --from data-dict-yaml data-dict validate-spec|validate-meta|validate-data <snapshot>/data-dict.yaml
```

| Snapshot | validate-spec | validate-meta | validate-data |
| :--- | :--- | :--- | :--- |
| CPI L2 | `ok`, exit 0 | exit 1: `error[M01] … obs_value … number(quantity) … the data is string` | exit 1: M01 as before; `error[D04]` obs_status "has 33 values outside the allowed set (``…)"; `error[D04]` decimals "has 62 values outside …(``…)" |
| LF L4 | `ok`, exit 0 | exit 1: M01 obs_value | exit 1: M01; `error[D04]` 72 values `""` outside an enum |

The prototype validator gives `pass` for the same files (`absdataapi validate --dict … --data …` → `result=pass errors=0 warnings=0`). The difference is deliberate and documented in `datadict.py:1-15`. The pipeline writes every column as a Parquet string (`store.py:147`) and writes `""` for an absent value. data-dict reads `""` as a value and checks physical types.

### 3.5 Real pull vs a deliberately perturbed copy

The perturbation script was kept in scratch, not in the product. It copies L2's snapshot and changes it as follows:

- adds 0.2 to the original-series values for 2026-09 and 2026-10;
- appends a row with `tsest=99`;
- drops `vintage` and adds `obs_note`;
- in the dict: adds `tsest` code `60`, relabels `20`, and removes `index` code `1144`.

```sh
python -m absdataapi validate --dict $OLD/data-dict.yaml --data $S/perturbed/cpi-perturbed/data.parquet
error[M02] vintage: described in the dictionary, absent (1)
warning[M03] obs_note: in the data, not in the dictionary (1)
error[D04] tsest: value outside enum (unknown code) (1) e.g. 99
result=fail errors=2 warnings=1          # exit 6

python -m absdataapi diff $OLD $S/perturbed/cpi-perturbed --report $S/perturbed/diff.md
> table_key([series_key, time_period], basis: declared)
> col_add(obs_note)
> col_drop(vintage)
> row_add(rows: 1)
> row_edit(rows: 2, changes: 2, columns: [obs_value])
> codes_add(tsest, n: 1)
> codes_drop(index, n: 1)
> codes_relabel(tsest, n: 1)
```

Report excerpt:

```
| 1.10001.10.50.M | 2026-09 | obs_value | 104.34 | 104.54 | 0.20 |
| 1.10001.10.50.M | 2026-10 | obs_value | 104.91 | 105.11 | 0.20 |
- `tsest` code `20` relabelled: `Seasonally Adjusted` -> `Seasonally adjusted (relabelled)`
```

The first perturbation used `tsest=30`. It was not flagged, because `30` (Trend) is a real code in the live partial `CL_TSEST(1.0.0)`. A codelist code is not proof that data exists, which matches AGENTS.md invariant 1. The prototype checks membership in the codelist, not whether data exists for the code.

### 3.6 Offline checks

```sh
.venv/bin/pytest -q          # 243 passed, 1 deselected (live marker)   [@ 44ee378]
.venv/bin/mypy               # Success: no issues found in 27 source files
.venv/bin/ruff check         # All checks passed!
```

The 10 new tests in `tests/test_datadict.py` run offline through the existing `FakeTransport` and committed fixtures. No new fixture files were added. They cover:

- the generated dict uses only spec keys;
- snapshot contents;
- each validation class (D04, M01, D01, D02, M02, M03);
- the table diff (add, drop, edit grouping, ignore list, type edit, refusal of duplicate keys);
- the dict diff (codes added and relabelled, constraints, columns);
- a second snapshot diffs a revision;
- identical data keeps the dict version;
- the CLI `snapshot`, `validate` and `diff`;
- the multi-line report.

The baseline before this work was 233 passed.

## 4. Limits

- Not yet tested on a real ABS release between two pulls. All pulls were made on 2026-12-08 UTC, with no CPI or LF release in between, so real revisions were only simulated (§3.5). The next monthly release is the real test.
- The validator implements six data-dict checks. It does not implement `assert` expressions, `unique` on non-key columns, foreign keys, or the S-level spec checks; the official CLI covers those.
- Resolved by §0: `validate-meta` and `validate-data` now pass on the typed view (§0.2). They still fail on the string Parquet, which is unchanged by decision.
- Resolved by §0: the dict is no longer regenerated per pull. It is seeded once and curated, so nothing in it changes between pulls and hand edits are never overwritten.
- Codelist `values` come from `detail=referencepartial`, so they hold the codes the API returns for this dataflow, not the whole codelist. A code that is valid but absent from the partial list would show as D04.
- The diff loads both pulls into memory (fine for bounded C1 pulls of 10²–10³ rows). It refuses duplicate keys, so a pull should be validated before it is diffed.
- The snapshot copies the Parquet. It does not dedupe across snapshots, and it does not prune.
- Not covered by "Definition of done" item 3 (offline rebuild hash equality) for the snapshot itself. The snapshot is built only from files on disk, but no `regenerate`-style hash comparison was run for it.
- No `pytest -m live` test was added for the snapshot path. The live record is the manual run in §3.

## 5. Evidence summary

| Claim | Evidence |
| :--- | :--- |
| Generated dict is valid data-dict 0.1.0 | `data-dict validate-spec` exit 0 on CPI and LF (§3.4) |
| Live pulls published, HTTP 200 | manifests of the four runs (§3.1), commit 787916d, `dirty=false` |
| Pipeline `content_hash` changes between identical pulls | L1 c19ad424… vs L2 4fd3050c…, diff shows no row change (§3.1) |
| `base_period_note` depends on the request window | L2 → L3 diff (§3.3); the cause is inferred, not probed |
| Parquet stores `obs_value` as a string and absent values as `""` | `store.py:147` (`pa.string()`), data-dict M01/D04 output (§3.4) |
| Video content | [unverified]: not watched |

## 6. Open questions (for Tony or the Design and Research bots)

Q1, Q2 and Q3 were decided on 2026-12-09 (§0, decisions 1, 3 and 2). Q4, Q5 and Q6 are still open.

1. **Typed Parquet and nulls.** *Decided (decision 1: separate typed view, string Parquet unchanged; §0).* Original question: Should published Parquet keep strings (decimal fidelity, current design), or write `obs_value` as a Parquet decimal and absent attributes as null, so that the official `data-dict validate-meta` and `validate-data` pass unchanged? An alternative is to keep strings and declare `obs_value: string`, which loses `number(quantity)`, `units` and `range`.
2. **Gate or monitor?** *Decided (decision 3: monitor/report only; §0).* Original question: Should a validation error against the previous dict (an unknown code, a missing column) quarantine the run, raise a manifest alert, or only be reported (the prototype does this)? Invariant 3 already quarantines on structure hash changes before fetch.
3. **Generated or curated dict?** *Decided (decision 2: seeded once, curated, committed; runs only check; §0).* Original question: The prototype regenerates the dict each pull. data-dict's model is a human- and agent-curated file. One option: commit a curated `data-dict.yaml` per dataflow under `config/`, regenerate a draft per pull, and diff the draft against the curated file.
4. **Write-up location.** This file is at `research/data-dictionary/prototype.md` as the task asked. README "Naming and placement" puts research material under `docs/research/`, and the top-level `research/` directory is not in README's layout. Design Bot owns README, so README was not changed. Decide the final path.
5. **Window-dependent `base_period_note`** (§3.3). Is it intended that the quarantine reason text changes with `startPeriod`? If the note is part of the output contract, a pure window change produces 22 "changed values" in every diff.
6. **Spec placement.** Should `docs/spec/ingestion-pipeline.md` §8 list `snapshot`, `validate` and `diff` as Phase 2 CLI additions, and should §7 A4 name the dict diff as its input? Not edited here; the spec has its own owner and review.

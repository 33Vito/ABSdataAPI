# ABS Release & Refresh Diff Report — Mocked Examples

> **Status:** Mocked report format prototype for [`design.md`](design.md#6-designing-the-abs-release--refresh-diff-report-monitor-how-shit-changed).
> **Data note:** Series keys, codelist labels, base-period sums (`2,680,025` / `2,788,754`), and baseline values come from `config/dataflows.yaml`, `tests/fixtures/`, and `docs/research/`. Post-refresh scenarios (`2026-11`, `2026-Q4` CVM roll, `LF` typed Parquet migration, and `12:05` pending poll) are **`[mocked scenario data]`** illustrating how the report presents real ABS change patterns.
> **Authoring metadata:** Drafted by Design Bot (`2026-12-09`) for Chief Bot item 81.

---

## Scenario 1: Routine Monthly Release Refresh (`ABS:CPI(2.0.0)`) `[mocked scenario data]`

### Band 1 — Verdict & Action

| Field | Value |
| :--- | :--- |
| **Verdict** | **READY WITH 1 STANDING KNOWN DEFECT (`B1`) — 0 new blockers** |
| **Dataset** | `Consumer Price Index (CPI) [ABS:CPI(2.0.0)], monthly` |
| **Comparing** | `20261204t055114z-642631` (prior published) -> `20261224t011500z-a19c04` (candidate, `2026-12-24 12:15 AEDT`) |
| **Summary** | `+2` new observations (`2026-11`) · `3` routine SA revisions · `0` metadata changes · `0` label diffs · `114` run-stamp cells suppressed |

> **What happened:** The November 2026 monthly CPI release arrived (`2` new rows) and ABS revised the prior `3` months of Seasonally Adjusted Trimmed Mean (`obs_status: "" -> "r"`).
> **What it means:** Structure hashes, completeness, and Original base `2025-09 = 100` all passed. The standing `B1` mismatch on `1.999902.20.50.M` (`BASE_PERIOD=25` vs `2024-04 = 100`) is unchanged since `2026-12-04`.
> **What to do next:** Safe to promote for headline CPI tracking. Keep excluding `base_period_status = 'quarantined'` when comparing levels across base years.

---

### Band 2 — ABS Domain Summary

1. **Structural & Dictionary Gate**
   - Served versions (`GET /dataflow/ABS/CPI/all`): `["1.1.0", "2.0.0"]` — matches pin `2.0.0`; no `CEASED` prefix.
   - DSD + 9 codelist SHA-256 hashes: **MATCH** (`0` drift). `labels.json`: `0` label edits.
   - `data-dict validate-meta` + `validate-data`: **`0` errors**, `4` open `todo` warnings (`obs_value` string typing, `obs_status` empty-string encoding, and `2` upstream `BASE_PERIOD` defects).
2. **New Observations Added (`+2` rows)**
   - `1.10001.10.50.M` (All groups CPI, Original): `2026-11` = `105.12` (`obs_status: ""`, `base_period_status: verified`) `[mocked]`
   - `1.999902.20.50.M` (Trimmed Mean, SA): `2026-11` = `109.1840` (`obs_status: ""`, `base_period_status: quarantined` [standing B1]) `[mocked]`
3. **Value Revisions (`3` cells in `1.999902.20.50.M` — `rebase_suspected: false`, share `3/31 = 9.7% <= 50%`)**

   | Series Key | Period | Old Value | New Value | Δ | Δ % | Status (`old -> new`) |
   | :--- | :--- | ---: | ---: | ---: | ---: | :--- |
   | `1.999902.20.50.M` | `2026-08` | `108.1102` | `108.1410` | `+0.0308` | `+0.03%` | `"" -> "r"` |
   | `1.999902.20.50.M` | `2026-09` | `108.5419` | `108.5504` | `+0.0085` | `+0.01%` | `"" -> "r"` |
   | `1.999902.20.50.M` | `2026-10` | `108.917` | `108.9285` | `+0.0115` | `+0.01%` | `"" -> "r"` |

4. **Tracked SDMX Metadata & Standing Defects**
   - Tracked attributes (`unit_measure`, `unit_mult`, `decimals`, `obs_comment`, `base_period`): **`0` changes** (`revision_kind = metadata: 0`).
   - Standing known defect (**collapsed**): `B1` on `1.999902.20.50.M` — `BASE_PERIOD=25` contradicts `2024-04 = 100` (`config/dataflows.yaml` `known_mislabelled`, logged `2026-12-04`).
   - Phase 2 cross-channel parity (`C1` vs `C2`/`C5`): *not yet active in Phase 1*.

---

### Band 3 — Provenance-Filtered `data-diff` Evidence

Why projection is applied by default:

```text
Suppressed run-instance provenance (4 cols x 62 matched rows = 248 cell diffs hidden):
  fetched_at_utc, raw_record_seq, raw_sha256, run_id
```

Projected `data-diff` CLI trace (exact grammar, `--key agency_id,dataflow_id,dataflow_version,series_key,time_period`):

```text
> table_key([agency_id, dataflow_id, dataflow_version, series_key, time_period], basis: declared)
> row_add(rows: 2)
> row_edit(rows: 3, changes: 6, columns: [obs_value, obs_status, obs_status_label])
```

*(Note: `obs_status_label` flips `"" -> "revised"` alongside `obs_status: "" -> "r"`, yielding `3` revised observations across `3` columns -> `9` cells if label columns are included, or `6` core cells with `*_label` filtered.)*

---

## Scenario 2: Silent In-Place CVM Rebase (`ABS:ANA_AGG(1.0.0)`) `[mocked scenario data]`

*Grounded in `docs/research/abs-series-continuity.md` F8 (`FY 2023-24 = 2,680,025`) and `config/dataflows.yaml:506-529` (`FY 2024-25 = 2,788,754`).*

### Band 1 — Verdict & Action

| Field | Value |
| :--- | :--- |
| **Verdict** | **BLOCKED — QUARANTINED (`inferred_base` check failed + `rebase_suspected`)** |
| **Dataset** | `Australian National Accounts Key Aggregates [ABS:ANA_AGG(1.0.0)], quarterly` |
| **Comparing** | `20261201t070000z-11aa22` (`FY 2023-24` CVM base) -> `20261204t070948z-88bb33` (`FY 2024-25` CVM base) `[mocked prior snapshot vs live 2026-12-04 pin]` |
| **Summary** | `0` version bump (`1.0.0` unchanged) · `100%` of `M1.GPM` quarters shifted (`ratio ~1.0235`) · `inferred_base` failed `FY 2023-24` and matched `FY 2024-25` |

> **What happened:** ABS rolled the annual Chain Volume Measure (CVM) reference year forward under unchanged `ANA_AGG(1.0.0)`, rescaling historical `M1.GPM` dollar levels by `~1.0235x`.
> **What it means:** `sum(M1.GPM.10.AUS.Q) == sum(M3.GPM.10.AUS.Q)` no longer holds on `FY 2023-24` (`diff = +61,970`) and now holds identically on `FY 2024-25` (`2,788,754 == 2,788,754`). Mixing prior and new vintages corrupts dollar levels.
> **What to do next:**
> 1. Confirm the CVM reference-year roll in the ABS National Accounts release note.
> 2. Update `config/dataflows.yaml` (`ana-agg-quarterly.base_invariant` -> `FY 2024-25`, `2024-Q3..2025-Q2`, plus `verified_on` & probe evidence).
> 3. Update `data-dict.yaml` `details` note and re-run `absdataapi run ana-agg-quarterly`.

### Band 2 — Collapsed Rebase Card (Replacing 18+ Raw Cell Rows)

| Identity | Revised Share | Mean Ratio | Prior Base Check (`FY 2023-24`) | Candidate Match (`FY 2024-25`) | Action |
| :--- | ---: | ---: | :--- | :--- | :--- |
| `ABS:ANA_AGG(1.0.0) M1.GPM.10.AUS.Q` | `9 / 9` (`100%`) | `1.023512` (`basis: proposed`) | **FAIL** (`diff = +61,970`) | **MATCH** (`sum M1 = sum M3 = 2,788,754`) | Quarantined |
| `ABS:ANA_AGG(1.0.0) M1.GPM.20.AUS.Q` | `9 / 9` (`100%`) | `1.023498` (`basis: proposed`) | `not_stated` (SA series) | Paired flow rolled with Original | Quarantined |
| `ABS:ANA_AGG(1.0.0) M3.GPM.10.AUS.Q` | `1 / 9` (`11.1%`) | — | Current-price companion | Ordinary latest-quarter revision only | Retained |

### Band 3 — Projected `data-diff` CLI Trace

Because we pass explicit `--key`, `data-diff` **never** hides the change under `table_regenerate()`:

```text
> table_key([agency_id, dataflow_id, dataflow_version, series_key, time_period], basis: declared)
> row_edit(rows: 19, changes: 19, columns: [obs_value])
```

---

## Scenario 3A: Pipeline Schema & Cleaning Migration (`ABS:LF(1.0.0)`) `[mocked scenario data]`

*Illustrates Hadley's three-way diff workflow (`code + data-dict.yaml + data-diff`) when upgrading Phase 1 `pa.string()` Parquet to a typed curated Parquet schema (`obs_value: Decimal128`, `"" -> null` for absent attributes).*

| Field | Value |
| :--- | :--- |
| **Verdict** | **SCHEMA MIGRATED — `0` NUMERIC VALUE CHANGES** |
| **Dataset** | `Labour Force [ABS:LF(1.0.0)], monthly` (`72` rows across `3` keys, `2024-11..2026-10`) |
| **Key check** | `4.86483265` (`M13.3.1599.20.AUS.M`, `2026-10`) stayed numerically exact across `Utf8 -> Decimal128(18, 8)` |

> **What happened:** The curated Parquet writer retyped `obs_value` from string to `Decimal128(18, 8)`, retyped `fetched_at_utc` to UTC timestamp, and converted empty string `""` placeholders on `obs_status` and `obs_comment` to Arrow `null`.
> **What it means:** Thanks to `data-diff`'s cross-type exact decimal comparison, all `72` observation values match with **zero precision loss**. `data-dict validate-data` now validates numeric `range` and strict `enum` membership on `obs_status`.
> **What to do next:** Review the code diff, `data-dict.yaml` diff (removing 2 `todo`s), and `data-diff` schema summary together, then approve migration.

Projected `data-diff` CLI trace:

```text
> table_key([agency_id, dataflow_id, dataflow_version, series_key, time_period], basis: declared)
> col_edit(obs_value, type: Utf8 -> "Decimal128(18, 8)")
> col_edit(fetched_at_utc, type: Utf8 -> "Timestamp(Microsecond, Some(\"UTC\"))")
> col_edit(obs_status, obs_status_label, obs_comment, rows: 72, changes: 216)
```

*(Note: `obs_value` shows a type-only `col_edit` with **zero** `changes:` because every decimal string parsed to the identical exact rational! `obs_status`/`obs_comment` show `"" -> null` across the `72` rows because `data-diff` distinguishes `""` from `null` intentionally.)*

---

## Scenario 3B: Release-Day API Lag (`404 NoRecordsFound`) `[mocked scenario data]`

| Field | Value |
| :--- | :--- |
| **Verdict** | **PENDING — RELEASE NOT YET ON BETA API (`status = unresolved`)** |
| **Dataset** | `Consumer Price Index (CPI) [ABS:CPI(2.0.0)], monthly` (`2026-12-24 12:05 AEDT`) |
| **Summary** | `2` slices returned `HTTP 404 NoRecordsFound` for `2026-11`; `0` observations written; prior snapshot untouched |

> **What happened:** At `12:05 AEDT` on release day, the ABS Data API returned `404 NoRecordsFound` for `2026-11` (the ABS website lifts embargo at `11:30`, while Beta Data API propagation lags variably).
> **What it means:** No data was deleted or turned into zero, and the previous published snapshot remains intact. (In Phase 2 cross-channel checks, if ABS Excel `C2` already has `2026-11`, this state maps to `api_not_yet_updated` and suppresses false history diffs.)
> **What to do next:** Pipeline keeps polling inside the release-day window. Escalate to `stale` only if missing past `2` business days (or `> 1` release cycle).

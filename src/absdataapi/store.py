"""Output rows, CSV and Parquet writers, and the regeneration content hash.

Codes are stored as delivered; verbatim labels go in paired *_label columns.
Values are kept as delivered strings. The content hash covers every row field
except those config lists as non-deterministic.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from absdataapi.codelist import CodelistRegistry, UnknownCodeError
from absdataapi.config import CsvConfig, DataflowConfig
from absdataapi.structure import Component, Dsd

NOT_STATED = "not stated in API"
# Written on every row of every dataflow, empty where no inferred-base check applies, so
# the output schema does not depend on the configured base mode.
INFERRED_BASE_COLUMNS = ("inferred_base_period", "inferred_base_method", "inferred_base_check")


def _col(component_id: str) -> str:
    return component_id.lower()


def row_columns(dsd: Dsd, csv_cfg: CsvConfig) -> list[str]:
    cols = ["agency_id", "dataflow_id", "dataflow_version", "dataflow_name", "series_key"]
    for dim in dsd.dimensions:
        cols += [_col(dim.id), f"{_col(dim.id)}_label"]
    cols += ["time_period", "obs_value"]
    for attr in dsd.attributes:
        cols.append(_col(attr.id))
        if attr.codelist is not None:
            cols.append(f"{_col(attr.id)}_label")
    cols += [
        "base_period_status",
        "base_period_note",
        *INFERRED_BASE_COLUMNS,
        "vintage",
        "lineage_relation",
        "fetched_at_utc",
        "raw_record_seq",
        "raw_sha256",
        "run_id",
    ]
    return cols


def _label(registry: CodelistRegistry, comp: Component, code: str, empty: str) -> str:
    if code == "":
        return empty
    try:
        return registry.resolve(comp, code)
    except UnknownCodeError:
        return f"unresolved code {code}"


def build_row(
    flow: DataflowConfig,
    dsd: Dsd,
    registry: CodelistRegistry,
    csv_cfg: CsvConfig,
    obs: dict[str, str],
    *,
    base_attribute: str,
    base_status: str,
    base_note: str,
    inferred_base: tuple[str, str, str] = ("", "", ""),
    lineage_relation: str,
    fetched_at_utc: str,
    raw_record_seq: int,
    raw_sha256: str,
    run_id: str,
) -> dict[str, str]:
    row: dict[str, str] = {
        "agency_id": flow.agency,
        "dataflow_id": flow.id,
        "dataflow_version": flow.version,
        "dataflow_name": dsd.dataflow_name,
        "series_key": ".".join(obs[d.id] for d in dsd.dimensions),
    }
    for dim in dsd.dimensions:
        row[_col(dim.id)] = obs[dim.id]
        row[f"{_col(dim.id)}_label"] = _label(registry, dim, obs[dim.id], "")
    row["time_period"] = obs[csv_cfg.time_column]
    row["obs_value"] = obs[csv_cfg.value_column]
    for attr in dsd.attributes:
        value = obs.get(attr.id, "")
        row[_col(attr.id)] = value
        if attr.codelist is not None:
            empty = NOT_STATED if attr.id == base_attribute else ""
            row[f"{_col(attr.id)}_label"] = _label(registry, attr, value, empty)
    row.update(
        {
            "base_period_status": base_status,
            "base_period_note": base_note,
            **dict(zip(INFERRED_BASE_COLUMNS, inferred_base, strict=True)),
            "vintage": "unknown",
            "lineage_relation": lineage_relation,
            "fetched_at_utc": fetched_at_utc,
            "raw_record_seq": str(raw_record_seq),
            "raw_sha256": raw_sha256,
            "run_id": run_id,
        }
    )
    return row


def sort_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return sorted(rows, key=lambda r: (r["series_key"], r["time_period"]))


def content_hash(rows: list[dict[str, str]], columns: list[str], exclude: tuple[str, ...]) -> str:
    """sha256 over sorted rows as canonical JSON lines, without the excluded fields."""
    kept = [c for c in columns if c not in exclude]
    digest = hashlib.sha256()
    for row in sort_rows(rows):
        line = json.dumps(
            [[c, row.get(c, "")] for c in kept], ensure_ascii=False, separators=(",", ":")
        )
        digest.update(line.encode("utf-8") + b"\n")
    return digest.hexdigest()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path: Path, rows: list[dict[str, str]], columns: list[str]) -> None:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(sort_rows(rows))
    path.write_text(buf.getvalue(), encoding="utf-8")


def write_parquet(path: Path, rows: list[dict[str, str]], columns: list[str]) -> None:
    ordered = sort_rows(rows)
    schema = pa.schema([(c, pa.string()) for c in columns])
    table = pa.table({c: [r.get(c, "") for r in ordered] for c in columns}, schema=schema)
    pq.write_table(table, path)


def outputs_summary(paths: dict[str, Path]) -> dict[str, Any]:
    return {kind: {"path": str(p), "sha256": file_sha256(p)} for kind, p in paths.items()}

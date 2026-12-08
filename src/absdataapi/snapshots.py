"""Snapshot store for published runs, and the diff between two snapshots. Prototype.

Layout under a configurable data dir (default `outputs/snapshots`, gitignored):

    {data_dir}/{agency}-{dataflow}-{version}/{run_id}/
        data.parquet     copy of the run's published Parquet (bytes unchanged)
        data-dict.yaml   dictionary generated from the run's structure response and rows
        meta.json        provenance: requests, fetch times, hashes, validation results

Run ids start with a UTC timestamp, so sorting the directory names orders snapshots in
time. A snapshot is written only from a published run: it reads the run's manifest, raw
structure response and Parquet, and never calls the network.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from absdataapi import datadict, datadiff
from absdataapi.config import Config, DataflowConfig
from absdataapi.fetch import RawSnapshot
from absdataapi.pipeline import PUBLISHED, stem_for
from absdataapi.store import content_hash
from absdataapi.structure import parse_dsd

DATA_FILE = "data.parquet"
DICT_FILE = "data-dict.yaml"
META_FILE = "meta.json"
SNAPSHOT_VERSION = 1
# Provenance columns that differ on every pull by construction (fetch time, raw response
# identity). With config's non-deterministic fields they are left out of the dictionary's
# data `version` hash and out of value comparison in a diff.
VOLATILE_PER_PULL = ("fetched_at_utc", "raw_record_seq", "raw_sha256")


def per_pull_columns(config: Config) -> tuple[str, ...]:
    return tuple(dict.fromkeys(config.non_deterministic_fields + VOLATILE_PER_PULL))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_parquet(path: Path) -> tuple[list[str], list[dict[str, Any]], dict[str, str]]:
    table = pq.read_table(path)
    types = {f.name: str(f.type) for f in table.schema}
    return list(table.column_names), table.to_pylist(), types


def flow_dir(data_dir: Path, flow: DataflowConfig) -> Path:
    return data_dir / "-".join(
        p.lower().replace("_", "-") for p in (flow.agency, flow.id, flow.version)
    )


def list_snapshots(data_dir: Path, flow: DataflowConfig) -> list[Path]:
    root = flow_dir(data_dir, flow)
    if not root.exists():
        return []
    return sorted(p for p in root.iterdir() if (p / META_FILE).exists())


@dataclass
class SnapshotResult:
    path: Path
    meta: dict[str, Any]
    previous: Path | None


def snapshot_run(
    config: Config, flow_name: str, outputs: Path, run_id: str, data_dir: Path
) -> SnapshotResult:
    """Generate the dictionary for a published run, validate, and store the snapshot.

    The rows are validated against their own dictionary (a sanity check of the generator)
    and against the previous snapshot's dictionary (the contract: drift since last pull).
    """
    flow = config.dataflow(flow_name)
    manifest_path = outputs / "data" / f"{stem_for(flow, run_id)}.manifest.json"
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != PUBLISHED:
        raise ValueError(f"run {run_id} is {manifest.get('status')}; only published runs snapshot")
    raw = RawSnapshot.open(outputs / "raw" / run_id)
    structure = [r for r in raw.records if r.kind == "structure" and r.http_status == 200]
    if not structure:
        raise ValueError(f"run {run_id} has no structure response in its raw snapshot")
    body = raw.body(structure[-1])
    dsd = parse_dsd(body, flow.agency, flow.id, flow.version)
    parquet = Path(manifest["outputs"]["files"]["parquet"]["path"])
    columns, rows, types = read_parquet(parquet)

    data_hash = content_hash(
        [{c: "" if v is None else str(v) for c, v in r.items()} for r in rows],
        columns,
        per_pull_columns(config),
    )
    doc = datadict.generate(
        body, dsd, rows, columns, manifest, source_parquet=DATA_FILE, data_hash=data_hash
    )
    previous = list_snapshots(data_dir, flow)
    prev = previous[-1] if previous else None
    target = flow_dir(data_dir, flow) / run_id
    target.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(parquet, target / DATA_FILE)
    (target / DICT_FILE).write_text(datadict.dump(doc), encoding="utf-8")

    own = datadict.validate(doc, rows, columns)
    against_prev: dict[str, Any] | None = None
    if prev is not None:
        prev_doc = datadict.load(prev / DICT_FILE)
        against_prev = {
            "previous_run_id": prev.name,
            **datadict.summary(datadict.validate(prev_doc, rows, columns)),
        }
    fetched = sorted(str(r.get("fetched_at_utc")) for r in manifest.get("requests") or [])
    meta: dict[str, Any] = {
        "snapshot_version": SNAPSHOT_VERSION,
        "run_id": run_id,
        "dataflow": manifest.get("dataflow"),
        "dataset_title": manifest.get("dataset_title"),
        "retrieved_utc": {
            "first": fetched[0] if fetched else None,
            "last": fetched[-1] if fetched else None,
        },
        "requests": [
            {k: r.get(k) for k in ("kind", "url", "fetched_at_utc", "http_status", "sha256")}
            for r in manifest.get("requests") or []
        ],
        "manifest": {"path": str(manifest_path), "sha256": _sha256(manifest_path)},
        "data": {
            "file": DATA_FILE,
            "sha256": _sha256(target / DATA_FILE),
            "rows": len(rows),
            "columns": columns,
            "parquet_types": types,
            "content_hash": (manifest.get("outputs") or {}).get("content_hash"),
            "data_hash": data_hash,
            "data_hash_excludes": list(per_pull_columns(config)),
        },
        "dict": {"file": DICT_FILE, "sha256": _sha256(target / DICT_FILE)},
        "validation": {
            "against_own_dict": datadict.summary(own),
            "against_previous_dict": against_prev,
        },
        "code_commit": manifest.get("code_commit"),
    }
    (target / META_FILE).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return SnapshotResult(target, meta, prev)


@dataclass
class SnapshotDiff:
    table: datadiff.TableDiff
    dicts: datadiff.DictDiff
    validation: list[datadict.Problem]
    report: str


def diff_snapshots(old: Path, new: Path, ignore: tuple[str, ...]) -> SnapshotDiff:
    """Diff two snapshot dirs: rows by the old dictionary's primary key, then the dicts."""
    old_doc, new_doc = datadict.load(old / DICT_FILE), datadict.load(new / DICT_FILE)
    old_cols, old_rows, _ = read_parquet(old / DATA_FILE)
    new_cols, new_rows, _ = read_parquet(new / DATA_FILE)

    def types(doc: dict[str, Any]) -> dict[str, str]:
        return {str(c["name"]): str(c["type"]) for c in datadict.table_columns(doc) if "type" in c}

    table = datadiff.diff_tables(
        old_rows,
        new_rows,
        old_cols,
        new_cols,
        datadict.primary_key(old_doc),
        ignore=ignore,
        old_types=types(old_doc),
        new_types=types(new_doc),
    )
    dicts = datadiff.diff_dicts(old_doc, new_doc)
    problems = datadict.validate(old_doc, new_rows, new_cols)

    def meta(path: Path) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads((path / META_FILE).read_text(encoding="utf-8"))
        return loaded

    om, nm = meta(old), meta(new)
    report = datadiff.render_report(
        f"Data diff: {new_doc.get('name')}",
        table,
        dicts,
        validation=[p.line() for p in problems],
        context={
            "old": f"`{old}` (run {om.get('run_id')}, retrieved {om['retrieved_utc']['last']})",
            "new": f"`{new}` (run {nm.get('run_id')}, retrieved {nm['retrieved_utc']['last']})",
        },
    )
    return SnapshotDiff(table, dicts, problems, report)

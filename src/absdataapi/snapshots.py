"""Snapshot store for published runs, the check against the curated dict, and the diff.

Prototype (proposed design), with the owner's decisions of 2026-12-09 applied:

- The data dictionary is curated and committed (`config/data-dict/<dataflow>.yaml`,
  seeded once by `absdataapi seed`). A snapshot never generates one. It copies the
  curated file, bytes unchanged, and records its path and sha256.
- Validation and the diff are monitor/report only. They never change a run's publication
  status or exit code, and they are not written into the manifest or its alerts.
- "No changes" follows the design's rule: the RevisionStore result recorded in the new
  run's manifest (rows replayed via a matching raw_sha256, or unchanged) and the keyed
  table diff with per-pull provenance projected out. `content_hash` is never used for it,
  because it covers `fetched_at_utc` and so differs on every live pull.

Layout under a configurable data dir (default `outputs/snapshots`, gitignored):

    {data_dir}/{agency}-{dataflow}-{version}/{run_id}/
        data.parquet        copy of the run's published Parquet (bytes unchanged)
        data.typed.parquet  copy of the run's published typed view (bytes unchanged):
                            decimal obs_value, real nulls (typedview.py). A run published
                            before the typed view was a pipeline output gets it derived here.
        data-dict.yaml      copy of the curated dict the run was checked against, if any
        meta.json           provenance: requests, hashes, dict path+sha256, check result,
                            RevisionStore counts

Snapshots are ordered by their run's last retrieval time (`list_snapshots`). A snapshot
reads the run's manifest and Parquet, and never calls the network.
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
from absdataapi.pipeline import PUBLISHED, stem_for
from absdataapi.typedview import NOT_WRITTEN, NULLS, WRITTEN, publish_typed_view

DATA_FILE = "data.parquet"
TYPED_FILE = datadict.TYPED_SOURCE
DICT_FILE = "data-dict.yaml"
META_FILE = "meta.json"
CURATED_DIR = "data-dict"
SNAPSHOT_VERSION = 3
# Provenance columns that differ on every pull by construction (fetch time, raw response
# identity). With config's non-deterministic fields they are left out of value comparison
# in a diff.
VOLATILE_PER_PULL = ("fetched_at_utc", "raw_record_seq", "raw_sha256")
# RevisionStore counts that mean the store added a row (anything but replayed/unchanged).
STORE_ADDITIONS = ("new", "revised", "metadata_revised", "metadata_baseline")
NO_CHANGES = "no changes"
CHANGES = "changes"


def per_pull_columns(config: Config) -> tuple[str, ...]:
    return tuple(dict.fromkeys(config.non_deterministic_fields + VOLATILE_PER_PULL))


def curated_dict_path(config_path: Path, dataflow: str) -> Path:
    """Where the committed dictionary for a dataflow entry lives: next to the config."""
    return config_path.parent / CURATED_DIR / f"{dataflow}.yaml"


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
    """Snapshots oldest first, by the last retrieval time of their run, then by name.

    Run ids carry a second-resolution timestamp and a random suffix, so two runs within
    one second would not sort in time by name alone.
    """
    root = flow_dir(data_dir, flow)
    if not root.exists():
        return []

    def when(path: Path) -> tuple[str, str]:
        meta = json.loads((path / META_FILE).read_text(encoding="utf-8"))
        return (str((meta.get("retrieved_utc") or {}).get("last") or ""), path.name)

    return sorted((p for p in root.iterdir() if (p / META_FILE).exists()), key=when)


def load_manifest(config: Config, flow_name: str, outputs: Path, run_id: str) -> dict[str, Any]:
    flow = config.dataflow(flow_name)
    path = outputs / "data" / f"{stem_for(flow, run_id)}.manifest.json"
    manifest: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    manifest["_path"] = str(path)
    return manifest


def store_counts(manifest: dict[str, Any]) -> dict[str, Any]:
    """Totals of the RevisionStore reports in a run's manifest (invariant 7)."""
    section = (manifest.get("invariants") or {}).get("7_revisions") or {}
    totals = dict.fromkeys((*STORE_ADDITIONS, "unchanged", "replayed"), 0)
    for rep in section.get("reports") or []:
        for k in totals:
            totals[k] += int(rep.get(k) or 0)
    return {
        "result": section.get("result"),
        **totals,
        "added": sum(totals[k] for k in STORE_ADDITIONS),
    }


def _typed_view(manifest: dict[str, Any], target: Path) -> dict[str, Any]:
    """Put the run's typed view in the snapshot and describe where it came from.

    The published typed file is copied, bytes unchanged. A run whose manifest says the
    typed view was not written gets none (the check then reads the string Parquet). A run
    published before the typed view was a pipeline output has no `outputs.typed_view`;
    only then is the view derived here from the copied string Parquet.
    """
    outputs = manifest.get("outputs") or {}
    record = outputs.get("typed_view")
    published = (outputs.get("files") or {}).get("typed_parquet")
    if record is not None and record.get("status") == WRITTEN and published:
        shutil.copyfile(Path(published["path"]), target / TYPED_FILE)
        sha = _sha256(target / TYPED_FILE)
        if sha != published.get("sha256"):
            (target / TYPED_FILE).unlink()
            return {
                "file": None,
                "source": "published",
                "error": f"published typed file sha256 {sha} differs from the manifest's "
                f"{published.get('sha256')}",
            }
        return {
            "file": TYPED_FILE,
            "source": "published",
            "published_path": published["path"],
            "typed_columns": record.get("typed_columns"),
            "nulls": record.get("nulls", NULLS),
            "sha256": sha,
        }
    if record is not None:
        return {
            "file": None,
            "source": "published",
            "error": f"{record.get('status', NOT_WRITTEN)}: {record.get('error')}",
        }
    derived = publish_typed_view(target / DATA_FILE, target / TYPED_FILE)
    if derived["status"] != WRITTEN:
        return {"file": None, "source": "derived in snapshot", "error": derived["error"]}
    return {
        "file": TYPED_FILE,
        "source": "derived in snapshot (the run predates the published typed view)",
        "typed_columns": derived["typed_columns"],
        "nulls": derived["nulls"],
        "sha256": _sha256(target / TYPED_FILE),
    }


@dataclass
class SnapshotResult:
    path: Path
    meta: dict[str, Any]
    previous: Path | None


def snapshot_run(
    config: Config,
    flow_name: str,
    outputs: Path,
    run_id: str,
    data_dir: Path,
    dict_path: Path | None,
) -> SnapshotResult:
    """Store a published run's Parquet, typed view and curated dict, and check the rows.

    `dict_path` is the committed dictionary; when it is None or absent, the snapshot is
    stored and the check is recorded as skipped. The result never changes the run.
    """
    flow = config.dataflow(flow_name)
    manifest = load_manifest(config, flow_name, outputs, run_id)
    manifest_path = Path(manifest.pop("_path"))
    if manifest.get("status") != PUBLISHED:
        raise ValueError(f"run {run_id} is {manifest.get('status')}; only published runs snapshot")
    parquet = Path(manifest["outputs"]["files"]["parquet"]["path"])
    previous = list_snapshots(data_dir, flow)
    prev = previous[-1] if previous else None
    target = flow_dir(data_dir, flow) / run_id
    target.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(parquet, target / DATA_FILE)

    typed = _typed_view(manifest, target)

    dict_meta: dict[str, Any]
    check: dict[str, Any]
    if dict_path is not None and dict_path.exists():
        shutil.copyfile(dict_path, target / DICT_FILE)
        dict_meta = {
            "file": DICT_FILE,
            "curated_path": str(dict_path),
            "sha256": _sha256(target / DICT_FILE),
        }
        checked = target / (TYPED_FILE if typed.get("file") else DATA_FILE)
        columns, rows, _ = read_parquet(checked)
        doc = datadict.load(target / DICT_FILE)
        check = {
            "checked_file": checked.name,
            **datadict.summary(datadict.validate(doc, rows, columns)),
        }
    else:
        dict_meta = {"file": None, "curated_path": str(dict_path) if dict_path else None}
        check = {"result": "skipped", "reason": "no curated dictionary at curated_path"}

    columns, rows, types = read_parquet(target / DATA_FILE)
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
        },
        "typed_view": typed,
        "dict": dict_meta,
        "check": check,
        "revision_store": store_counts(manifest),
        "code_commit": manifest.get("code_commit"),
    }
    (target / META_FILE).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return SnapshotResult(target, meta, prev)


@dataclass
class SnapshotDiff:
    table: datadiff.TableDiff
    dicts: datadiff.DictDiff
    revision_store: dict[str, Any]
    verdict: str
    report: str


def _load_dict(path: Path) -> dict[str, Any]:
    return datadict.load(path / DICT_FILE) if (path / DICT_FILE).exists() else {}


def _primary_key(*docs: dict[str, Any]) -> list[str]:
    for doc in docs:
        if doc:
            key = datadict.primary_key(doc)
            if key:
                return key
    return ["series_key", "time_period"]


def diff_snapshots(old: Path, new: Path, ignore: tuple[str, ...]) -> SnapshotDiff:
    """Diff two snapshot dirs: rows by the dictionary's primary key, then the dicts.

    The verdict is "no changes" only when the RevisionStore added no row for the new run,
    the keyed table diff (per-pull provenance ignored) is empty, and the dictionary the two
    runs were checked against is the same.
    """
    old_doc, new_doc = _load_dict(old), _load_dict(new)
    old_cols, old_rows, _ = read_parquet(old / DATA_FILE)
    new_cols, new_rows, _ = read_parquet(new / DATA_FILE)

    def types(doc: dict[str, Any]) -> dict[str, str]:
        if not doc:
            return {}
        return {str(c["name"]): str(c["type"]) for c in datadict.table_columns(doc) if "type" in c}

    table = datadiff.diff_tables(
        old_rows,
        new_rows,
        old_cols,
        new_cols,
        _primary_key(old_doc, new_doc),
        ignore=ignore,
        old_types=types(old_doc),
        new_types=types(new_doc),
    )
    dicts = datadiff.diff_dicts(old_doc, new_doc)

    def meta(path: Path) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads((path / META_FILE).read_text(encoding="utf-8"))
        return loaded

    om, nm = meta(old), meta(new)
    store = nm.get("revision_store") or {}
    unchanged = table.unchanged and dicts.unchanged and store.get("added", 0) == 0
    verdict = NO_CHANGES if unchanged else CHANGES
    check = nm.get("check") or {}
    validation = [
        datadict.Problem(**{**p, "samples": tuple(p.get("samples") or ())}).line()
        for p in check.get("problems") or []
    ]

    def ref(m: dict[str, Any], path: Path) -> str:
        d = m.get("dict") or {}
        dict_ref = f"dict {d.get('curated_path')} sha256 {str(d.get('sha256'))[:12]}"
        return (
            f"`{path}` (run {m.get('run_id')}, retrieved {m['retrieved_utc']['last']}, "
            f"{dict_ref if d.get('file') else 'no curated dict'})"
        )

    report = datadiff.render_report(
        f"Data diff: {flow_label(nm)}",
        table,
        dicts,
        validation=validation,
        context={
            "old": ref(om, old),
            "new": ref(nm, new),
            "revision store (new run)": ", ".join(
                f"{k}={store.get(k)}" for k in (*STORE_ADDITIONS, "unchanged", "replayed")
            ),
            "check (new run vs its dict)": str(check.get("result")),
        },
        verdict=verdict,
    )
    return SnapshotDiff(table, dicts, store, verdict, report)


def flow_label(meta: dict[str, Any]) -> str:
    flow = meta.get("dataflow") or {}
    return f"{flow.get('agency')}:{flow.get('id')}({flow.get('version')})"

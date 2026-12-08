"""Run orchestration: live run (fetch to raw snapshot, then process) and offline regeneration.

The live run and the regeneration share `process_snapshot`, which reads only the
raw snapshot, so a rebuild with the network disabled exercises the same code.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import secrets
import socket
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

from absdataapi.codelist import CodelistRegistry, label_changes
from absdataapi.config import Config, DataflowConfig, SeriesConfig
from absdataapi.fetch import (
    DataRequest,
    Fetcher,
    NetworkDisabledError,
    RawRecord,
    RawSnapshot,
    Transport,
    utc_now,
)
from absdataapi.invariants import (
    COMPLETE,
    QUARANTINED,
    UNRESOLVED,
    Finding,
    check_base,
    check_completeness,
    publication_gate,
    staleness_alert,
    staleness_evaluated,
)
from absdataapi.manifest import (
    code_commit,
    dataset_title,
    raw_records,
    rights_record,
    write_manifest,
)
from absdataapi.revisions import RevisionStore
from absdataapi.store import (
    build_row,
    content_hash,
    outputs_summary,
    row_columns,
    write_csv,
    write_parquet,
)
from absdataapi.structure import (
    Dsd,
    ServedHashes,
    StructureCheck,
    StructureParseError,
    check_structure,
    object_hashes,
    parse_dsd,
    parse_versions,
)
from absdataapi.typedview import WRITTEN, publish_typed_view

PUBLISHED = "published"
REGEN_REVISIONS = "not_evaluated (regeneration; live store is the record)"


@dataclass
class RunResult:
    run_id: str
    status: str
    manifest_path: Path
    content_hash: str | None
    manifest: dict[str, Any]


def make_run_id(now: dt.datetime | None = None) -> str:
    stamp = (now or dt.datetime.now(dt.UTC)).strftime("%Y%m%dt%H%M%Sz")
    return f"{stamp}-{secrets.token_hex(3)}"


def stem_for(flow: DataflowConfig, run_id: str) -> str:
    parts = [flow.agency, flow.id, flow.version, flow.frequency, run_id]
    return "-".join(p.lower().replace("_", "-") for p in parts)


@contextlib.contextmanager
def network_disabled() -> Iterator[None]:
    """Make any socket connection or DNS lookup raise for the duration of the block."""

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise NetworkDisabledError("network disabled during regeneration")

    saved = (socket.socket.connect, socket.create_connection, socket.getaddrinfo)
    socket.socket.connect = refuse  # type: ignore[method-assign]
    socket.create_connection = refuse
    socket.getaddrinfo = refuse
    try:
        yield
    finally:
        socket.socket.connect, socket.create_connection, socket.getaddrinfo = saved  # type: ignore[method-assign]


def _record(snapshot: RawSnapshot, kind: str) -> RawRecord | None:
    found = [r for r in snapshot.records if r.kind == kind]
    return found[-1] if found else None


def _structure(
    flow: DataflowConfig, snapshot: RawSnapshot
) -> tuple[StructureCheck, Dsd | None, list[str]]:
    versions_rec = _record(snapshot, "versions")
    dsd_rec = _record(snapshot, "structure")
    served: list[str] = []
    dsd: Dsd | None = None
    hashes: ServedHashes | None = None
    problems: list[str] = []
    stubs = []
    if versions_rec and versions_rec.outcome == "completed" and versions_rec.http_status == 200:
        try:
            stubs = parse_versions(snapshot.body(versions_rec), flow.agency, flow.id)
            served = [s.version for s in stubs]
        except StructureParseError as exc:
            problems.append(f"versions: {exc}")
    else:
        problems.append("versions listing not retrieved")
    if dsd_rec and dsd_rec.outcome == "completed" and dsd_rec.http_status == 200:
        try:
            body = snapshot.body(dsd_rec)
            dsd = parse_dsd(body, flow.agency, flow.id, flow.version)
            hashes = object_hashes(body, flow.pinned_structure.content_hashes.volatile_fields)
        except StructureParseError as exc:
            problems.append(f"structure: {exc}")
    else:
        problems.append("structure not retrieved")
    check = check_structure(flow.pinned_structure, flow.version, stubs, dsd, hashes)
    check.quarantine.extend(problems)
    return check, dsd, served


def fetch_live(
    config: Config,
    flow: DataflowConfig,
    snapshot: RawSnapshot,
    transport: Transport,
    clock: Any = utc_now,
) -> StructureCheck:
    """Structure check first; data is fetched only when the pinned structure still holds."""
    fetcher = Fetcher(config.api, transport, snapshot, clock)
    fetcher.fetch_structure(flow)
    check, _dsd, _served = _structure(flow, snapshot)
    if not check.ok:
        return check
    for series in flow.series:
        fetcher.fetch_series(
            DataRequest(
                agency=flow.agency,
                dataflow=flow.id,
                version=flow.version,
                key=series.key,
                start_period=series.start_period,
                end_period=series.end_period,
                frequency=flow.frequency,
            )
        )
    return check


def _lineage(config: Config, flow: DataflowConfig, series: SeriesConfig) -> tuple[str, list[str]]:
    relation: list[str] = []
    warnings: list[str] = []
    ident = (flow.agency, flow.id, flow.version, series.key)
    for link in config.lineage:
        t = link.target
        if (t.agency, t.dataflow, t.version, t.key) == ident:
            if link.source is None:
                relation.append(link.relation)
            else:
                s = link.source
                relation.append(
                    f"{link.relation} from {s.agency}:{s.dataflow}({s.version}) {s.key}"
                )
            warnings.append(
                f"{series.key}: {link.relation}"
                + (f" from {link.source.dataflow} {link.source.version}" if link.source else "")
                + f" ({link.note}); not spliced [{link.evidence}]"
            )
        s2 = link.source
        if s2 and (s2.agency, s2.dataflow, s2.version, s2.key) == ident:
            relation.append(f"{link.relation} to {t.agency}:{t.dataflow}({t.version}) {t.key}")
            warnings.append(f"{series.key}: has a successor ({link.note}) [{link.evidence}]")
    return "; ".join(relation), warnings


def _local_date(fetched_at_utc: str, tz: str) -> dt.datetime:
    stamp = dt.datetime.strptime(fetched_at_utc, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=dt.UTC)
    return stamp.astimezone(ZoneInfo(tz))


def process_snapshot(
    config: Config,
    flow: DataflowConfig,
    snapshot: RawSnapshot,
    *,
    run_id: str,
    out_dir: Path,
    store_dir: Path | None,
    repo: Path,
    mode: str,
    source_run_id: str | None = None,
) -> RunResult:
    """Validate a raw snapshot and, if every invariant holds, publish CSV/Parquet + manifest.

    A published run also gets the typed Parquet view (`typedview.publish_typed_view`)
    next to the string Parquet; its failure is recorded in `outputs.typed_view` only.

    With `store_dir=None` (regeneration) the revision store and label log are neither
    read nor written: the live store stays the revision record, and invariant 7 is
    reported as not evaluated.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = stem_for(flow, run_id)
    manifest_path = out_dir / f"{stem}.manifest.json"
    check, dsd, served = _structure(flow, snapshot)
    alerts = list(check.alerts)
    official_name = dsd.dataflow_name if dsd else ""
    data_records = [r for r in snapshot.records if r.kind == "data"]
    run_started = snapshot.records[0].fetched_at_utc if snapshot.records else utc_now()
    local = _local_date(run_started, config.schedule.timezone)
    poll_from = dt.time.fromisoformat(config.schedule.poll_from_local)

    series_out: list[dict[str, Any]] = []
    findings: list[Finding] = []
    lineage_warnings: list[str] = []
    rows: list[dict[str, str]] = []
    columns: list[str] = []
    statuses: list[str] = []
    registry: CodelistRegistry | None = None
    bounded_ok = all(r.start_period and r.end_period for r in data_records)

    if check.ok and dsd is not None:
        registry = CodelistRegistry.from_dsd(dsd)
        columns = row_columns(dsd, config.csv)
        base_attr = flow.base_invariant.base_attribute
        records_by_seq = {r.seq: r for r in snapshot.records}
        results = [
            check_completeness(
                flow, config.csv, dsd, series, snapshot, config.api.no_records_marker
            )
            for series in flow.series
        ]
        # Every series' observations, so a base mode can read a companion key.
        by_key = {res.series.key: res.observations for res in results}
        for series, res in zip(flow.series, results, strict=True):
            info = res.as_dict()
            relation, warns = _lineage(config, flow, series)
            lineage_warnings += warns
            base = check_base(flow, dsd, series, res.observations, config.csv, by_key)
            findings += base.findings
            info["base_period_status"] = base.status
            info["base_period_note"] = base.note
            info["inferred_base_period"] = base.inferred_base_period
            info["inferred_base_method"] = base.inferred_base_method
            info["inferred_base_check"] = base.inferred_base_check
            info["inferred_base_detail"] = base.inferred_base_detail
            info["lineage_relation"] = relation
            info["description"] = series.description
            info["evidence"] = series.evidence.locator
            fetched_on = data_records[-1].fetched_at_utc if data_records else run_started
            stale = staleness_alert(
                flow, series, res, _local_date(fetched_on, config.schedule.timezone).date()
            )
            if stale:
                alerts.append(stale)
            info["staleness_alert"] = stale
            info["staleness_check"] = (
                "evaluated"
                if staleness_evaluated(flow)
                else "not evaluated: the notes record no release rule for this dataflow"
            )
            series_out.append(info)
            statuses.append(res.status)
            inferred = (
                base.inferred_base_period,
                base.inferred_base_method,
                base.inferred_base_check,
            )
            for obs in res.observations:
                rec = records_by_seq[res.obs_record[obs[config.csv.time_column]]]
                rows.append(
                    build_row(
                        flow,
                        dsd,
                        registry,
                        config.csv,
                        obs,
                        base_attribute=base_attr,
                        base_status=base.status,
                        base_note=base.note,
                        inferred_base=inferred,
                        lineage_relation=relation,
                        fetched_at_utc=rec.fetched_at_utc,
                        raw_record_seq=rec.seq,
                        raw_sha256=rec.sha256 or "",
                        run_id=run_id,
                    )
                )

    blocking = publication_gate(findings, config.taxonomy)
    unresolved_codes = sorted(
        {f"{c}={r[c]}" for r in rows for c in r if r[c].startswith("unresolved code ")}
    )
    structure_bad = not check.ok or dsd is None
    if structure_bad or any(s == QUARANTINED for s in statuses) or blocking or unresolved_codes:
        status = QUARANTINED
    elif any(s == UNRESOLVED for s in statuses):
        status = UNRESOLVED
    elif all(s == COMPLETE for s in statuses) and statuses:
        status = PUBLISHED
    else:
        status = QUARANTINED

    outputs: dict[str, Any] = {}
    revision_reports: list[dict[str, Any]] = []
    rebase_suspected: list[dict[str, Any]] = []
    label_log: list[dict[str, str]] | str = []
    revisions_result = "not_applied"
    digest: str | None = None
    if status == PUBLISHED:
        csv_path = out_dir / f"{stem}.csv"
        parquet_path = out_dir / f"{stem}.parquet"
        write_csv(csv_path, rows, columns)
        write_parquet(parquet_path, rows, columns)
        digest = content_hash(rows, columns, config.non_deterministic_fields)
        # The typed view is published from the string Parquet just written. A failure
        # leaves no file, is recorded in outputs.typed_view, and never changes the
        # publication, the alerts, or content_hash (which covers the string rows only).
        typed_path = out_dir / f"{stem}.typed.parquet"
        typed_view = publish_typed_view(parquet_path, typed_path)
        published = {"csv": csv_path, "parquet": parquet_path}
        if typed_view["status"] == WRITTEN:
            published["typed_parquet"] = typed_path
            typed_view = {"file": "typed_parquet", **typed_view}
        outputs = {
            "files": outputs_summary(published),
            "row_count": len(rows),
            "columns": columns,
            "content_hash": digest,
            "content_hash_definition": (
                "sha256 over rows sorted by (series_key, time_period), each row a canonical "
                "JSON list of [column, value] pairs in column order, excluding the "
                "non-deterministic fields"
            ),
            "content_hash_excludes": list(config.non_deterministic_fields),
            "typed_view": typed_view,
        }
    if status == PUBLISHED and store_dir is None:
        revisions_result = REGEN_REVISIONS
        label_log = REGEN_REVISIONS
    elif status == PUBLISHED and store_dir is not None:
        revisions_result = "applied"
        store = revision_store(config, flow, store_dir)
        reports = store.apply(rows)
        revision_reports = [r.as_dict() for r in reports]
        for rep in reports:
            if rep.rebase_suspected:
                entry = {
                    "alert": "rebase_suspected",
                    "basis": rep.rebase_basis,
                    "identity": rep.as_dict()["identity"],
                    "ratio": rep.rebase_ratio,
                    "revised_periods": len(rep.revised_periods),
                    "evidence": flow.revisions.rebase_detection_evidence,
                }
                rebase_suspected.append(entry)
                alerts.append(
                    f"rebase_suspected (basis: {rep.rebase_basis}) for {rep.identity} at ratio "
                    f"{rep.rebase_ratio}; rows kept as ordinary revisions"
                )
        labels_path = store_dir / "labels.json"
        assert registry is not None
        current = registry.snapshot()
        previous: dict[str, dict[str, str]] = {}
        if labels_path.exists():
            previous = json.loads(labels_path.read_text(encoding="utf-8"))
            label_log = [
                {
                    "codelist": c.codelist_id,
                    "version": c.codelist_version,
                    "code": c.code,
                    "old_label": c.old_label,
                    "new_label": c.new_label,
                }
                for c in label_changes(previous, current)
            ]
        labels_path.parent.mkdir(parents=True, exist_ok=True)
        # The file is shared by every dataflow: keep codelists this run did not load,
        # keyed by (codelist, version), so another dataflow's label history survives.
        merged = {**previous, **current}
        labels_path.write_text(
            json.dumps(merged, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )

    index_path = snapshot.root / RawSnapshot.INDEX_FILE
    manifest: dict[str, Any] = {
        "manifest_version": 1,
        "run_id": run_id,
        "mode": mode,
        "source_run_id": source_run_id,
        "generated_at_utc": utc_now(),
        "status": status,
        "dataset_title": dataset_title(flow, official_name) if official_name else None,
        "dataflow": {
            "agency": flow.agency,
            "id": flow.id,
            "version": flow.version,
            "official_name": official_name,
            "description": dsd.dataflow_description if dsd else None,
            "frequency": flow.frequency,
            "evidence": flow.evidence.locator,
            "verified_on": flow.evidence.verified_on.isoformat(),
        },
        "code_commit": code_commit(repo),
        "config_sha256": config.sha256,
        "schedule": {
            "timezone": config.schedule.timezone,
            "poll_from_local": config.schedule.poll_from_local,
            "run_started_local": local.isoformat(),
            "at_or_after_poll_start": local.time() >= poll_from,
            "evidence": config.schedule.evidence.locator,
        },
        "response_formats": {
            "data": config.api.data_format,
            "structure": config.api.structure_format,
        },
        "requests": raw_records(snapshot),
        "raw_snapshot": {
            "dir": str(snapshot.root),
            "index": str(index_path),
            "index_sha256": hashlib.sha256(index_path.read_bytes()).hexdigest()
            if index_path.exists()
            else None,
        },
        "structure": {
            "check": check.as_dict(),
            "served_versions": served,
            "selected_version": flow.version,
            "dsd": {"agency": dsd.agency, "id": dsd.id, "version": dsd.version} if dsd else None,
            "content_hash_pin": {
                "evidence": flow.pinned_structure.content_hashes.evidence.locator,
                "probed_at_utc": list(flow.pinned_structure.content_hashes.probed_at_utc),
                "hashed_objects": flow.pinned_structure.content_hashes.hashed_objects,
                "canonical_form": flow.pinned_structure.content_hashes.canonical_form,
                "volatile_fields": list(flow.pinned_structure.content_hashes.volatile_fields),
            },
            "codelists": sorted(
                {
                    f"{c.codelist.id}({c.codelist.version})"
                    for c in (*dsd.dimensions, *dsd.attributes)
                    if c.codelist
                }
            )
            if dsd
            else [],
        },
        "expected_coverage": {
            "basis": flow.expected_coverage_basis,
            "evidence": flow.expected_coverage_evidence.locator,
        },
        "series": series_out,
        "invariants": {
            "1_source_to_config": {"result": "pass", "evidence": flow.evidence.locator},
            "3_structure": {"result": "pass" if check.ok else "quarantine"},
            "4_bounded_versioned_fetch": {
                "result": "pass" if bounded_ok else "fail",
                "data_requests": len(data_records),
                "gateway_limit_splits": sum(
                    1 for r in data_records if r.outcome.startswith("gateway_limit")
                ),
            },
            "5_codelists": {
                "result": "pass" if not unresolved_codes else "fail",
                "unresolved_codes": unresolved_codes,
            },
            "6_completeness": {
                "result": "pass"
                if statuses and all(s == COMPLETE for s in statuses)
                else (UNRESOLVED if UNRESOLVED in statuses else "fail"),
            },
            "7_revisions": {
                "result": revisions_result,
                "reports": revision_reports,
                "rebase_suspected": rebase_suspected,
                "rebase_detection": flow.revisions.rebase_detection,
                "tracked_metadata_attributes": list(config.tracked_metadata_attributes),
            },
            "8_reconciliation_gate": {
                "result": "pass" if not blocking else "fail",
                "findings": [f.as_dict() for f in findings],
                "blocking": [f.as_dict() for f in blocking],
                "canaries": "not configured in Phase 1 thin slice",
            },
        },
        "derived_columns": [],
        "inferred_base": inferred_base_record(flow),
        "lineage_warnings": lineage_warnings,
        "label_changes": label_log,
        "alerts": alerts,
        "rights_and_attribution": rights_record(
            config,
            flow,
            official_name,
            [r.fetched_at_utc.split("T", 1)[0] for r in snapshot.records],
        ),
        "outputs": outputs,
    }
    write_manifest(manifest_path, manifest)
    return RunResult(run_id, status, manifest_path, digest, manifest)


def inferred_base_record(flow: DataflowConfig) -> dict[str, Any]:
    """The configured base mode and the formula behind the inferred_base_* columns."""
    cfg = flow.base_invariant
    formulas = {
        "declared_base": "none: the API states the base; inferred_base_* columns are empty",
        "non_index": "none: no index base applies; inferred_base_* columns are empty",
        "fy_mean_100": (
            f"on series whose {cfg.assert_dimension} code is in {list(cfg.assert_codes)}: "
            f"mean of the delivered observation values over {cfg.reference_start_period}.."
            f"{cfg.reference_end_period} (exact decimal arithmetic, no rounding) compared "
            f"with {cfg.base_value} by {cfg.comparison} equality"
        ),
        "cvm_reference_year": (
            "for each pair: sum of the key's delivered observation values over "
            f"{cfg.reference_start_period}..{cfg.reference_end_period} compared with the "
            f"companion key's sum by {cfg.comparison} equality (exact decimal arithmetic); "
            f"pairs {[(p.key, p.companion_key) for p in cfg.pairs]}"
        ),
    }
    return {
        "columns": ["inferred_base_period", "inferred_base_method", "inferred_base_check"],
        "mode": cfg.mode,
        "formula": formulas[cfg.mode],
        "inferred_base_period_if_pass": cfg.inferred_base_period,
        "comparison": cfg.comparison,
        "comparison_evidence": cfg.comparison_evidence,
        "evidence": cfg.evidence.locator,
        "note": (
            "base_period_status describes the base the API states; an inferred base is "
            f"never written to {cfg.base_attribute} or base_period_status. A failed check "
            "is an unclassified finding and blocks publication."
        ),
    }


def revision_store(config: Config, flow: DataflowConfig, store_dir: Path) -> RevisionStore:
    return RevisionStore(
        store_dir / "observations.csv",
        flow.revisions.rebase_min_share,
        flow.revisions.rebase_ratio_tolerance,
        flow.revisions.rebase_detection,
        config.tracked_metadata_attributes,
    )


def run_live(
    config: Config,
    flow_name: str,
    outputs: Path,
    transport: Transport,
    repo: Path,
    run_id: str | None = None,
) -> RunResult:
    flow = config.dataflow(flow_name)
    # Refuse before any network call if the store has another schema (StoreSchemaError).
    revision_store(config, flow, outputs / "store").check_schema()
    rid = run_id or make_run_id()
    snapshot = RawSnapshot.create(outputs / "raw" / rid)
    fetch_live(config, flow, snapshot, transport)
    return process_snapshot(
        config,
        flow,
        snapshot,
        run_id=rid,
        out_dir=outputs / "data",
        store_dir=outputs / "store",
        repo=repo,
        mode="live",
    )


@dataclass
class Regeneration:
    """A rebuild and its identity comparison with the live run's manifest."""

    result: RunResult
    live_manifest_found: bool
    live_content_hash: str | None
    live_index_sha256: str | None
    live_config_sha256: str | None
    live_typed_sha256: str | None = None
    # Typed views equal (schema and values) with the non-deterministic fields left out,
    # as content_hash leaves them out; None only when the live manifest has no typed_view
    # record (published before the typed view existed). See _typed_view_outcome.
    typed_view_equal: bool | None = None

    @property
    def regen_typed_sha256(self) -> str | None:
        return _typed_file(self.result.manifest)[1]

    @property
    def regen_index_sha256(self) -> str | None:
        value: str | None = self.result.manifest["raw_snapshot"]["index_sha256"]
        return value

    @property
    def regen_config_sha256(self) -> str:
        value: str = self.result.manifest["config_sha256"]
        return value

    @property
    def index_sha256_equal(self) -> bool:
        return self.live_index_sha256 is not None and (
            self.live_index_sha256 == self.regen_index_sha256
        )

    @property
    def config_sha256_equal(self) -> bool:
        return self.live_config_sha256 is not None and (
            self.live_config_sha256 == self.regen_config_sha256
        )

    @property
    def content_hash_equal(self) -> bool:
        return self.live_content_hash is not None and (
            self.live_content_hash == self.result.content_hash
        )

    @property
    def identical(self) -> bool:
        return (
            self.index_sha256_equal
            and self.config_sha256_equal
            and self.content_hash_equal
            and self.typed_view_equal is not False
        )


def _typed_file(manifest: dict[str, Any]) -> tuple[Path | None, str | None]:
    files = (manifest.get("outputs") or {}).get("files") or {}
    entry = files.get("typed_parquet") or {}
    return (Path(entry["path"]) if entry.get("path") else None, entry.get("sha256"))


def _typed_view_outcome(
    live_record: Any, live: Path | None, regen: Path | None, exclude: tuple[str, ...]
) -> bool | None:
    """Did the rebuild reproduce the live run's typed view? None: nothing to compare.

    None only when the live manifest has no `outputs.typed_view` record (a run published
    before the typed view existed). Otherwise both sides must agree: both wrote a file and
    the tables are equal, or neither wrote one. One-sided (live wrote, rebuild did not, or
    the reverse), a recorded live file that is missing, or a file Arrow cannot read is a
    mismatch (False).
    """
    if live_record is None:
        return None
    if live is None or regen is None:
        return live is None and regen is None
    if not live.exists():
        return False
    try:
        return typed_views_equal(live, regen, exclude)
    except (pa.ArrowException, OSError):
        return False


def typed_views_equal(live: Path, regen: Path, exclude: tuple[str, ...]) -> bool:
    """Typed view files equal in schema and values, without the excluded columns.

    The file bytes differ whenever an excluded column does (run_id is a row column and a
    rebuild has its own run id), so the files are compared as tables.
    """

    def table(path: Path) -> pa.Table:
        loaded = pq.read_table(path)
        return loaded.drop_columns([c for c in exclude if c in loaded.column_names])

    return bool(table(live).equals(table(regen)))


def regenerate(
    config: Config, flow_name: str, outputs: Path, source_run_id: str, repo: Path
) -> Regeneration:
    """Rebuild a run from its raw snapshot with every network call refused.

    The rebuild never touches the live revision store (outputs/store/): it is the
    revision record, and the rebuild reports invariant 7 as not evaluated. The live
    manifest's raw index sha256 and config sha256 are returned for comparison.
    """
    flow = config.dataflow(flow_name)
    source_manifest = outputs / "data" / f"{stem_for(flow, source_run_id)}.manifest.json"
    original: dict[str, Any] = {}
    if source_manifest.exists():
        original = json.loads(source_manifest.read_text(encoding="utf-8"))
    rid = make_run_id()
    regen_root = outputs / "regen" / rid
    with network_disabled():
        snapshot = RawSnapshot.open(outputs / "raw" / source_run_id)
        result = process_snapshot(
            config,
            flow,
            snapshot,
            run_id=rid,
            out_dir=regen_root,
            store_dir=None,
            repo=repo,
            mode="regenerate",
            source_run_id=source_run_id,
        )
    live_typed, regen_typed = _typed_file(original), _typed_file(result.manifest)
    # The manifest's path string was recorded relative to the publishing process's cwd
    # (or absolute in another tree). The live typed file is the one in the outputs dir
    # given here, under the name process_snapshot publishes it with.
    live_typed_path = (
        outputs / "data" / f"{stem_for(flow, source_run_id)}.typed.parquet"
        if live_typed[0] is not None
        else None
    )
    typed_equal = _typed_view_outcome(
        (original.get("outputs") or {}).get("typed_view"),
        live_typed_path,
        regen_typed[0],
        config.non_deterministic_fields,
    )
    return Regeneration(
        result=result,
        live_manifest_found=bool(original),
        live_content_hash=(original.get("outputs") or {}).get("content_hash"),
        live_index_sha256=(original.get("raw_snapshot") or {}).get("index_sha256"),
        live_config_sha256=original.get("config_sha256"),
        live_typed_sha256=live_typed[1],
        typed_view_equal=typed_equal,
    )

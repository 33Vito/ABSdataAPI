"""Invariant 7: revisions and lineage."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from absdataapi.__main__ import main
from absdataapi.config import Config
from absdataapi.fetch import RawSnapshot
from absdataapi.pipeline import process_snapshot, run_live
from absdataapi.revisions import RevisionStore, StoreSchemaError
from conftest import CONFIG_PATH, SA_KEY, FakeTransport, raw_config

TRACKED = tuple(raw_config()["revision_store"]["tracked_metadata_attributes"])
# The store header before metadata columns were added (commit 0178ab8).
LEGACY_HEADER = (
    "agency_id,dataflow_id,dataflow_version,series_key,time_period,obs_value,obs_status,"
    "fetched_at_utc,raw_sha256,run_id,revision_kind"
)


def _row(
    period: str,
    value: str,
    *,
    version: str = "2.0.0",
    dataflow: str = "CPI",
    sha: str = "s1",
    base: str = "25",
    decimals: str = "",
) -> dict[str, str]:
    return {
        "agency_id": "ABS",
        "dataflow_id": dataflow,
        "dataflow_version": version,
        "series_key": SA_KEY,
        "time_period": period,
        "obs_value": value,
        "obs_status": "",
        "fetched_at_utc": f"t-{sha}",
        "raw_sha256": sha,
        "run_id": f"run-{sha}",
        "unit_measure": "IN",
        "decimals": decimals,
        "obs_comment": "",
        "base_period": base,
    }


def _store(tmp_path: Path) -> RevisionStore:
    return RevisionStore(tmp_path / "observations.csv", 0.5, 0.0005, "proposed", TRACKED)


def _lines(tmp_path: Path) -> list[dict[str, str]]:
    with (tmp_path / "observations.csv").open() as fh:
        return list(csv.DictReader(fh))


def test_replaying_a_snapshot_adds_no_rows(config: Config, tmp_path: Path) -> None:
    """Invariant 7 Check: replaying a snapshot adds no rows."""
    first = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    store = tmp_path / "store" / "observations.csv"
    before = store.read_bytes()
    flow = config.dataflow("cpi-monthly")
    snapshot = RawSnapshot.open(tmp_path / "raw" / first.run_id)
    replay = process_snapshot(
        config,
        flow,
        snapshot,
        run_id="replay",
        out_dir=tmp_path / "replay",
        store_dir=tmp_path / "store",
        repo=tmp_path,
        mode="replay",
    )
    assert replay.status == "published"
    assert store.read_bytes() == before
    reports = replay.manifest["invariants"]["7_revisions"]["reports"]
    assert all(r["new"] == 0 and r["revised"] == 0 for r in reports)
    assert sum(r["replayed"] for r in reports) == 38


def test_revision_keeps_both_values(tmp_path: Path) -> None:
    """Invariant 7 Check: a fixture revision keeps both values."""
    store = _store(tmp_path)
    store.apply(
        [_row("2025-01", "102.4128"), _row("2025-02", "102.6799"), _row("2025-03", "102.879")]
    )
    [report] = store.apply(
        [
            _row("2025-01", "102.5000", sha="s2"),
            _row("2025-02", "102.6799", sha="s2"),
            _row("2025-03", "102.879", sha="s2"),
        ]
    )
    assert report.revised == 1 and report.unchanged == 2 and not report.rebase_suspected
    values = [(r["time_period"], r["obs_value"], r["revision_kind"]) for r in _lines(tmp_path)]
    assert ("2025-01", "102.4128", "new") in values
    assert ("2025-01", "102.5000", "revision") in values
    assert len(values) == 4


def test_value_under_other_version_or_dataflow_is_not_a_revision(tmp_path: Path) -> None:
    """Invariant 7 Check: a change under a different version or dataflow is not a revision
    of the pinned identity."""
    store = _store(tmp_path)
    store.apply([_row("2025-01", "102.4128")])
    reports = store.apply(
        [
            _row("2025-01", "147.5875", version="1.1.0", sha="s2"),
            _row("2025-01", "147.5875", dataflow="CPI_Q", version="1.0.0", sha="s3"),
        ]
    )
    assert all(r.revised == 0 and r.new == 1 for r in reports)
    pinned = [
        r
        for r in _lines(tmp_path)
        if r["dataflow_version"] == "2.0.0" and r["dataflow_id"] == "CPI"
    ]
    assert [r["obs_value"] for r in pinned] == ["102.4128"]


def test_older_value_reappearing_is_a_revision_not_a_replay(tmp_path: Path) -> None:
    """Invariant 7: a stored raw sha256 is a replay only while its row is still the latest
    for that (identity, period). 100 (S1), then 110 (S2), then 100 (S1 again) ends at 100."""
    store = _store(tmp_path)
    [first] = store.apply([_row("2024-04", "100", sha="S1")])
    [second] = store.apply([_row("2024-04", "110", sha="S2")])
    [third] = store.apply([_row("2024-04", "100", sha="S1")])
    assert (first.new, second.revised) == (1, 1)
    assert third.revised == 1 and third.replayed == 0
    rows = _lines(tmp_path)
    assert len(rows) == 3
    assert [(r["obs_value"], r["raw_sha256"], r["revision_kind"]) for r in rows] == [
        ("100", "S1", "new"),
        ("110", "S2", "revision"),
        ("100", "S1", "revision"),
    ]
    latest = rows[-1]
    assert latest["obs_value"] == "100"
    # Replaying the now-latest snapshot adds nothing.
    [fourth] = store.apply([_row("2024-04", "100", sha="S1")])
    assert fourth.replayed == 1 and len(_lines(tmp_path)) == 3


def test_bulk_shift_raises_proposed_rebase_suspected_without_relabel(tmp_path: Path) -> None:
    """Invariant 7 Check: a bulk shift within one version raises a rebase flag and does not
    splice. Under rebase_detection "proposed" the flag is a rebase_suspected alert with
    basis "proposed"; the rows are ordinary revisions and none is relabelled."""
    store = _store(tmp_path)
    old = [("2025-01", "102.0"), ("2025-02", "103.0"), ("2025-03", "104.0"), ("2025-04", "105.0")]
    store.apply([_row(p, v) for p, v in old])
    factor = 0.6945
    [report] = store.apply([_row(p, f"{float(v) * factor:.4f}", sha="s2") for p, v in old])
    assert report.rebase_suspected
    assert report.rebase_basis == "proposed"
    assert report.rebase_ratio is not None and report.rebase_ratio.startswith("0.694")
    assert report.revised == 4
    rows = _lines(tmp_path)
    assert len(rows) == 8, "old values are kept; nothing is overwritten or spliced"
    assert {r["revision_kind"] for r in rows[4:]} == {"revision"}
    assert not [r for r in rows if r["revision_kind"] == "rebase"]
    assert [r["obs_value"] for r in rows[:4]] == [v for _, v in old]
    assert report.as_dict()["rebase_suspected"] is True
    assert report.as_dict()["rebase_basis"] == "proposed"


def test_pipeline_bulk_shift_alerts_rebase_suspected_in_manifest(
    config: Config, tmp_path: Path
) -> None:
    """A bulk shift in a published run appears as a proposed rebase_suspected alert in the
    manifest's alerts and invariant 7 record, and the store holds no rebase rows."""
    first = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    assert first.status == "published"

    def shift(key: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
        if key == SA_KEY:
            for r in rows:
                r["OBS_VALUE"] = f"{float(r['OBS_VALUE']) * 1.02:.4f}"
        return rows

    second = run_live(config, "cpi-monthly", tmp_path, FakeTransport(data_hook=shift), tmp_path)
    assert second.status == "published", second.manifest["series"]
    inv7 = second.manifest["invariants"]["7_revisions"]
    assert inv7["result"] == "applied"
    assert inv7["rebase_detection"] == "proposed"
    [suspect] = inv7["rebase_suspected"]
    assert suspect["alert"] == "rebase_suspected" and suspect["basis"] == "proposed"
    assert suspect["identity"]["series_key"] == SA_KEY
    assert any(
        a.startswith("rebase_suspected (basis: proposed)") for a in second.manifest["alerts"]
    )
    with (tmp_path / "store" / "observations.csv").open() as fh:
        stored = list(csv.DictReader(fh))
    assert not [r for r in stored if r["revision_kind"] == "rebase"]
    assert sum(1 for r in stored if r["revision_kind"] == "revision") == 19


def test_lineage_is_read_to_label_and_warn_only(config: Config, tmp_path: Path) -> None:
    result = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    warnings = result.manifest["lineage_warnings"]
    assert any("break from CPI_M 1.2.0" in w for w in warnings)
    assert any("new series" in w for w in warnings)
    by_key = {s["series_key"]: s for s in result.manifest["series"]}
    assert by_key[SA_KEY]["lineage_relation"] == "new series"
    assert result.manifest["outputs"]["row_count"] == 38


def test_tracked_metadata_includes_base_period_and_decimals() -> None:
    assert {"BASE_PERIOD", "DECIMALS"} <= set(TRACKED)
    header = _store(Path("unused")).columns
    assert "base_period" in header and "decimals" in header


def test_same_value_changed_base_period_writes_a_metadata_row(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.apply([_row("2025-01", "102.4128", base="25")])
    [report] = store.apply([_row("2025-01", "102.4128", sha="s2", base="26")])
    assert (report.metadata_revised, report.revised, report.unchanged) == (1, 0, 0)
    assert report.metadata_revised_periods == ["2025-01"]
    assert report.as_dict()["metadata_revised"] == 1
    rows = _lines(tmp_path)
    assert [(r["obs_value"], r["base_period"], r["revision_kind"]) for r in rows] == [
        ("102.4128", "25", "new"),
        ("102.4128", "26", "metadata"),
    ]


def test_same_value_changed_decimals_writes_a_metadata_row(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.apply([_row("2025-01", "102.4128", decimals="")])
    [report] = store.apply([_row("2025-01", "102.4128", sha="s2", decimals="2")])
    assert (report.metadata_revised, report.revised, report.unchanged) == (1, 0, 0)
    rows = _lines(tmp_path)
    assert [(r["decimals"], r["revision_kind"]) for r in rows] == [("", "new"), ("2", "metadata")]


def test_same_value_and_identical_metadata_is_unchanged(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.apply([_row("2025-01", "102.4128")])
    before = (tmp_path / "observations.csv").read_bytes()
    [report] = store.apply([_row("2025-01", "102.4128", sha="s2")])
    assert (report.unchanged, report.metadata_revised, report.revised) == (1, 0, 0)
    assert (tmp_path / "observations.csv").read_bytes() == before


def test_value_and_metadata_change_is_a_revision_not_metadata(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.apply([_row("2025-01", "102.4128", base="25")])
    [report] = store.apply([_row("2025-01", "70.0000", sha="s2", base="26")])
    assert (report.revised, report.metadata_revised) == (1, 0)
    assert [r["revision_kind"] for r in _lines(tmp_path)] == ["new", "revision"]


def test_replay_of_latest_snapshot_writes_nothing_with_metadata(tmp_path: Path) -> None:
    """The replay rule is unchanged: same raw sha256 as the latest row is a replay, even
    after a metadata row became the latest."""
    store = _store(tmp_path)
    store.apply([_row("2025-01", "102.4128", base="25")])
    store.apply([_row("2025-01", "102.4128", sha="s2", base="26")])
    before = (tmp_path / "observations.csv").read_bytes()
    [report] = store.apply([_row("2025-01", "102.4128", sha="s2", base="26")])
    assert (report.replayed, report.metadata_revised, report.unchanged) == (1, 0, 0)
    assert (tmp_path / "observations.csv").read_bytes() == before


def test_rebase_suspected_ignores_metadata_only_rows(tmp_path: Path) -> None:
    """Every stored period changes BASE_PERIOD at an equal value: no value revision, so no
    rebase_suspected, and the metadata rows are not counted as revisions."""
    store = _store(tmp_path)
    old = [("2025-01", "102.0"), ("2025-02", "103.0"), ("2025-03", "104.0"), ("2025-04", "105.0")]
    store.apply([_row(p, v) for p, v in old])
    [report] = store.apply([_row(p, v, sha="s2", base="26") for p, v in old])
    assert report.metadata_revised == 4 and report.revised == 0
    assert not report.rebase_suspected and report.rebase_ratio is None
    # Two value revisions at a constant ratio among four metadata rows: share 2/4 is not
    # above 0.5, so metadata rows do not lift the value-revision share either.
    [mixed] = store.apply(
        [
            _row("2025-01", "51.0", sha="s3", base="26"),
            _row("2025-02", "51.5", sha="s3", base="26"),
            _row("2025-03", "104.0", sha="s3", base="27"),
            _row("2025-04", "105.0", sha="s3", base="27"),
        ]
    )
    assert (mixed.revised, mixed.metadata_revised) == (2, 2)
    assert not mixed.rebase_suspected


def _write_legacy_store(store_dir: Path) -> bytes:
    store_dir.mkdir(parents=True, exist_ok=True)
    body = (
        LEGACY_HEADER
        + "\n"
        + f"ABS,CPI,2.0.0,{SA_KEY},2025-01,102.4128,,t-s0,s0,run-s0,new\n"
        + f"ABS,CPI,2.0.0,{SA_KEY},2025-02,102.6799,,t-s0,s0,run-s0,new\n"
    ).encode("utf-8")
    (store_dir / "observations.csv").write_bytes(body)
    return body


def test_legacy_store_is_refused_then_migrated_without_rewriting(
    config: Config, tmp_path: Path
) -> None:
    """Backward compatibility, rule (b): a store with the pre-metadata header is refused
    before any network call; migrate-store renames it, bytes unchanged, to a legacy
    segment; its rows are read with metadata absent, and absent-versus-present is not a
    metadata revision: an equal value and status write one metadata_baseline row."""
    store_dir = tmp_path / "store"
    body = _write_legacy_store(store_dir)
    transport = FakeTransport()
    with pytest.raises(StoreSchemaError, match="migrate-store"):
        run_live(config, "cpi-monthly", tmp_path, transport, tmp_path)
    assert transport.calls == [] and not (tmp_path / "raw").exists()
    assert (store_dir / "observations.csv").read_bytes() == body
    with pytest.raises(StoreSchemaError):
        _store(store_dir).apply([_row("2025-01", "102.4128", sha="s1")])
    assert (store_dir / "observations.csv").read_bytes() == body

    argv = ["--config", str(CONFIG_PATH), "--outputs", str(tmp_path)]
    assert main([*argv, "migrate-store"]) == 0
    legacy = store_dir / "observations.legacy-1.csv"
    assert legacy.read_bytes() == body and not (store_dir / "observations.csv").exists()
    assert main([*argv, "migrate-store"]) == 0, "a second migrate is a no-op"

    store = _store(store_dir)
    # A replay of a legacy row's snapshot is still a replay while that row is the latest.
    [again] = store.apply([_row("2025-01", "102.4128", sha="s0")])
    assert again.replayed == 1 and not (store_dir / "observations.csv").exists()
    [report] = store.apply(
        [
            _row("2025-01", "102.4128", sha="s1", base="25"),  # legacy, absent -> baseline
            _row("2025-02", "102.7000", sha="s1", base="25"),  # value revision
            _row("2025-03", "102.8790", sha="s1", base="25"),  # new
        ]
    )
    assert (
        report.unchanged,
        report.metadata_revised,
        report.metadata_baseline,
        report.revised,
        report.new,
    ) == (0, 0, 1, 1, 1)
    assert legacy.read_bytes() == body
    current = _lines(store_dir)
    assert [(r["time_period"], r["revision_kind"]) for r in current] == [
        ("2025-01", "metadata_baseline"),
        ("2025-02", "revision"),
        ("2025-03", "new"),
    ]
    assert ",".join(store.columns).startswith(LEGACY_HEADER.split(",fetched_at_utc")[0])
    # Once a current row exists for a period, a later metadata change is visible.
    [later] = store.apply([_row("2025-02", "102.7000", sha="s2", base="26")])
    assert later.metadata_revised == 1


def _migrated_legacy_store(tmp_path: Path) -> tuple[RevisionStore, Path, bytes]:
    """A store whose only rows are in a legacy segment (pre-metadata header, sha s0)."""
    store_dir = tmp_path / "store"
    body = _write_legacy_store(store_dir)
    (store_dir / "observations.csv").rename(store_dir / "observations.legacy-1.csv")
    return _store(store_dir), store_dir, body


def test_legacy_row_with_equal_value_writes_one_metadata_baseline(tmp_path: Path) -> None:
    store, store_dir, body = _migrated_legacy_store(tmp_path)
    [report] = store.apply([_row("2025-01", "102.4128", sha="s1", base="25")])
    assert (report.metadata_baseline, report.metadata_revised, report.revised) == (1, 0, 0)
    assert (report.unchanged, report.new, report.replayed) == (0, 0, 0)
    assert report.metadata_baseline_periods == ["2025-01"]
    assert report.as_dict()["metadata_baseline"] == 1
    assert report.as_dict()["metadata_baseline_periods"] == ["2025-01"]
    rows = _lines(store_dir)
    assert [(r["time_period"], r["base_period"], r["revision_kind"]) for r in rows] == [
        ("2025-01", "25", "metadata_baseline")
    ]
    assert (store_dir / "observations.legacy-1.csv").read_bytes() == body


def test_after_baseline_identical_metadata_is_unchanged(tmp_path: Path) -> None:
    store, store_dir, _ = _migrated_legacy_store(tmp_path)
    store.apply([_row("2025-01", "102.4128", sha="s1", base="25")])
    before = (store_dir / "observations.csv").read_bytes()
    [report] = store.apply([_row("2025-01", "102.4128", sha="s2", base="25")])
    assert (report.unchanged, report.metadata_baseline, report.metadata_revised) == (1, 0, 0)
    assert (store_dir / "observations.csv").read_bytes() == before


def test_after_baseline_changed_base_period_is_a_metadata_row(tmp_path: Path) -> None:
    store, store_dir, _ = _migrated_legacy_store(tmp_path)
    store.apply([_row("2025-01", "102.4128", sha="s1", base="25")])
    [report] = store.apply([_row("2025-01", "102.4128", sha="s2", base="26")])
    assert (report.metadata_revised, report.metadata_baseline, report.revised) == (1, 0, 0)
    assert [(r["base_period"], r["revision_kind"]) for r in _lines(store_dir)] == [
        ("25", "metadata_baseline"),
        ("26", "metadata"),
    ]


def test_legacy_row_with_value_change_is_a_revision_not_a_baseline(tmp_path: Path) -> None:
    store, store_dir, _ = _migrated_legacy_store(tmp_path)
    [report] = store.apply([_row("2025-01", "103.0000", sha="s1", base="25")])
    assert (report.revised, report.metadata_baseline, report.metadata_revised) == (1, 0, 0)
    [row] = _lines(store_dir)
    assert (row["revision_kind"], row["base_period"]) == ("revision", "25")
    # The revision row carries full metadata, so it is the baseline for what follows.
    [later] = store.apply([_row("2025-01", "103.0000", sha="s2", base="26")])
    assert (later.metadata_revised, later.metadata_baseline) == (1, 0)


def test_replay_of_legacy_snapshot_writes_nothing(tmp_path: Path) -> None:
    store, store_dir, body = _migrated_legacy_store(tmp_path)
    [report] = store.apply(
        [_row("2025-01", "102.4128", sha="s0"), _row("2025-02", "102.6799", sha="s0")]
    )
    assert (report.replayed, report.metadata_baseline, report.unchanged) == (2, 0, 0)
    assert not (store_dir / "observations.csv").exists()
    assert (store_dir / "observations.legacy-1.csv").read_bytes() == body


def test_rebase_suspected_ignores_metadata_baseline_rows(tmp_path: Path) -> None:
    """Every legacy period (2 of 2, share 1.0 > 0.5) gets a baseline at once at ratio 1.0:
    were baselines counted as revisions this would raise rebase_suspected. They are not."""
    store, store_dir, _ = _migrated_legacy_store(tmp_path)
    [report] = store.apply(
        [_row("2025-01", "102.4128", sha="s1"), _row("2025-02", "102.6799", sha="s1")]
    )
    assert (report.metadata_baseline, report.revised) == (2, 0)
    assert not report.rebase_suspected and report.rebase_ratio is None
    assert {r["revision_kind"] for r in _lines(store_dir)} == {"metadata_baseline"}


def test_pipeline_reports_metadata_revisions_apart_from_value_revisions(
    config: Config, tmp_path: Path
) -> None:
    """An OBS_COMMENT-only change in a published run is reported as metadata_revised in the
    manifest's invariant 7 record, never as revised, and raises no rebase alert. (OBS_COMMENT
    has no codelist; the committed structure fixture trims CL_DECIMALS to no codes.)"""
    first = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    assert first.status == "published"

    def comment(key: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
        if key == SA_KEY:
            for r in rows:
                r["OBS_COMMENT"] = "fixture comment"
        return rows

    second = run_live(config, "cpi-monthly", tmp_path, FakeTransport(data_hook=comment), tmp_path)
    assert second.status == "published", second.manifest["series"]
    inv7 = second.manifest["invariants"]["7_revisions"]
    assert inv7["tracked_metadata_attributes"] == list(TRACKED)
    by_key = {r["identity"]["series_key"]: r for r in inv7["reports"]}
    assert by_key[SA_KEY]["metadata_revised"] == 19 and by_key[SA_KEY]["revised"] == 0
    assert all(r["metadata_revised"] == 0 for k, r in by_key.items() if k != SA_KEY)
    assert inv7["rebase_suspected"] == []

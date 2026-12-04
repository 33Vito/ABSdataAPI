"""Invariant 7: revisions and lineage."""

from __future__ import annotations

import csv
from pathlib import Path

from absdataapi.config import Config
from absdataapi.fetch import RawSnapshot
from absdataapi.pipeline import process_snapshot, run_live
from absdataapi.revisions import RevisionStore
from conftest import SA_KEY, FakeTransport


def _row(
    period: str, value: str, *, version: str = "2.0.0", dataflow: str = "CPI", sha: str = "s1"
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
    }


def _store(tmp_path: Path) -> RevisionStore:
    return RevisionStore(tmp_path / "observations.csv", 0.5, 0.0005, "proposed")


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

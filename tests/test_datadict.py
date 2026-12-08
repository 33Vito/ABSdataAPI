"""data-dict.yaml seed and check, typed view, snapshots and the diff (prototype). Offline.

Decisions of 2026-12-09 under test: the dict is seeded once and curated, runs only check
against it; a typed Parquet view sits beside the unchanged string Parquet; the check and
the diff are monitor/report only; identical re-polls diff as "no changes".
"""

from __future__ import annotations

import copy
import itertools
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from absdataapi import __main__ as cli
from absdataapi import datadict, datadiff, pipeline
from absdataapi.__main__ import main
from absdataapi.config import Config, load_config
from absdataapi.fetch import RawSnapshot
from absdataapi.pipeline import run_live
from absdataapi.snapshots import (
    DATA_FILE,
    DICT_FILE,
    NO_CHANGES,
    TYPED_FILE,
    curated_dict_path,
    diff_snapshots,
    list_snapshots,
    load_manifest,
    per_pull_columns,
    read_parquet,
    snapshot_run,
)
from absdataapi.structure import parse_dsd
from absdataapi.typedview import OBS_VALUE_TYPE, TypedViewError, typed_table
from conftest import ORIGINAL_KEY, FakeTransport, fixture_raw_config

REPO = Path(__file__).resolve().parents[1]
# Keys the data-dict spec 0.1.0 schema allows (tidyverse/data-dict schema.yaml, closed
# objects); anything else is rejected by `data-dict validate-spec` with error Q-1-18.
SPEC_TOP_KEYS = {
    "$version", "$learn_more", "name", "label", "description", "details", "origin",
    "todo", "tables", "relationships", "glossary", "version",
}  # fmt: skip
SPEC_TABLE_KEYS = {
    "name", "label", "description", "details", "todo", "source", "columns", "assert",
    "definitions", "display",
}  # fmt: skip
SPEC_COLUMN_KEYS = {
    "name", "label", "description", "details", "todo", "display", "units", "time_zone",
    "type", "values", "range", "constraints", "examples", "fields",
}  # fmt: skip
IGNORE = ("run_id", "fetched_at_utc", "raw_record_seq", "raw_sha256")
REVISED_PERIOD = "2025-08"


def _published(config: Config, outputs: Path, repo: Path, transport: FakeTransport) -> str:
    result = run_live(config, "cpi-monthly", outputs, transport, repo)
    assert result.status == "published"
    return result.run_id


def _revise(key: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    for r in rows:
        if key == ORIGINAL_KEY and r["TIME_PERIOD"] == REVISED_PERIOD:
            r["OBS_VALUE"] = str(float(r["OBS_VALUE"]) + 0.1)
    return rows


def _seed_doc(config: Config, outputs: Path, run_id: str) -> dict[str, Any]:
    flow = config.dataflow("cpi-monthly")
    manifest = load_manifest(config, "cpi-monthly", outputs, run_id)
    manifest.pop("_path")
    raw = RawSnapshot.open(outputs / "raw" / run_id)
    (rec,) = [r for r in raw.records if r.kind == "structure"]
    body = raw.body(rec)
    dsd = parse_dsd(body, flow.agency, flow.id, flow.version)
    columns, rows, _ = read_parquet(Path(manifest["outputs"]["files"]["parquet"]["path"]))
    return datadict.seed(body, dsd, rows, columns, manifest)


def _write_dict(doc: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(datadict.dump(doc), encoding="utf-8")
    return path


@pytest.fixture
def seeded(config: Config, tmp_path: Path) -> tuple[Path, str, dict[str, Any]]:
    """A published run and a dict seeded from it, written where a curated dict would be."""
    out = tmp_path / "out"
    run_id = _published(config, out, tmp_path, FakeTransport())
    doc = _seed_doc(config, out, run_id)
    return _write_dict(doc, tmp_path / "cfg" / "data-dict" / "cpi-monthly.yaml"), run_id, doc


def test_seed_uses_only_spec_keys_describes_the_dsd_and_holds_no_per_pull_text(
    seeded: tuple[Path, str, dict[str, Any]],
) -> None:
    _path, run_id, doc = seeded
    assert set(doc) <= SPEC_TOP_KEYS
    assert "version" not in doc  # no data hash: the dict is not tied to one pull
    assert doc["$version"] == "0.1.0"
    assert doc["name"] == "abs-cpi-2.0.0"
    assert "Retrieved" not in doc["details"] and run_id not in doc["details"]
    assert "startPeriod" not in doc["details"]
    (table,) = doc["tables"]
    assert set(table) <= SPEC_TABLE_KEYS
    assert table["source"] == {"parquet": TYPED_FILE}
    cols = {c["name"]: c for c in table["columns"]}
    for c in cols.values():
        assert set(c) <= SPEC_COLUMN_KEYS, c["name"]
        assert "" not in (c.get("examples") or []), c["name"]
    assert datadict.primary_key(doc) == ["series_key", "time_period"]
    # The fixture's CL_DECIMALS has no codes and the run has no DECIMALS value: the seed
    # leaves a todo for the curator instead of inventing an example.
    assert cols["decimals"]["todo"] and cols["decimals_label"]["todo"]
    assert "type" not in cols["decimals"] and "type" not in cols["decimals_label"]
    assert cols["tsest"]["type"] == "enum"
    assert set(cols["tsest"]["values"]) == {"10", "20"}
    assert "CL_TSEST(1.0.0)" in cols["tsest"]["details"]
    assert cols["obs_value"]["type"] == "number(quantity)"
    assert cols["obs_value"]["range"] == [float("-inf"), float("inf")]
    assert cols["dataflow_version"]["values"] == ["2.0.0"]


def test_seed_of_two_identical_pulls_differs_only_in_provenance_examples(
    config: Config, tmp_path: Path
) -> None:
    """Only the examples of per-pull provenance columns come from the seeding pull."""
    out = tmp_path / "out"
    docs = [
        _seed_doc(config, out, _published(config, out, tmp_path, FakeTransport())) for _ in "ab"
    ]
    for doc in docs:
        for c in datadict.table_columns(doc):
            if c["name"] in IGNORE:
                c.pop("examples")
    assert datadict.dump(docs[0]) == datadict.dump(docs[1])


def test_typed_view_has_decimal_obs_value_and_real_nulls() -> None:
    strings = pa.table(
        {
            "obs_value": ["104.91", "", "4.86483265"],
            "obs_status": ["", "m", ""],
            "series_key": ["A", "A", "B"],
        },
        schema=pa.schema([(c, pa.string()) for c in ("obs_value", "obs_status", "series_key")]),
    )
    typed = typed_table(strings)
    assert typed.column_names == strings.column_names
    assert typed.schema.field("obs_value").type == OBS_VALUE_TYPE
    assert typed.schema.field("obs_status").type == pa.string()
    assert typed.column("obs_value").to_pylist() == [
        Decimal("104.910000000000"),
        None,
        Decimal("4.864832650000"),
    ]
    assert typed.column("obs_status").to_pylist() == [None, "m", None]


@pytest.mark.parametrize("value", ["1.1234567890123", "n/a", "NaN"])
def test_typed_view_refuses_values_it_cannot_hold_exactly(value: str) -> None:
    strings = pa.table({"obs_value": pa.array([value], pa.string())})
    with pytest.raises(TypedViewError):
        typed_table(strings)


def test_snapshot_checks_the_typed_view_against_the_curated_dict(
    config: Config, tmp_path: Path, seeded: tuple[Path, str, dict[str, Any]]
) -> None:
    dict_path, run_id, _doc = seeded
    out = tmp_path / "out"
    result = snapshot_run(config, "cpi-monthly", out, run_id, tmp_path / "snaps", dict_path)
    path, meta = result.path, result.meta
    assert {p.name for p in path.iterdir()} == {DATA_FILE, TYPED_FILE, DICT_FILE, "meta.json"}
    # The curated dict is copied byte for byte and identified by path and sha256.
    assert (path / DICT_FILE).read_bytes() == dict_path.read_bytes()
    assert meta["dict"]["curated_path"] == str(dict_path)
    assert len(meta["dict"]["sha256"]) == 64
    assert meta["check"]["result"] == "pass" and meta["check"]["checked_file"] == TYPED_FILE
    assert meta["check"]["problems"] == []
    assert meta["typed_view"]["typed_columns"] == {"obs_value": str(OBS_VALUE_TYPE)}
    # The string Parquet is the published file, bytes unchanged.
    manifest = load_manifest(config, "cpi-monthly", out, run_id)
    published = Path(manifest["outputs"]["files"]["parquet"]["path"])
    assert (path / DATA_FILE).read_bytes() == published.read_bytes()
    assert set(pq.read_schema(path / DATA_FILE).types) == {pa.string()}
    typed_schema = pq.read_schema(path / TYPED_FILE)
    assert typed_schema.names == pq.read_schema(path / DATA_FILE).names
    assert meta["data"]["content_hash"] == manifest["outputs"]["content_hash"]
    assert meta["revision_store"]["new"] == 38 and meta["revision_store"]["added"] == 38


def test_snapshot_without_a_curated_dict_records_the_check_as_skipped(
    config: Config, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    run_id = _published(config, out, tmp_path, FakeTransport())
    missing = tmp_path / "cfg" / "data-dict" / "cpi-monthly.yaml"
    result = snapshot_run(config, "cpi-monthly", out, run_id, tmp_path / "snaps", missing)
    assert result.meta["check"]["result"] == "skipped"
    assert result.meta["dict"]["file"] is None
    assert not (result.path / DICT_FILE).exists()


def test_validate_reports_each_drift_class(
    config: Config, tmp_path: Path, seeded: tuple[Path, str, dict[str, Any]]
) -> None:
    dict_path, run_id, doc = seeded
    snap = snapshot_run(config, "cpi-monthly", tmp_path / "out", run_id, tmp_path / "s", dict_path)
    columns, rows, _ = read_parquet(snap.path / DATA_FILE)
    bad = copy.deepcopy(rows)
    bad[0]["tsest"] = "99"  # unknown code
    bad[1]["obs_value"] = "n/a"  # not a number
    bad[2]["series_key"] = ""  # null in a primary key column
    bad.append(dict(bad[3]))  # duplicate primary key
    for r in bad:
        r["new_col"] = "x"
        del r["vintage"]
    cols = [c for c in columns if c != "vintage"] + ["new_col"]
    found = {(p.code, p.column): p for p in datadict.validate(doc, bad, cols)}
    assert found[("D04", "tsest")].samples == ("99",)
    assert found[("M01", "obs_value")].samples == ("n/a",)
    assert found[("D01", "series_key")].count == 1
    assert found[("D02", "series_key+time_period")].count == 1
    assert found[("M02", "vintage")].severity == "error"
    assert found[("M03", "new_col")].severity == "warning"
    assert datadict.summary(list(found.values()))["result"] == "fail"


def test_diff_tables_groups_edits_and_finds_added_and_dropped_rows() -> None:
    key = ["series_key", "time_period"]
    old = [
        {"series_key": "A", "time_period": "1", "obs_value": "1.0", "run_id": "r1"},
        {"series_key": "A", "time_period": "2", "obs_value": "2.0", "run_id": "r1"},
        {"series_key": "A", "time_period": "3", "obs_value": "3.0", "run_id": "r1"},
    ]
    new = [
        {"series_key": "A", "time_period": "2", "obs_value": "2.5", "run_id": "r2", "x": ""},
        {"series_key": "A", "time_period": "3", "obs_value": "3.0", "run_id": "r2", "x": ""},
        {"series_key": "A", "time_period": "4", "obs_value": "4.0", "run_id": "r2", "x": ""},
    ]
    d = datadiff.diff_tables(
        old,
        new,
        list(old[0]),
        list(new[0]),
        key,
        ignore=("run_id",),
        old_types={"obs_value": "number(quantity)"},
        new_types={"obs_value": "string"},
    )
    assert d.row_add == [("A", "4")]
    assert d.row_drop == [("A", "1")]
    assert d.col_add == ["x"]
    assert d.col_type_edit == [("obs_value", "number(quantity)", "string")]
    (edit,) = d.row_edits
    assert edit.columns == ("obs_value",) and edit.keys == [("A", "2")]
    assert edit.cells == [{"obs_value": ("2.0", "2.5")}]
    assert d.lines()[0] == "table_key([series_key, time_period], basis: declared)"
    assert "row_edit(rows: 1, changes: 1, columns: [obs_value])" in d.lines()
    report = datadiff.render_report("t", d, None)
    assert "| A | 2 | obs_value | 2.0 | 2.5 | 0.5 |" in report


def test_diff_tables_refuses_duplicate_keys() -> None:
    rows = [{"k": "1", "v": "a"}, {"k": "1", "v": "b"}]
    with pytest.raises(ValueError, match="duplicate key"):
        datadiff.diff_tables(rows, rows, ["k", "v"], ["k", "v"], ["k"])


def test_diff_dicts_reports_codes_contract_and_prose() -> None:
    col: dict[str, Any] = {
        "name": "tsest",
        "type": "enum",
        "values": {"10": "Original", "20": "SA"},
    }
    old: dict[str, Any] = {"name": "d", "tables": [{"name": "observations", "columns": [col]}]}
    new = copy.deepcopy(old)
    new_col = new["tables"][0]["columns"][0]
    new_col["values"] = {"10": "Original", "20": "Seasonally Adjusted", "30": "Trend"}
    new_col["constraints"] = ["required"]
    new["tables"][0]["columns"].append({"name": "extra", "type": "string"})
    d = datadiff.diff_dicts(old, new)
    assert d.codes_added == {"tsest": ["30"]}
    assert d.codes_relabelled == {"tsest": [("20", "SA", "Seasonally Adjusted")]}
    assert d.contract == [("tsest", "constraints", None, ["required"])]
    assert d.col_add == ["extra"]
    assert datadiff.diff_dicts(old, copy.deepcopy(old)).unchanged


def test_second_snapshot_diffs_a_revision_against_the_same_curated_dict(
    config: Config, tmp_path: Path, seeded: tuple[Path, str, dict[str, Any]]
) -> None:
    dict_path, first, _doc = seeded
    out, snaps = tmp_path / "out", tmp_path / "snaps"
    snapshot_run(config, "cpi-monthly", out, first, snaps, dict_path)
    second = _published(config, out, tmp_path, FakeTransport(data_hook=_revise))
    result = snapshot_run(config, "cpi-monthly", out, second, snaps, dict_path)
    assert result.previous is not None and result.previous.name == first
    assert result.meta["check"]["result"] == "pass"
    assert result.meta["revision_store"]["revised"] == 1
    old, new = list_snapshots(snaps, config.dataflow("cpi-monthly"))
    d = diff_snapshots(old, new, IGNORE)
    assert d.verdict == "changes"
    assert not d.table.row_add and not d.table.row_drop
    (edit,) = d.table.row_edits
    assert edit.keys == [(ORIGINAL_KEY, REVISED_PERIOD)]
    assert set(edit.columns) == {"obs_value"}
    assert d.dicts.unchanged  # one curated dict: nothing per pull to report
    assert "## Changed values: obs_value (1 rows)" in d.report


def test_identical_pulls_differing_only_in_run_id_and_fetch_time_report_no_changes(
    config: Config,
    tmp_path: Path,
    seeded: tuple[Path, str, dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dict_path, _seed_run, _doc = seeded
    # A fresh store and outputs, and a clock that moves on every request, so the two
    # pulls carry different run ids and fetched_at_utc values but identical raw bytes.
    ticks = itertools.count()
    real_fetch_live = pipeline.fetch_live

    def fetch_live(*args: Any, **kwargs: Any) -> Any:
        kwargs["clock"] = lambda: f"2026-12-09T00:00:{next(ticks):02d}.000000Z"
        return real_fetch_live(*args, **kwargs)

    monkeypatch.setattr(pipeline, "fetch_live", fetch_live)
    out, snaps = tmp_path / "out2", tmp_path / "snaps2"
    runs = [_published(config, out, tmp_path, FakeTransport()) for _ in range(2)]
    for run_id in runs:
        snapshot_run(config, "cpi-monthly", out, run_id, snaps, dict_path)
    m1, m2 = (load_manifest(config, "cpi-monthly", out, r) for r in runs)
    assert runs[0] != runs[1]
    assert {r["fetched_at_utc"] for r in m1["requests"]}.isdisjoint(
        r["fetched_at_utc"] for r in m2["requests"]
    )
    # content_hash covers fetched_at_utc, so it differs: it must not decide "no changes".
    assert m1["outputs"]["content_hash"] != m2["outputs"]["content_hash"]
    old, new = list_snapshots(snaps, config.dataflow("cpi-monthly"))
    d = diff_snapshots(old, new, per_pull_columns(config))
    assert d.revision_store["added"] == 0 and d.revision_store["replayed"] == 38
    assert d.table.unchanged and d.dicts.unchanged
    assert d.dicts.lines() == []
    assert d.verdict == NO_CHANGES
    summary = d.report.split("## Summary", 1)[1].split("```")[1]
    assert summary.strip().splitlines() == [
        "table_key([series_key, time_period], basis: declared)",
        "no changes",
    ]


def test_diff_says_changes_when_the_revision_store_added_rows(
    config: Config, tmp_path: Path, seeded: tuple[Path, str, dict[str, Any]]
) -> None:
    dict_path, first, _doc = seeded
    out, snaps = tmp_path / "out", tmp_path / "snaps"
    snapshot_run(config, "cpi-monthly", out, first, snaps, dict_path)
    second = _published(config, out, tmp_path, FakeTransport())
    snapshot_run(config, "cpi-monthly", out, second, snaps, dict_path)
    old, new = list_snapshots(snaps, config.dataflow("cpi-monthly"))
    # Same data, but pretend the store recorded a metadata revision for the new run.
    meta_path = new / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["revision_store"]["metadata_revised"] = 1
    meta["revision_store"]["added"] = 1
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    d = diff_snapshots(old, new, per_pull_columns(config))
    assert d.table.unchanged and d.verdict == "changes"


def _cli_setup(tmp_path: Path) -> tuple[Path, Path, list[str], Config]:
    cfg_path = tmp_path / "cfg" / "dataflows.yaml"
    cfg_path.parent.mkdir(parents=True)
    cfg_path.write_text(yaml.safe_dump(fixture_raw_config(), sort_keys=False), encoding="utf-8")
    outputs = tmp_path / "outputs"
    base = ["--config", str(cfg_path), "--outputs", str(outputs), "--repo", str(tmp_path)]
    return cfg_path, outputs, base, load_config(cfg_path)


def test_cli_seed_once_then_runs_only_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path, outputs, base, config = _cli_setup(tmp_path)
    monkeypatch.setattr(cli, "HttpxTransport", lambda _ua: FakeTransport())
    assert main([*base, "run", "--dataflow", "cpi-monthly", "--snapshot"]) == 0
    assert "check=skipped" in capsys.readouterr().out
    first = sorted((outputs / "raw").iterdir())[0].name
    dest = curated_dict_path(cfg_path, "cpi-monthly")
    assert main([*base, "seed", "--dataflow", "cpi-monthly", "--run-id", first]) == 0
    assert dest.exists() and f"seeded={dest}" in capsys.readouterr().out
    seeded_bytes = dest.read_bytes()
    # A second seed refuses to overwrite the curated file.
    assert main([*base, "seed", "--dataflow", "cpi-monthly", "--run-id", first]) == 7
    assert dest.read_bytes() == seeded_bytes
    capsys.readouterr()
    for _ in range(2):
        assert main([*base, "run", "--dataflow", "cpi-monthly", "--snapshot"]) == 0
    out = capsys.readouterr().out
    assert dest.read_bytes() == seeded_bytes  # runs never rewrite the dict
    assert out.count("check=pass file=data.typed.parquet errors=0") == 2
    assert out.count("diff_verdict=") == 2
    assert out.rstrip().splitlines()[-2] == "diff_verdict=no changes"
    snaps = list_snapshots(outputs / "snapshots", config.dataflow("cpi-monthly"))
    assert (snaps[-1] / "diff-from-previous.md").exists()
    assert main(["validate", "--dict", str(dest), "--data", str(snaps[-1] / TYPED_FILE)]) == 0


def test_a_failing_check_still_publishes_and_raises_no_alert(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path, outputs, base, config = _cli_setup(tmp_path)
    monkeypatch.setattr(cli, "HttpxTransport", lambda _ua: FakeTransport())
    first = _published(config, outputs, tmp_path, FakeTransport())
    doc = _seed_doc(config, outputs, first)
    cols = {c["name"]: c for c in datadict.table_columns(doc)}
    cols["tsest"]["values"] = {"20": cols["tsest"]["values"]["20"]}  # drop code 10
    cols["obs_value"]["type"] = "boolean"
    _write_dict(doc, curated_dict_path(cfg_path, "cpi-monthly"))

    assert main([*base, "run", "--dataflow", "cpi-monthly", "--snapshot"]) == 0
    out = capsys.readouterr().out
    assert "status=published" in out
    assert "check=fail" in out and "D04" in out and "M01" in out
    manifest_path = Path(out.split("manifest=", 1)[1].split()[0])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "published"
    text = json.dumps(manifest)
    assert "data-dict" not in text and "check" not in json.dumps(manifest["alerts"])
    snap = list_snapshots(outputs / "snapshots", config.dataflow("cpi-monthly"))[-1]
    meta = json.loads((snap / "meta.json").read_text(encoding="utf-8"))
    assert meta["check"]["result"] == "fail"


def test_a_snapshot_error_does_not_change_the_run_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _cfg, _outputs, base, _config = _cli_setup(tmp_path)
    monkeypatch.setattr(cli, "HttpxTransport", lambda _ua: FakeTransport())

    def broken(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("disk full")

    monkeypatch.setattr(cli, "snapshot_run", broken)
    assert main([*base, "run", "--dataflow", "cpi-monthly", "--snapshot"]) == 0
    captured = capsys.readouterr()
    assert "status=published" in captured.out
    assert "snapshot_error=RuntimeError: disk full" in captured.err


def test_committed_curated_dicts_use_spec_keys_and_pass_on_the_fixture_run(
    config: Config, tmp_path: Path
) -> None:
    curated = sorted((REPO / "config" / "data-dict").glob("*.yaml"))
    assert {p.stem for p in curated} >= {"cpi-monthly"}
    for path in curated:
        doc = datadict.load(path)
        assert set(doc) <= SPEC_TOP_KEYS, path
        for table in doc["tables"]:
            assert set(table) <= SPEC_TABLE_KEYS, path
            for c in table["columns"]:
                assert set(c) <= SPEC_COLUMN_KEYS, (path, c["name"])
    out = tmp_path / "out"
    run_id = _published(config, out, tmp_path, FakeTransport())
    cpi = curated_dict_path(REPO / "config" / "dataflows.yaml", "cpi-monthly")
    result = snapshot_run(config, "cpi-monthly", out, run_id, tmp_path / "snaps", cpi)
    assert result.meta["check"]["result"] == "pass", result.meta["check"]["problems"]


def test_report_shows_changed_lines_of_multiline_dataset_text() -> None:
    old = {"name": "d", "details": "- a\n- retrieved 1\n", "tables": []}
    new = {"name": "d", "details": "- a\n- retrieved 2\n", "tables": []}
    table = datadiff.diff_tables([], [], ["k"], ["k"], ["k"])
    report = datadiff.render_report("t", table, datadiff.diff_dicts(old, new))
    assert "  - `-- retrieved 1`" in report and "  - `+- retrieved 2`" in report
    assert "- a`" not in report

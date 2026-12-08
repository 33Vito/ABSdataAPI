"""data-dict.yaml generation and validation, snapshots, and the diff (prototype). Offline."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from absdataapi import datadict, datadiff
from absdataapi.__main__ import main
from absdataapi.config import Config, load_config
from absdataapi.pipeline import run_live
from absdataapi.snapshots import (
    DATA_FILE,
    DICT_FILE,
    diff_snapshots,
    list_snapshots,
    per_pull_columns,
    read_parquet,
    snapshot_run,
)
from conftest import ORIGINAL_KEY, FakeTransport, fixture_raw_config

# Keys the data-dict spec 0.1.0 schema allows (tidyverse/data-dict schema.yaml, closed
# objects); anything else is rejected by `data-dict validate-spec` (S64).
SPEC_TOP_KEYS = {
    "$version", "$learn_more", "name", "label", "description", "details", "origin",
    "todo", "tables", "relationships", "glossary", "version",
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


@pytest.fixture
def snap(config: Config, tmp_path: Path) -> tuple[Path, dict[str, Any]]:
    run_id = _published(config, tmp_path / "out", tmp_path, FakeTransport())
    result = snapshot_run(config, "cpi-monthly", tmp_path / "out", run_id, tmp_path / "snaps")
    return result.path, result.meta


def test_generated_dict_uses_only_data_dict_spec_keys_and_describes_the_dsd(
    snap: tuple[Path, dict[str, Any]],
) -> None:
    path, _meta = snap
    doc = yaml.safe_load((path / DICT_FILE).read_text(encoding="utf-8"))
    assert set(doc) <= SPEC_TOP_KEYS
    assert doc["$version"] == "0.1.0"
    assert doc["name"] == "abs-cpi-2.0.0"
    assert "data.api.abs.gov.au" in doc["details"] and "Retrieved (UTC)" in doc["details"]
    (table,) = doc["tables"]
    assert table["source"] == {"parquet": DATA_FILE}
    cols = {c["name"]: c for c in table["columns"]}
    for c in cols.values():
        assert set(c) <= SPEC_COLUMN_KEYS, c["name"]
    assert datadict.primary_key(doc) == ["series_key", "time_period"]
    # Dimension codes are enums over the DSD-pinned codelist, with labels.
    assert cols["tsest"]["type"] == "enum"
    assert set(cols["tsest"]["values"]) == {"10", "20"}
    assert "CL_TSEST(1.0.0)" in cols["tsest"]["details"]
    assert cols["obs_value"]["type"] == "number(quantity)"
    assert len(cols["obs_value"]["range"]) == 2
    # A codelist with no codes in the structure response falls back to string.
    assert cols["decimals"].get("type") != "enum"
    assert cols["dataflow_version"]["values"] == ["2.0.0"]


def test_snapshot_stores_data_dict_and_meta_and_validates_clean(
    snap: tuple[Path, dict[str, Any]],
) -> None:
    path, meta = snap
    assert {p.name for p in path.iterdir()} == {DATA_FILE, DICT_FILE, "meta.json"}
    assert meta["validation"]["against_own_dict"]["result"] == "pass"
    assert meta["validation"]["against_own_dict"]["problems"] == []
    assert meta["validation"]["against_previous_dict"] is None
    assert meta["data"]["rows"] == 38
    assert all(r["url"].startswith("https://") for r in meta["requests"])


def _rows(path: Path) -> tuple[list[str], list[dict[str, Any]], dict[str, Any]]:
    columns, rows, _ = read_parquet(path / DATA_FILE)
    return columns, rows, datadict.load(path / DICT_FILE)


def test_validate_reports_each_drift_class(snap: tuple[Path, dict[str, Any]]) -> None:
    columns, rows, doc = _rows(snap[0])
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


def test_second_snapshot_validates_against_previous_dict_and_diffs_a_revision(
    config: Config, tmp_path: Path
) -> None:
    out, snaps = tmp_path / "out", tmp_path / "snaps"
    first = _published(config, out, tmp_path, FakeTransport())
    snapshot_run(config, "cpi-monthly", out, first, snaps)
    second = _published(config, out, tmp_path, FakeTransport(data_hook=_revise))
    result = snapshot_run(config, "cpi-monthly", out, second, snaps)
    assert result.previous is not None and result.previous.name == first
    assert result.meta["validation"]["against_previous_dict"]["result"] == "pass"
    old, new = list_snapshots(snaps, config.dataflow("cpi-monthly"))
    d = diff_snapshots(old, new, IGNORE)
    assert not d.table.row_add and not d.table.row_drop
    (edit,) = d.table.row_edits
    assert edit.keys == [(ORIGINAL_KEY, REVISED_PERIOD)]
    assert set(edit.columns) == {"obs_value"}
    # Retrieval time and run id live in `details`; the data hash in `version` moves
    # because a value was revised.
    assert {k for k, _, _ in d.dicts.dataset} == {"details", "version"}
    assert "## Changed values: obs_value (1 rows)" in d.report


def test_identical_data_keeps_the_dict_version(config: Config, tmp_path: Path) -> None:
    out, snaps = tmp_path / "out", tmp_path / "snaps"
    for _ in range(2):
        run_id = _published(config, out, tmp_path, FakeTransport())
        last = snapshot_run(config, "cpi-monthly", out, run_id, snaps)
    old, new = list_snapshots(snaps, config.dataflow("cpi-monthly"))
    d = diff_snapshots(old, new, per_pull_columns(config))
    assert d.table.unchanged
    assert [k for k, _, _ in d.dicts.dataset] == ["details"]
    assert last.meta["data"]["data_hash_excludes"] == list(IGNORE)


def test_cli_run_with_snapshot_then_validate_and_diff(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg_path = tmp_path / "dataflows.yaml"
    cfg_path.write_text(yaml.safe_dump(fixture_raw_config(), sort_keys=False), encoding="utf-8")
    outputs = tmp_path / "outputs"
    config = load_config(cfg_path)
    first = _published(config, outputs, tmp_path, FakeTransport())
    base = ["--config", str(cfg_path), "--outputs", str(outputs), "--repo", str(tmp_path)]
    assert main([*base, "snapshot", "--dataflow", "cpi-monthly", "--run-id", first]) == 0
    assert "previous_snapshot=none" in capsys.readouterr().out
    second = _published(config, outputs, tmp_path, FakeTransport(data_hook=_revise))
    assert main([*base, "snapshot", "--dataflow", "cpi-monthly", "--run-id", second]) == 0
    out = capsys.readouterr().out
    assert "validate_previous_dict=pass" in out
    assert "> row_edit(rows: 1, changes: 1, columns: [obs_value])" in out
    snap_dir = Path(out.split("snapshot=", 1)[1].split()[0])
    assert (snap_dir / "diff-from-previous.md").exists()
    assert (
        main(["validate", "--dict", str(snap_dir / DICT_FILE), "--data", str(snap_dir / DATA_FILE)])
        == 0
    )
    assert "result=pass errors=0 warnings=0" in capsys.readouterr().out
    meta = json.loads((snap_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["validation"]["against_previous_dict"]["previous_run_id"] == first


def test_report_shows_changed_lines_of_multiline_dataset_text() -> None:
    old = {"name": "d", "details": "- a\n- retrieved 1\n", "tables": []}
    new = {"name": "d", "details": "- a\n- retrieved 2\n", "tables": []}
    table = datadiff.diff_tables([], [], ["k"], ["k"], ["k"])
    report = datadiff.render_report("t", table, datadiff.diff_dicts(old, new))
    assert "  - `-- retrieved 1`" in report and "  - `+- retrieved 2`" in report
    assert "- a`" not in report

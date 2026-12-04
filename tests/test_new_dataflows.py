"""CPI_Q, LF, ANA_AGG and WPI: config loading, structure pins, base modes, end-to-end runs.

Fixtures are trimmed copies of live responses (tests/fixtures/sources.yaml). Each
structure fixture keeps the pinned DSD object and every small codelist byte-for-byte as
served, so those objects must hash to the committed config pins. Codelists cut down to
the codes the data fixtures use hash differently and are re-pinned to the fixture.
"""

from __future__ import annotations

import copy
import csv
import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from absdataapi.config import ConfigError, DataflowConfig, load_config
from absdataapi.invariants import (
    SeriesResult,
    check_base,
    expected_latest_period,
    publication_gate,
    staleness_alert,
    staleness_evaluated,
)
from absdataapi.pipeline import regenerate, run_live
from absdataapi.structure import Dsd, check_structure, object_hashes, parse_dsd, parse_versions
from conftest import (
    CONFIG_PATH,
    FIXTURES,
    FakeTransport,
    build_config,
    fixture_raw_config,
    raw_config,
    read_rows,
)

# name -> (fixture prefix, data fixtures by key, fixture window)
FLOWS: dict[str, tuple[str, dict[str, str], tuple[str, str]]] = {
    "cpi-quarterly": (
        "cpiq",
        {
            "1.999902.20.50.Q": "data-cpiq-tm-fy.csv",
            "1.999901.20.50.Q": "data-cpiq-ag-fy.csv",
        },
        ("2011-Q3", "2012-Q2"),
    ),
    "lf-monthly": (
        "lf",
        {
            "M13.3.1599.20.AUS.M": "data-lf-ur-sa.csv",
            "M13.3.1599.10.AUS.M": "data-lf-ur-orig.csv",
            "M3.3.1599.20.AUS.M": "data-lf-emp-sa.csv",
        },
        ("2026-07", "2026-10"),
    ),
    "ana-agg-quarterly": (
        "ana-agg",
        {
            "M1.GPM.20.AUS.Q": "data-ana-m1-sa-fy.csv",
            "M1.GPM.10.AUS.Q": "data-ana-m1-orig-fy.csv",
            "M3.GPM.10.AUS.Q": "data-ana-m3-orig-fy.csv",
        },
        ("2024-Q3", "2025-Q2"),
    ),
    "wpi-quarterly": (
        "wpi",
        {
            "1.THRPEB.7.TOT.10.AUS.Q": "data-wpi-orig-fy.csv",
            "1.THRPEB.7.TOT.20.AUS.Q": "data-wpi-sa-fy.csv",
        },
        ("2008-Q3", "2009-Q2"),
    ),
}
NEW = sorted(FLOWS)
# Codelists in each structure fixture cut down to the codes the data fixtures use.
TRIMMED = {
    "cpi-quarterly": {"CL_CPI_INDEX_17", "CL_CPI_REGION", "CL_FREQ", "CL_OBS_STATUS"}
    | {"CL_UNIT_MEASURE"},
    "lf-monthly": {"CL_FREQ", "CL_LF_AGE", "CL_LF_MEASURE", "CL_OBS_STATUS", "CL_STATE"}
    | {"CL_UNIT_MEASURE", "CL_UNIT_MULT"},
    "ana-agg-quarterly": {"CL_ANA_AGG_ITEM", "CL_FREQ", "CL_OBS_STATUS", "CL_STATE"}
    | {"CL_UNIT_MEASURE", "CL_UNIT_MULT"},
    "wpi-quarterly": {"CL_ANZSIC_2006", "CL_BASE_PERIOD", "CL_FREQ", "CL_OBS_STATUS"}
    | {"CL_STATE", "CL_UNIT_MEASURE"},
}


def _index(raw: dict[str, Any], name: str) -> int:
    return next(i for i, f in enumerate(raw["dataflows"]) if f["name"] == name)


def _structure_bytes(name: str) -> bytes:
    return (FIXTURES / f"{FLOWS[name][0]}-structure.json").read_bytes()


def _versions_bytes(name: str) -> bytes:
    return (FIXTURES / f"{FLOWS[name][0]}-versions.json").read_bytes()


def _flow_raw(name: str, structure: bytes | None = None) -> dict[str, Any]:
    """Committed config with this flow's bounds narrowed to the fixture window, and only
    the trimmed codelists re-pinned to the fixture (the DSD and untrimmed codelists keep
    their committed pins)."""
    raw = copy.deepcopy(fixture_raw_config())
    flow = raw["dataflows"][_index(raw, name)]
    start, end = FLOWS[name][2]
    for series in flow["series"]:
        series["start_period"], series["end_period"] = start, end
    pins = flow["pinned_structure"]["content_hashes"]
    served = object_hashes(structure or _structure_bytes(name), tuple(pins["volatile_fields"]))
    for entry in pins["codelists"]:
        if entry["id"] in TRIMMED[name]:
            entry["sha256"] = served.codelists[(entry["id"], entry["version"])]
    return raw


def _flow(name: str) -> DataflowConfig:
    return build_config(_flow_raw(name)).dataflow(name)


def _transport(name: str, **kwargs: Any) -> FakeTransport:
    transport = FakeTransport(
        versions=_versions_bytes(name), structure=_structure_bytes(name), **kwargs
    )
    transport.data = {key: read_rows(file) for key, file in FLOWS[name][1].items()}
    return transport


def _dsd(name: str) -> Dsd:
    flow = _flow(name)
    return parse_dsd(_structure_bytes(name), flow.agency, flow.id, flow.version)


def _rows(name: str, key: str) -> list[dict[str, str]]:
    return read_rows(FLOWS[name][1][key])[1]


# --- config loading -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "flow_id", "version", "frequency", "arity", "n_series", "mode", "n_codelists"),
    [
        ("cpi-quarterly", "CPI_Q", "1.0.0", "Q", 5, 2, "fy_mean_100", 8),
        ("lf-monthly", "LF", "1.0.0", "M", 6, 3, "non_index", 10),
        ("ana-agg-quarterly", "ANA_AGG", "1.0.0", "Q", 5, 3, "cvm_reference_year", 8),
        ("wpi-quarterly", "WPI", "1.2.0", "Q", 7, 2, "fy_mean_100", 10),
    ],
)
def test_new_dataflow_loads_from_committed_config(
    name: str,
    flow_id: str,
    version: str,
    frequency: str,
    arity: int,
    n_series: int,
    mode: str,
    n_codelists: int,
) -> None:
    flow = load_config(CONFIG_PATH).dataflow(name)
    assert (flow.id, flow.version, flow.frequency) == (flow_id, version, frequency)
    assert len(flow.pinned_structure.dimensions) == arity
    assert all(len(s.key.split(".")) == arity for s in flow.series)
    assert len(flow.series) == n_series
    assert flow.base_invariant.mode == mode
    assert len(flow.pinned_structure.content_hashes.codelists) == n_codelists
    assert flow.evidence.verified_on == dt.date(2026, 12, 4)


def test_new_dataflows_pin_four_dsds_and_36_codelist_hashes() -> None:
    config = load_config(CONFIG_PATH)
    flows = [config.dataflow(n) for n in NEW]
    assert len({f.pinned_structure.content_hashes.dsd_sha256 for f in flows}) == 4
    assert sum(len(f.pinned_structure.content_hashes.codelists) for f in flows) == 36


def test_yoy_keys_are_not_pinned() -> None:
    config = load_config(CONFIG_PATH)
    keys = {s.key for f in config.dataflows for s in f.series}
    assert "3.999902.20.50.Q" not in keys
    assert "3.THRPEB.7.TOT.20.AUS.Q" not in keys


@pytest.mark.parametrize("name", NEW)
@pytest.mark.parametrize(
    "path",
    [
        (),
        ("pinned_structure",),
        ("pinned_structure", "content_hashes"),
        ("key_validation",),
        ("expected_coverage",),
        ("release_cadence",),
        ("base_invariant",),
        ("series", 0),
    ],
)
@pytest.mark.parametrize("field", ["evidence", "verified_on"])
def test_new_dataflow_rejects_missing_evidence(
    name: str, path: tuple[Any, ...], field: str
) -> None:
    raw = copy.deepcopy(raw_config())
    block: Any = raw["dataflows"][_index(raw, name)]
    for part in path:
        block = block[part]
    del block[field]
    with pytest.raises(ConfigError, match="evidence locator" if field == "evidence" else field):
        build_config(raw)


@pytest.mark.parametrize("name", NEW)
def test_new_dataflow_rejects_missing_dsd_hash(name: str) -> None:
    raw = copy.deepcopy(raw_config())
    del raw["dataflows"][_index(raw, name)]["pinned_structure"]["content_hashes"]["dsd_sha256"]
    with pytest.raises(ConfigError, match="dsd_sha256"):
        build_config(raw)


@pytest.mark.parametrize("name", NEW)
def test_new_dataflow_rejects_missing_codelist_hash(name: str) -> None:
    raw = copy.deepcopy(raw_config())
    pins = raw["dataflows"][_index(raw, name)]["pinned_structure"]["content_hashes"]
    pins["codelists"] = pins["codelists"][:-1]
    with pytest.raises(ConfigError, match="referenced codelists"):
        build_config(raw)


def _base_raw(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    raw = copy.deepcopy(raw_config())
    return raw, raw["dataflows"][_index(raw, name)]["base_invariant"]


@pytest.mark.parametrize(
    ("name", "mutate", "match"),
    [
        ("cpi-quarterly", lambda b: b.update(mode="fy_mean"), "mode"),
        ("cpi-quarterly", lambda b: b.update(comparison="tolerance"), "comparison"),
        ("cpi-quarterly", lambda b: b.pop("comparison_evidence"), "comparison_evidence"),
        ("cpi-quarterly", lambda b: b.pop("inferred_base_period"), "inferred_base_period"),
        ("cpi-quarterly", lambda b: b.update(reference_start_period="2010-Q3"), "reference"),
        ("wpi-quarterly", lambda b: b.update(assert_codes=["30"]), "asserted code"),
        ("wpi-quarterly", lambda b: b.update(reference_end_period="2008-Q2"), "after"),
        (
            "ana-agg-quarterly",
            lambda b: b.update(
                pairs=[{"key": "M1.GPM.10.AUS.Q", "companion_key": "M3.X.10.AUS.Q"}]
            ),
            "not a configured series",
        ),
        ("ana-agg-quarterly", lambda b: b.update(pairs=[]), "at least one pair"),
        ("ana-agg-quarterly", lambda b: b.update(reference_start_period="2024-Q1"), "reference"),
        ("lf-monthly", lambda b: b.pop("base_attribute"), "base_attribute"),
    ],
)
def test_new_dataflow_rejects_bad_base_invariant(name: str, mutate: Any, match: str) -> None:
    raw, base = _base_raw(name)
    mutate(base)
    with pytest.raises(ConfigError, match=match):
        build_config(raw)


@pytest.mark.parametrize(
    ("mutate", "match"),
    [
        (lambda c: c.pop("lag_days"), "lag_days"),
        (lambda c: c.update(rule="every_tuesday"), "rule"),
    ],
)
def test_loader_rejects_bad_release_cadence(mutate: Any, match: str) -> None:
    raw = copy.deepcopy(raw_config())
    mutate(raw["dataflows"][_index(raw, "cpi-quarterly")]["release_cadence"])
    with pytest.raises(ConfigError, match=match):
        build_config(raw)


# --- structure and codelist hashing ---------------------------------------------------


@pytest.mark.parametrize("name", NEW)
def test_fixture_dsd_and_untrimmed_codelists_hash_to_committed_pins(name: str) -> None:
    """The DSD object and the codelists kept as served hash to the §11 pins in config."""
    flow = load_config(CONFIG_PATH).dataflow(name)
    pins = flow.pinned_structure.content_hashes
    served = object_hashes(_structure_bytes(name), pins.volatile_fields)
    ps = flow.pinned_structure
    assert served.dsds[(ps.dsd_agency, ps.dsd_id, ps.dsd_version)] == pins.dsd_sha256
    untrimmed = {ref: sha for ref, sha in pins.codelists.items() if ref[0] not in TRIMMED[name]}
    assert untrimmed
    for ref, sha in untrimmed.items():
        assert served.codelists[ref] == sha, ref
    for ref, sha in pins.codelists.items():
        if ref[0] in TRIMMED[name]:
            assert served.codelists[ref] != sha, f"{ref} is listed as trimmed but is not"


def _check(name: str, structure: bytes) -> Any:
    flow = _flow(name)
    stubs = parse_versions(_versions_bytes(name), flow.agency, flow.id)
    dsd = parse_dsd(structure, flow.agency, flow.id, flow.version)
    hashes = object_hashes(structure, flow.pinned_structure.content_hashes.volatile_fields)
    return check_structure(flow.pinned_structure, flow.version, stubs, dsd, hashes)


@pytest.mark.parametrize("name", NEW)
def test_new_dataflow_structure_fixture_passes(name: str) -> None:
    result = _check(name, _structure_bytes(name))
    assert result.ok, result.quarantine
    assert result.alerts == []
    assert result.content_hashes is not None and result.content_hashes.all_equal
    assert len(result.content_hashes.rows) == 1 + len(
        _flow(name).pinned_structure.content_hashes.codelists
    )


def _mutated(name: str, change: Any) -> bytes:
    doc = json.loads(_structure_bytes(name))
    change(doc["data"])
    return json.dumps(doc).encode()


def test_wpi_changed_codelist_body_at_unchanged_version_quarantines(tmp_path: Path) -> None:
    def relabel(data: dict[str, Any]) -> None:
        cl = next(c for c in data["codelists"] if c["id"] == "CL_TSEST")
        cl["codes"][0]["name"] = cl["codes"][0]["name"] + " (changed)"

    body = _mutated("wpi-quarterly", relabel)
    result = _check("wpi-quarterly", body)
    assert not result.ok
    assert any("codelist CL_TSEST(1.0.0) body differs" in q for q in result.quarantine)
    # End to end: the run quarantines before any data request.
    transport = _transport("wpi-quarterly")
    transport.structure = body
    config = build_config(_flow_raw("wpi-quarterly"))
    run = run_live(config, "wpi-quarterly", tmp_path, transport, tmp_path)
    assert run.status == "quarantined"
    assert not any("/data/" in url for url in transport.calls)


def test_ana_agg_changed_dsd_body_at_unchanged_version_quarantines() -> None:
    def touch(data: dict[str, Any]) -> None:
        data["dataStructures"][0]["name"] = data["dataStructures"][0]["name"] + " (changed)"

    result = _check("ana-agg-quarterly", _mutated("ana-agg-quarterly", touch))
    assert not result.ok
    assert any("DSD ABS:ANA_AGG(1.0.0) body differs" in q for q in result.quarantine)


def test_lf_dimension_order_change_quarantines() -> None:
    def swap(data: dict[str, Any]) -> None:
        dims = data["dataStructures"][0]["dataStructureComponents"]["dimensionList"]["dimensions"]
        by_id = {d["id"]: d for d in dims}
        by_id["SEX"]["position"], by_id["AGE"]["position"] = (
            by_id["AGE"]["position"],
            by_id["SEX"]["position"],
        )

    result = _check("lf-monthly", _mutated("lf-monthly", swap))
    assert not result.ok
    assert any("dimensions" in q for q in result.quarantine)


# --- base modes --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "key", "label"),
    [
        ("cpi-quarterly", "1.999902.20.50.Q", "FY 2011-12 = 100.0"),
        ("cpi-quarterly", "1.999901.20.50.Q", "FY 2011-12 = 100.0"),
        ("wpi-quarterly", "1.THRPEB.7.TOT.10.AUS.Q", "FY 2008-09 = 100.0"),
    ],
)
def test_fy_mean_100_passes_on_asserted_keys(name: str, key: str, label: str) -> None:
    flow = _flow(name)
    series = next(s for s in flow.series if s.key == key)
    result = check_base(
        flow, _dsd(name), series, _rows(name, key), build_config(_flow_raw(name)).csv
    )
    assert result.status == "not_stated"
    assert result.note == "not stated in API"
    assert result.findings == []
    assert (result.inferred_base_period, result.inferred_base_method) == (label, "fy_mean_100")
    assert result.inferred_base_check == "pass"


def test_fy_mean_100_fail_is_an_unclassified_blocking_finding() -> None:
    name, key = "cpi-quarterly", "1.999902.20.50.Q"
    config = build_config(_flow_raw(name))
    flow = config.dataflow(name)
    rows = _rows(name, key)
    rows[0]["OBS_VALUE"] = "99.1983"
    result = check_base(flow, _dsd(name), flow.series[0], rows, config.csv)
    assert result.status == "not_stated"
    assert result.inferred_base_check == "fail"
    assert result.inferred_base_period == ""
    [finding] = result.findings
    assert finding.taxonomy is None
    assert publication_gate(result.findings, config.taxonomy) == result.findings


def test_fy_mean_100_fails_when_a_reference_period_is_missing() -> None:
    name, key = "wpi-quarterly", "1.THRPEB.7.TOT.10.AUS.Q"
    config = build_config(_flow_raw(name))
    flow = config.dataflow(name)
    rows = [r for r in _rows(name, key) if r["TIME_PERIOD"] != "2009-Q1"]
    result = check_base(flow, _dsd(name), flow.series[0], rows, config.csv)
    assert result.inferred_base_check == "fail"
    assert "2009-Q1" in result.findings[0].detail


def test_wpi_sa_is_not_asserted() -> None:
    """The SA FY 2008-09 mean is 100.125; it is not checked and raises nothing."""
    name, key = "wpi-quarterly", "1.THRPEB.7.TOT.20.AUS.Q"
    config = build_config(_flow_raw(name))
    flow = config.dataflow(name)
    rows = _rows(name, key)
    assert sum(float(r["OBS_VALUE"]) for r in rows) / 4 == pytest.approx(100.125)
    series = next(s for s in flow.series if s.key == key)
    result = check_base(flow, _dsd(name), series, rows, config.csv)
    assert result.status == "not_stated"
    assert result.findings == []
    assert (
        result.inferred_base_period,
        result.inferred_base_method,
        result.inferred_base_check,
    ) == ("", "", "")


def _ana_companions() -> dict[str, list[dict[str, str]]]:
    return {key: _rows("ana-agg-quarterly", key) for key in FLOWS["ana-agg-quarterly"][1]}


def test_cvm_reference_year_passes_on_original_m1_with_m3_companion() -> None:
    name = "ana-agg-quarterly"
    config = build_config(_flow_raw(name))
    flow = config.dataflow(name)
    series = next(s for s in flow.series if s.key == "M1.GPM.10.AUS.Q")
    companions = _ana_companions()
    result = check_base(flow, _dsd(name), series, companions[series.key], config.csv, companions)
    assert result.status == "not_stated"
    assert result.findings == []
    assert result.inferred_base_period == "FY 2024-25"
    assert result.inferred_base_method == "cvm_reference_year"
    assert result.inferred_base_check == "pass"
    assert "= 2788754" in result.inferred_base_detail
    assert "difference 0" in result.inferred_base_detail


def test_cvm_reference_year_fail_is_an_unclassified_blocking_finding() -> None:
    name = "ana-agg-quarterly"
    config = build_config(_flow_raw(name))
    flow = config.dataflow(name)
    series = next(s for s in flow.series if s.key == "M1.GPM.10.AUS.Q")
    companions = _ana_companions()
    companions["M3.GPM.10.AUS.Q"][0]["OBS_VALUE"] = "680645"  # off by one unit
    result = check_base(flow, _dsd(name), series, companions[series.key], config.csv, companions)
    assert result.status == "not_stated"
    assert result.inferred_base_check == "fail"
    assert result.inferred_base_period == ""
    assert "difference -1" in result.inferred_base_detail
    assert publication_gate(result.findings, config.taxonomy) == result.findings


def test_cvm_reference_year_fails_without_companion() -> None:
    name = "ana-agg-quarterly"
    config = build_config(_flow_raw(name))
    flow = config.dataflow(name)
    series = next(s for s in flow.series if s.key == "M1.GPM.10.AUS.Q")
    result = check_base(flow, _dsd(name), series, _rows(name, series.key), config.csv, {})
    assert result.inferred_base_check == "fail"
    assert result.findings and result.findings[0].taxonomy is None


@pytest.mark.parametrize("key", ["M1.GPM.20.AUS.Q", "M3.GPM.10.AUS.Q"])
def test_cvm_sa_and_companion_are_not_asserted(key: str) -> None:
    name = "ana-agg-quarterly"
    config = build_config(_flow_raw(name))
    flow = config.dataflow(name)
    series = next(s for s in flow.series if s.key == key)
    companions = _ana_companions()
    result = check_base(flow, _dsd(name), series, companions[key], config.csv, companions)
    assert result.status == "not_stated"
    assert result.findings == []
    assert (
        result.inferred_base_period,
        result.inferred_base_method,
        result.inferred_base_check,
    ) == ("", "", "")


@pytest.mark.parametrize("key", sorted(FLOWS["lf-monthly"][1]))
def test_non_index_stays_not_stated(key: str) -> None:
    name = "lf-monthly"
    config = build_config(_flow_raw(name))
    flow = config.dataflow(name)
    series = next(s for s in flow.series if s.key == key)
    result = check_base(flow, _dsd(name), series, _rows(name, key), config.csv)
    assert (result.status, result.note, result.findings) == ("not_stated", "not stated in API", [])
    assert result.inferred_base_method == ""


def test_delivered_base_code_where_none_is_configured_quarantines() -> None:
    name, key = "wpi-quarterly", "1.THRPEB.7.TOT.10.AUS.Q"
    config = build_config(_flow_raw(name))
    flow = config.dataflow(name)
    rows = _rows(name, key)
    for r in rows:
        r["BASE_PERIOD"] = "25"
    result = check_base(flow, _dsd(name), flow.series[0], rows, config.csv)
    assert result.status == "quarantined"
    assert publication_gate(result.findings, config.taxonomy) == result.findings


# --- end to end ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", NEW)
def test_new_dataflow_fixture_run_publishes_and_regenerates(name: str, tmp_path: Path) -> None:
    config = build_config(_flow_raw(name))
    result = run_live(config, name, tmp_path, _transport(name), tmp_path)
    assert result.status == "published", result.manifest["structure"]["check"]
    with Path(result.manifest["outputs"]["files"]["csv"]["path"]).open() as fh:
        rows = list(csv.DictReader(fh))
    n_periods = 4
    assert len(rows) == n_periods * len(FLOWS[name][1])
    assert {"inferred_base_period", "inferred_base_method", "inferred_base_check"} <= set(rows[0])
    assert all(r["base_period_status"] == "not_stated" for r in rows)
    assert all(r["base_period_note"] == "not stated in API" for r in rows)
    flow = config.dataflow(name)
    dims = [d.id.lower() for d in flow.pinned_structure.dimensions]
    assert all(r["series_key"] == ".".join(r[d] for d in dims) for r in rows)
    assert result.manifest["inferred_base"]["mode"] == flow.base_invariant.mode
    rebuilt = regenerate(config, name, tmp_path, result.run_id, tmp_path)
    assert rebuilt.identical


def test_inferred_columns_by_key_in_published_rows(tmp_path: Path) -> None:
    expected = {
        "cpi-quarterly": {
            "1.999902.20.50.Q": ("FY 2011-12 = 100.0", "fy_mean_100", "pass"),
            "1.999901.20.50.Q": ("FY 2011-12 = 100.0", "fy_mean_100", "pass"),
        },
        "wpi-quarterly": {
            "1.THRPEB.7.TOT.10.AUS.Q": ("FY 2008-09 = 100.0", "fy_mean_100", "pass"),
            "1.THRPEB.7.TOT.20.AUS.Q": ("", "", ""),
        },
        "ana-agg-quarterly": {
            "M1.GPM.10.AUS.Q": ("FY 2024-25", "cvm_reference_year", "pass"),
            "M1.GPM.20.AUS.Q": ("", "", ""),
            "M3.GPM.10.AUS.Q": ("", "", ""),
        },
        "lf-monthly": {key: ("", "", "") for key in FLOWS["lf-monthly"][1]},
    }
    for name, by_key in expected.items():
        out = tmp_path / name
        config = build_config(_flow_raw(name))
        result = run_live(config, name, out, _transport(name), tmp_path)
        assert result.status == "published"
        with Path(result.manifest["outputs"]["files"]["csv"]["path"]).open() as fh:
            for row in csv.DictReader(fh):
                got = (
                    row["inferred_base_period"],
                    row["inferred_base_method"],
                    row["inferred_base_check"],
                )
                assert got == by_key[row["series_key"]], (name, row["series_key"])


def test_ana_agg_rows_keep_unit_multiplier_and_lf_keeps_decimals(tmp_path: Path) -> None:
    ana = run_live(
        build_config(_flow_raw("ana-agg-quarterly")),
        "ana-agg-quarterly",
        tmp_path / "a",
        _transport("ana-agg-quarterly"),
        tmp_path,
    )
    with Path(ana.manifest["outputs"]["files"]["csv"]["path"]).open() as fh:
        rows = list(csv.DictReader(fh))
    assert {r["unit_mult"] for r in rows} == {"6"}
    assert {r["unit_measure"] for r in rows} == {"AUD"}
    assert "decimals" not in rows[0] and "base_period" not in rows[0]
    lf = run_live(
        build_config(_flow_raw("lf-monthly")),
        "lf-monthly",
        tmp_path / "l",
        _transport("lf-monthly"),
        tmp_path,
    )
    with Path(lf.manifest["outputs"]["files"]["csv"]["path"]).open() as fh:
        rows = list(csv.DictReader(fh))
    assert {r["decimals"] for r in rows} == {"1"}
    emp = [r for r in rows if r["series_key"] == "M3.3.1599.20.AUS.M"]
    assert {r["unit_mult"] for r in emp} == {"3"}
    assert emp[0]["obs_value"] == "14788.35486077"  # as delivered, not rounded


def test_cvm_failure_on_live_shaped_data_prevents_publication(tmp_path: Path) -> None:
    def rolled(key: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
        if key == "M3.GPM.10.AUS.Q":
            rows[0]["OBS_VALUE"] = str(int(rows[0]["OBS_VALUE"]) + 1000)
        return rows

    config = build_config(_flow_raw("ana-agg-quarterly"))
    result = run_live(
        config,
        "ana-agg-quarterly",
        tmp_path,
        _transport("ana-agg-quarterly", data_hook=rolled),
        tmp_path,
    )
    gate = result.manifest["invariants"]["8_reconciliation_gate"]
    assert result.status == "quarantined"
    assert gate["result"] == "fail"
    assert gate["blocking"][0]["check"] == "inferred_base"
    assert not list((tmp_path / "data").glob("*.csv"))


def test_fy_mean_failure_on_live_shaped_data_prevents_publication(tmp_path: Path) -> None:
    def shifted(key: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
        if key == "1.THRPEB.7.TOT.10.AUS.Q":
            rows[0]["OBS_VALUE"] = "98.7"
        return rows

    config = build_config(_flow_raw("wpi-quarterly"))
    result = run_live(
        config, "wpi-quarterly", tmp_path, _transport("wpi-quarterly", data_hook=shifted), tmp_path
    )
    assert result.status == "quarantined"
    assert result.manifest["invariants"]["8_reconciliation_gate"]["blocking"]


def test_cpi_monthly_paths_are_unchanged(tmp_path: Path) -> None:
    config = build_config(fixture_raw_config())
    result = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    assert result.status == "published"
    by_key = {s["series_key"]: s for s in result.manifest["series"]}
    assert by_key["1.10001.10.50.M"]["base_period_status"] == "verified"
    assert by_key["1.999902.20.50.M"]["base_period_status"] == "quarantined"
    assert result.manifest["inferred_base"]["mode"] == "declared_base"
    with Path(result.manifest["outputs"]["files"]["csv"]["path"]).open() as fh:
        rows = list(csv.DictReader(fh))
    assert {
        (r["inferred_base_period"], r["inferred_base_method"], r["inferred_base_check"])
        for r in rows
    } == {("", "", "")}


def test_labels_file_keeps_every_dataflows_codelists(tmp_path: Path) -> None:
    cpi = build_config(fixture_raw_config())
    run_live(cpi, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    ana = build_config(_flow_raw("ana-agg-quarterly"))
    run_live(ana, "ana-agg-quarterly", tmp_path, _transport("ana-agg-quarterly"), tmp_path)
    labels = json.loads((tmp_path / "store" / "labels.json").read_text())
    assert "CL_CPI_INDEX(1.0.0)" in labels
    assert "CL_ANA_AGG_ITEM(1.0.0)" in labels


# --- release cadence ----------------------------------------------------------------------


def test_approx_lag_cadence_for_quarterly_flows() -> None:
    on = dt.date(2026, 12, 4)
    assert expected_latest_period("approx_lag_after_period_end", on, "Q", 35) == "2026-Q3"
    assert expected_latest_period("approx_lag_after_period_end", on, "Q", 63) == "2026-Q3"
    early = dt.date(2026, 11, 3)
    assert expected_latest_period("approx_lag_after_period_end", early, "Q", 35) == "2026-Q2"
    # 2026-10 ends 2026-10-31; plus 35 days is 2026-12-05, after `on`.
    assert expected_latest_period("approx_lag_after_period_end", on, "M", 35) == "2026-09"


def test_not_documented_cadence_skips_the_staleness_check() -> None:
    flow = _flow("lf-monthly")
    assert not staleness_evaluated(flow)
    empty = SeriesResult(series=flow.series[0])
    assert staleness_alert(flow, flow.series[0], empty, dt.date(2026, 12, 4)) is None
    assert staleness_evaluated(_flow("cpi-quarterly"))


def test_fixture_sources_are_recorded() -> None:
    sources = yaml.safe_load((FIXTURES / "sources.yaml").read_text())["fixtures"]
    for name in NEW:
        prefix, data, _ = FLOWS[name]
        for file in (f"{prefix}-structure.json", f"{prefix}-versions.json", *data.values()):
            assert file in sources, file
            assert sources[file]["source_url"].startswith("https://")
            assert sources[file]["fetched_at_utc"]

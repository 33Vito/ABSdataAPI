"""Base-type invariant (continuity §5 item 8, reconciliation §6 B1) and invariant 8 gate."""

from __future__ import annotations

import copy
from pathlib import Path

from absdataapi.config import Config
from absdataapi.invariants import Finding, check_base, publication_gate
from absdataapi.pipeline import run_live
from absdataapi.structure import Dsd, parse_dsd
from conftest import (
    FIXTURES,
    ORIGINAL_KEY,
    SA_KEY,
    FakeTransport,
    build_config,
    fixture_raw_config,
    read_rows,
)


def _dsd() -> Dsd:
    return parse_dsd((FIXTURES / "cpi-structure.json").read_bytes(), "ABS", "CPI", "2.0.0")


def test_original_series_asserts_declared_base(config: Config) -> None:
    flow = config.dataflow("cpi-monthly")
    _, rows = read_rows("cpi-data-original.csv")
    result = check_base(flow, _dsd(), flow.series[0], rows, config.csv)
    assert result.status == "verified"
    assert result.findings == []


def test_sa_series_equal_to_100_elsewhere_is_flagged_and_quarantined(config: Config) -> None:
    raw = fixture_raw_config()
    raw["dataflows"][0]["base_invariant"]["known_mislabelled"] = []
    flow = build_config(raw).dataflow("cpi-monthly")
    _, rows = read_rows("cpi-data-sa.csv")
    result = check_base(flow, _dsd(), flow.series[1], rows, config.csv)
    assert result.status == "quarantined"
    [finding] = result.findings
    assert finding.taxonomy == "B1"
    assert "2024-04" in finding.detail


def test_sa_series_is_not_asserted_at_declared_base(config: Config) -> None:
    flow = config.dataflow("cpi-monthly")
    _, rows = read_rows("cpi-data-sa.csv")
    # Seasonal adjustment moves the declared base month off 100; that alone is not a defect.
    shifted = [dict(r) for r in rows if r["TIME_PERIOD"] != "2024-04"]
    result = check_base(flow, _dsd(), flow.series[1], shifted, config.csv)
    assert all(f.taxonomy == "B1" for f in result.findings)
    assert result.status == "quarantined"  # listed as mislabelled in the notes
    assert result.note == "notes record the base label as wrong"


def test_uncontradicted_sa_series_not_mislabelled_is_declared_only(config: Config) -> None:
    raw = fixture_raw_config()
    raw["dataflows"][0]["base_invariant"]["known_mislabelled"] = []
    flow = build_config(raw).dataflow("cpi-monthly")
    _, rows = read_rows("cpi-data-sa.csv")
    # No period other than the declared base equals 100, so no contradiction check fails.
    shifted = [dict(r) for r in rows if r["TIME_PERIOD"] != "2024-04"]
    result = check_base(flow, _dsd(), flow.series[1], shifted, config.csv)
    assert result.status == "declared_only"
    assert result.findings == []
    assert "declared by the API" in result.note
    assert "not contradicted" in result.note


def test_absent_base_attribute_is_not_stated(config: Config) -> None:
    flow = config.dataflow("cpi-monthly")
    _, rows = read_rows("cpi-data-original.csv")
    for r in rows:
        r["BASE_PERIOD"] = ""
    result = check_base(flow, _dsd(), flow.series[0], rows, config.csv)
    assert result.status == "not_stated"


def test_original_series_off_base_is_an_unclassified_blocking_finding(config: Config) -> None:
    flow = config.dataflow("cpi-monthly")
    _, rows = read_rows("cpi-data-original.csv")
    for r in rows:
        if r["TIME_PERIOD"] == "2025-09":
            r["OBS_VALUE"] = "100.4"
    result = check_base(flow, _dsd(), flow.series[0], rows, config.csv)
    assert result.status == "quarantined"
    assert publication_gate(result.findings, config.taxonomy) == result.findings


def test_unclassified_finding_prevents_publication(config: Config, tmp_path: Path) -> None:
    """Invariant 8 Check: any unclassified comparability problem prevents publication."""

    def rebased(key: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
        if key == ORIGINAL_KEY:
            for r in rows:
                if r["TIME_PERIOD"] == "2025-09":
                    r["OBS_VALUE"] = "100.4"
        return rows

    result = run_live(config, "cpi-monthly", tmp_path, FakeTransport(data_hook=rebased), tmp_path)
    gate = result.manifest["invariants"]["8_reconciliation_gate"]
    assert result.status == "quarantined"
    assert gate["result"] == "fail"
    assert gate["blocking"] and gate["blocking"][0]["taxonomy"] is None
    assert not list((tmp_path / "data").glob("*.csv"))


def test_classified_finding_does_not_block(config: Config) -> None:
    findings = [Finding("base_period", SA_KEY, "known", "B1")]
    assert publication_gate(findings, config.taxonomy) == []
    unknown = [Finding("x", SA_KEY, "made-up class", "Z9")]
    assert publication_gate(unknown, config.taxonomy) == unknown


def test_published_rows_carry_base_status(config: Config, tmp_path: Path) -> None:
    result = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    assert result.status == "published"
    by_key = {s["series_key"]: s for s in result.manifest["series"]}
    assert by_key[ORIGINAL_KEY]["base_period_status"] == "verified"
    assert by_key[SA_KEY]["base_period_status"] == "quarantined"
    raw = copy.deepcopy(result.manifest["invariants"]["8_reconciliation_gate"])
    assert raw["blocking"] == [] and raw["findings"][0]["taxonomy"] == "B1"

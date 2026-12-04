"""Invariant 3: structure check before fetch."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from absdataapi.config import Config
from absdataapi.pipeline import run_live
from absdataapi.structure import check_structure, parse_dsd, parse_versions
from conftest import FIXTURES, FakeTransport


def _versions() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / "cpi-versions.json").read_text())
    return data


def _structure() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / "cpi-structure.json").read_text())
    return data


def _check(config: Config, versions: dict[str, Any], structure: dict[str, Any]) -> Any:
    flow = config.dataflow("cpi-monthly")
    stubs = parse_versions(json.dumps(versions).encode(), flow.agency, flow.id)
    dsd = parse_dsd(json.dumps(structure).encode(), flow.agency, flow.id, flow.version)
    return check_structure(flow.pinned_structure, flow.version, stubs, dsd)


def test_pinned_fixture_passes(config: Config) -> None:
    result = _check(config, _versions(), _structure())
    assert result.ok
    assert result.alerts == []


def _with_new_version(versions: dict[str, Any]) -> dict[str, Any]:
    newer = dict(versions["data"]["dataflows"][-1])
    newer["version"] = "2.1.0"
    versions["data"]["dataflows"].append(newer)
    return versions


def _with_in_place_codelist_change(structure: dict[str, Any]) -> dict[str, Any]:
    dims = structure["data"]["dataStructures"][0]["dataStructureComponents"]["dimensionList"]
    dim = dims["dimensions"][1]
    dim["localRepresentation"]["enumeration"] = dim["localRepresentation"]["enumeration"].replace(
        "(1.0.0)", "(1.1.0)"
    )
    return structure


def test_newer_version_alerts_but_incompatible_in_place_change_quarantines(
    config: Config,
) -> None:
    """Invariant 3 Check: fixtures distinguish a newer available version from an
    incompatible in-place metadata change."""
    newer = _check(config, _with_new_version(_versions()), _structure())
    assert newer.ok
    assert newer.new_versions == ["2.1.0"]
    assert any("request stays on" in a for a in newer.alerts)

    in_place = _check(config, _versions(), _with_in_place_codelist_change(_structure()))
    assert not in_place.ok
    assert any("changed in place" in q for q in in_place.quarantine)
    assert in_place.new_versions == []


def test_new_version_never_switches_the_request(config: Config, tmp_path: Path) -> None:
    versions = json.dumps(_with_new_version(_versions())).encode()
    transport = FakeTransport(versions=versions)
    result = run_live(config, "cpi-monthly", tmp_path, transport, tmp_path)
    data_calls = [c for c in transport.calls if "/data/" in c]
    flow = config.dataflow("cpi-monthly")
    assert data_calls and all(f",{flow.version}/" in c for c in data_calls)
    assert result.status == "published"
    assert result.manifest["structure"]["check"]["new_versions"] == ["2.1.0"]


def test_in_place_change_blocks_data_fetch(config: Config, tmp_path: Path) -> None:
    structure = json.dumps(_with_in_place_codelist_change(_structure())).encode()
    transport = FakeTransport(structure=structure)
    result = run_live(config, "cpi-monthly", tmp_path, transport, tmp_path)
    assert result.status == "quarantined"
    assert not [c for c in transport.calls if "/data/" in c]
    assert not list((tmp_path / "data").glob("*.csv"))


def test_ceased_marker_on_selected_version_quarantines(config: Config) -> None:
    versions = _versions()
    versions["data"]["dataflows"][-1]["description"] = (
        "CEASED - " + versions["data"]["dataflows"][-1]["description"]
    )
    result = _check(config, versions, _structure())
    assert result.ceased
    assert not result.ok


def test_non_production_annotation_is_not_a_status_test(config: Config) -> None:
    versions = _versions()
    for flow in versions["data"]["dataflows"]:
        flow["annotations"] = [{"type": "NonProductionDataflow", "text": "true"}]
    with_flag = _check(config, versions, _structure())
    without_flag = _check(config, _versions(), _structure())
    assert with_flag.as_dict() == without_flag.as_dict()


def test_missing_pinned_version_quarantines(config: Config) -> None:
    versions = _versions()
    versions["data"]["dataflows"] = versions["data"]["dataflows"][:1]
    result = _check(config, versions, _structure())
    assert not result.ok

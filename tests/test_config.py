"""Invariants 1 (source to config) and 2 (config, not code)."""

from __future__ import annotations

import copy
import re
from typing import Any

import pytest

from absdataapi.config import ConfigError, load_config
from conftest import CONFIG_PATH, ROOT, build_config, raw_config

SRC = ROOT / "src"


def test_committed_config_loads() -> None:
    config = load_config(CONFIG_PATH)
    flow = config.dataflow("cpi-monthly")
    assert flow.evidence.locator
    assert all(s.evidence.verified_on for s in flow.series)
    assert len(config.lineage) == 4


@pytest.mark.parametrize("field", ["evidence", "verified_on"])
def test_loader_rejects_dataflow_without_evidence_or_verified_on(field: str) -> None:
    """Invariant 1 Check: the config loader rejects an entry without evidence or verified_on."""
    raw = copy.deepcopy(raw_config())
    del raw["dataflows"][0][field]
    with pytest.raises(ConfigError, match=field.replace("evidence", "evidence locator")):
        build_config(raw)


@pytest.mark.parametrize("field", ["evidence", "verified_on"])
def test_loader_rejects_series_without_evidence_or_verified_on(field: str) -> None:
    raw = copy.deepcopy(raw_config())
    del raw["dataflows"][0]["series"][0][field]
    with pytest.raises(ConfigError):
        build_config(raw)


@pytest.mark.parametrize(
    "path",
    [
        ("api",),
        ("api", "request_limits"),
        ("schedule",),
        ("rights",),
        ("dataflows", 0, "pinned_structure"),
        ("dataflows", 0, "key_validation"),
        ("dataflows", 0, "base_invariant"),
    ],
)
def test_loader_rejects_evidence_blocks_without_verified_on(path: tuple[Any, ...]) -> None:
    raw = copy.deepcopy(raw_config())
    block: Any = raw
    for part in path:
        block = block[part]
    del block["verified_on"]
    with pytest.raises(ConfigError, match="verified_on"):
        build_config(raw)


def test_loader_rejects_key_with_wrong_arity() -> None:
    raw = copy.deepcopy(raw_config())
    raw["dataflows"][0]["series"][0]["key"] = "1.10001.10.M"
    with pytest.raises(ConfigError, match="positions"):
        build_config(raw)


def test_loader_rejects_unquoted_version() -> None:
    raw = copy.deepcopy(raw_config())
    raw["dataflows"][0]["version"] = 2.0
    with pytest.raises(ConfigError, match="quoted string"):
        build_config(raw)


def test_loader_rejects_asserted_series_whose_bounds_miss_the_declared_base() -> None:
    raw = copy.deepcopy(raw_config())
    raw["dataflows"][0]["series"][0]["start_period"] = "2025-10"
    with pytest.raises(ConfigError, match="declared base period"):
        build_config(raw)


@pytest.mark.parametrize("mode", ["evidenced", "", None])
def test_loader_accepts_only_proposed_rebase_detection(mode: str | None) -> None:
    raw = copy.deepcopy(raw_config())
    assert raw["dataflows"][0]["revisions"]["rebase_detection"] == "proposed"
    raw["dataflows"][0]["revisions"]["rebase_detection"] = mode
    with pytest.raises(ConfigError, match="rebase_detection"):
        build_config(raw)


def test_loader_requires_rebase_detection_evidence() -> None:
    raw = copy.deepcopy(raw_config())
    del raw["dataflows"][0]["revisions"]["rebase_detection_evidence"]
    with pytest.raises(ConfigError, match="rebase_detection_evidence"):
        build_config(raw)


@pytest.mark.parametrize("field", ["evidence", "verified_on", "tracked_metadata_attributes"])
def test_loader_requires_revision_store_evidence_and_list(field: str) -> None:
    raw = copy.deepcopy(raw_config())
    del raw["revision_store"][field]
    with pytest.raises(ConfigError, match="revision_store"):
        build_config(raw)


@pytest.mark.parametrize("attribute", ["OBS_STATUS", "OBS_VALUE", "TIME_PERIOD"])
def test_loader_rejects_value_fields_as_tracked_metadata(attribute: str) -> None:
    raw = copy.deepcopy(raw_config())
    raw["revision_store"]["tracked_metadata_attributes"].append(attribute)
    with pytest.raises(ConfigError, match="compared as the value"):
        build_config(raw)


def test_loader_requires_a_hash_for_every_referenced_codelist() -> None:
    raw = copy.deepcopy(raw_config())
    pins = raw["dataflows"][0]["pinned_structure"]["content_hashes"]
    pins["codelists"] = pins["codelists"][1:]
    with pytest.raises(ConfigError, match="referenced codelists"):
        build_config(raw)


@pytest.mark.parametrize("field", ["evidence", "verified_on", "dsd_sha256", "probed_at_utc"])
def test_loader_rejects_content_hashes_without_evidence_or_hash(field: str) -> None:
    raw = copy.deepcopy(raw_config())
    del raw["dataflows"][0]["pinned_structure"]["content_hashes"][field]
    with pytest.raises(ConfigError):
        build_config(raw)


def _config_literals(raw: dict[str, Any]) -> set[str]:
    """Dataflow IDs, versions, keys, bounds, URLs, schedule and limits from config,
    for every configured dataflow."""
    api = raw["api"]
    lits = {
        api["base_url"],
        api["base_url"].split("//", 1)[1].split("/", 1)[0],
        *api["endpoints"].values(),
        str(api["request_limits"]["timeout_seconds"]),
        str(api["request_limits"]["max_response_bytes"]),
        raw["schedule"]["timezone"],
        raw["schedule"]["poll_from_local"],
        raw["rights"]["licence_url"],
    }
    for flow in raw["dataflows"]:
        base = flow["base_invariant"]
        lits |= {flow["id"], flow["version"], base["base_attribute"]}
        for field in (
            "declared_base_period",
            "assert_dimension",
            "reference_start_period",
            "reference_end_period",
            "inferred_base_period",
        ):
            if base.get(field):
                lits.add(base[field])
        for pair in base.get("pairs") or []:
            lits |= {pair["key"], pair["companion_key"]}
        if flow["release_cadence"].get("lag_days") is not None:
            lits.add(str(flow["release_cadence"]["lag_days"]))
        for series in flow["series"]:
            lits |= {series["key"], series["start_period"], series["end_period"]}
            lits |= set(series["key"].split("."))
        pinned = flow["pinned_structure"]
        for comp in (*pinned["dimensions"], *pinned["attributes"]):
            lits |= {comp["id"], comp["codelist"] or "", comp["codelist_version"] or ""}
        for version in pinned["available_versions"]:
            lits.add(version)
    lits.discard("")
    return lits


def test_config_literals_cover_every_dataflow() -> None:
    """The literal scan includes the values of every configured dataflow, not only the first."""
    raw = raw_config()
    literals = _config_literals(raw)
    for flow in raw["dataflows"]:
        assert flow["id"] in literals
        assert all(s["key"] in literals for s in flow["series"])
        base = flow["base_invariant"]
        for field in ("reference_start_period", "inferred_base_period"):
            if base.get(field):
                assert base[field] in literals
    for expected in ("CPI_Q", "LF", "ANA_AGG", "WPI", "M3.GPM.10.AUS.Q", "2011-Q3", "THRPEB"):
        assert expected in literals


def test_src_has_no_config_literals() -> None:
    """Invariant 2 Check: src/ holds none of the config values as literals.

    Whole keys, bounds, URLs, IDs and versions are matched as substrings. Identifier-like
    values are matched as whole words. Single-character key positions are skipped: they
    cannot be told apart from SDMX period syntax and format codes (the whole key is checked).
    """
    literals = _config_literals(raw_config())
    words = {lit for lit in literals if re.fullmatch(r"[A-Za-z_]{2,}", lit)}
    numbers = {lit for lit in literals if re.fullmatch(r"[0-9.]+", lit)}
    other = {lit for lit in literals - words - numbers if len(lit) > 1}
    hits: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for lit in other:
            if lit in text:
                hits.append(f"{path.name}: {lit!r}")
        for word in words:
            if re.search(rf"\b{re.escape(word)}\b", text):
                hits.append(f"{path.name}: {word!r}")
        for num in numbers:
            if len(num) >= 2 and re.search(rf"(?<![\w.]){re.escape(num)}(?![\w.])", text):
                hits.append(f"{path.name}: {num!r}")
    assert hits == []

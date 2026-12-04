"""Invariant 5: codelist resolution keyed by (codelist_id, codelist_version)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from absdataapi.codelist import CodelistRegistry, UnversionedLookupError, label_changes
from absdataapi.config import Config
from absdataapi.pipeline import run_live
from absdataapi.structure import parse_dsd
from conftest import (
    FIXTURES,
    SA_KEY,
    FakeTransport,
    build_config,
    fixture_raw_config,
    pin_fixture_hashes,
)

# Two finalised versions of one codelist give code 25 different meanings
# (docs/research/abs-series-continuity.md F5).
BASE_V100 = {"25": "2024-25 = 100.0"}
BASE_V110 = {"25": "Sep 2025 = 100.0"}


def _structure_with_base_version(version: str, labels: dict[str, str]) -> bytes:
    doc: dict[str, Any] = json.loads((FIXTURES / "cpi-structure.json").read_text())
    attrs = doc["data"]["dataStructures"][0]["dataStructureComponents"]["attributeList"]
    for attr in attrs["attributes"]:
        if attr["id"] == "BASE_PERIOD":
            enum = attr["localRepresentation"]["enumeration"]
            attr["localRepresentation"]["enumeration"] = enum.rsplit("(", 1)[0] + f"({version})"
    for cl in doc["data"]["codelists"]:
        if cl["id"] == "CL_BASE_PERIOD":
            cl["version"] = version
            cl["codes"] = [{"id": k, "name": v} for k, v in labels.items()]
    return json.dumps(doc).encode()


def test_two_versions_resolve_to_dsd_pinned_label_and_unversioned_is_rejected() -> None:
    """Invariant 5 Check: two active versions of one codelist resolve each dataflow to its
    DSD-pinned label, and an unversioned lookup is rejected."""
    dsd_a = parse_dsd(_structure_with_base_version("1.0.0", BASE_V100), "ABS", "CPI", "2.0.0")
    dsd_b = parse_dsd(_structure_with_base_version("1.1.0", BASE_V110), "ABS", "CPI", "2.0.0")
    registry = CodelistRegistry()
    for dsd in (dsd_a, dsd_b):
        for (cl_id, version), codes in dsd.codelists.items():
            registry.add(cl_id, version, codes)
    base_a = next(a for a in dsd_a.attributes if a.id == "BASE_PERIOD")
    base_b = next(a for a in dsd_b.attributes if a.id == "BASE_PERIOD")
    assert registry.resolve(base_a, "25") == "2024-25 = 100.0"
    assert registry.resolve(base_b, "25") == "Sep 2025 = 100.0"
    for bad in (None, "", "latest", "all", "*"):
        with pytest.raises(UnversionedLookupError):
            registry.label("CL_BASE_PERIOD", bad, "25")


def test_label_change_is_logged_and_does_not_change_series_key(
    config: Config, tmp_path: Path
) -> None:
    first = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    doc: dict[str, Any] = json.loads((FIXTURES / "cpi-structure.json").read_text())
    relabelled = copy.deepcopy(doc)
    for cl in relabelled["data"]["codelists"]:
        if cl["id"] == "CL_CPI_INDEX":
            for code in cl["codes"]:
                if code["id"] == "999902":
                    code["name"] = "Trimmed mean (relabelled)"
    body = json.dumps(relabelled).encode()
    # A label change under the same codelist version changes that codelist's body, so the
    # structure check quarantines it (invariant 3) until the pinned hash is reviewed and
    # updated. The second run uses that reviewed config.
    repinned = fixture_raw_config()
    pin_fixture_hashes(repinned, body)
    second = run_live(
        build_config(repinned), "cpi-monthly", tmp_path, FakeTransport(structure=body), tmp_path
    )
    assert first.status == second.status == "published"
    changes = second.manifest["label_changes"]
    assert changes == [
        {
            "codelist": "CL_CPI_INDEX",
            "version": "1.0.0",
            "code": "999902",
            "old_label": "Trimmed Mean",
            "new_label": "Trimmed mean (relabelled)",
        }
    ]
    keys = {s["series_key"] for s in second.manifest["series"]}
    assert SA_KEY in keys
    # Same values, same identity: the label change adds no revision rows.
    sa_reports = [
        r
        for r in second.manifest["invariants"]["7_revisions"]["reports"]
        if r["identity"]["series_key"] == SA_KEY
    ]
    assert sa_reports[0]["new"] == 0 and sa_reports[0]["revised"] == 0


def test_label_changes_helper_ignores_other_versions() -> None:
    prev = {"CL_X(1.0.0)": {"a": "Alpha"}}
    cur = {"CL_X(1.1.0)": {"a": "Alpha renamed"}}
    assert label_changes(prev, cur) == []

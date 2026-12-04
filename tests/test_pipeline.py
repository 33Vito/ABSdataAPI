"""End-to-end fixture run, output contract, and offline regeneration."""

from __future__ import annotations

import csv
import json
import socket
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from absdataapi.config import Config
from absdataapi.fetch import NetworkDisabledError, OfflineTransport
from absdataapi.pipeline import network_disabled, regenerate, run_live
from absdataapi.store import file_sha256
from conftest import FakeTransport

CONTRACT_FIELDS = [
    "agency_id",
    "dataflow_id",
    "dataflow_version",
    "series_key",
    "time_period",
    "obs_value",
    "obs_status",
    "base_period_status",
    "run_id",
]
MANIFEST_FIELDS = [
    "requests",
    "response_formats",
    "raw_snapshot",
    "structure",
    "expected_coverage",
    "series",
    "derived_columns",
    "invariants",
    "lineage_warnings",
    "rights_and_attribution",
    "code_commit",
    "dataset_title",
]


def test_output_rows_and_manifest_follow_the_contract(config: Config, tmp_path: Path) -> None:
    result = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    assert result.status == "published"
    files = result.manifest["outputs"]["files"]
    csv_path, parquet_path = Path(files["csv"]["path"]), Path(files["parquet"]["path"])
    assert files["csv"]["sha256"] == file_sha256(csv_path)
    with csv_path.open() as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 38
    for field in CONTRACT_FIELDS:
        assert field in rows[0], field
    label_cols = {c for c in rows[0] if c.endswith("_label")}
    assert {"index_label", "tsest_label", "region_label", "base_period_label"} <= label_cols
    sample = next(r for r in rows if r["time_period"] == "2025-09" and r["tsest"] == "10")
    assert sample["obs_value"] == "100"  # as delivered, not reformatted
    assert sample["base_period_label"] == "Sep 2025 = 100.0"
    assert sample["vintage"] == "unknown"
    assert all(r["run_id"] == result.run_id for r in rows)
    table = pq.read_table(parquet_path)
    assert table.num_rows == 38 and set(CONTRACT_FIELDS) <= set(table.column_names)
    for field in MANIFEST_FIELDS:
        assert field in result.manifest, field
    manifest_on_disk = json.loads(result.manifest_path.read_text())
    assert manifest_on_disk["run_id"] == result.run_id
    assert "[ABS:CPI(2.0.0)]" in manifest_on_disk["dataset_title"]
    rights = manifest_on_disk["rights_and_attribution"]
    assert rights["licence"] == "CC BY 4.0"
    assert rights["evidence"].startswith("docs/research/abs-data-licence.md")


def test_regeneration_without_network_matches_content_hash(config: Config, tmp_path: Path) -> None:
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    regen, original = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert regen.status == "published"
    assert original == live.content_hash
    assert regen.content_hash == live.content_hash
    assert regen.run_id != live.run_id


def test_network_is_refused_during_regeneration() -> None:
    with network_disabled(), pytest.raises(NetworkDisabledError):
        socket.create_connection(("192.0.2.1", 80), timeout=1)
    with pytest.raises(NetworkDisabledError):
        OfflineTransport().get("http://192.0.2.1/", timeout=1, max_bytes=1)

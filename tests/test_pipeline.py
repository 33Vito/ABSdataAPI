"""End-to-end fixture run, output contract, and offline regeneration."""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import json
import socket
from pathlib import Path

import pyarrow.parquet as pq
import pytest
import yaml

from absdataapi.__main__ import main
from absdataapi.config import Config, load_config
from absdataapi.fetch import NetworkDisabledError, OfflineTransport
from absdataapi.pipeline import REGEN_REVISIONS, network_disabled, regenerate, run_live
from absdataapi.store import file_sha256
from conftest import LINEAGE_PATH, FakeTransport, fixture_raw_config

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
    regeneration = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    regen, original = regeneration.result, regeneration.live_content_hash
    assert regen.status == "published"
    assert original == live.content_hash
    assert regen.content_hash == live.content_hash
    assert regen.run_id != live.run_id
    assert regeneration.index_sha256_equal and regeneration.config_sha256_equal
    assert regeneration.identical


def _tree_digest(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_regeneration_leaves_the_store_unchanged_and_does_not_claim_new_rows(
    config: Config, tmp_path: Path
) -> None:
    """Regeneration never writes outputs/store/, and its manifest does not report every row
    as new: invariant 7 is not evaluated, because the live store is the record."""
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    before = _tree_digest(tmp_path / "store")
    assert before
    regeneration = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert _tree_digest(tmp_path / "store") == before
    regen_root = regeneration.result.manifest_path.parent
    assert not (regen_root / "store").exists()
    inv7 = regeneration.result.manifest["invariants"]["7_revisions"]
    assert inv7["result"] == REGEN_REVISIONS
    assert inv7["reports"] == []
    assert not any(r.get("new") for r in inv7["reports"])
    assert regeneration.result.manifest["label_changes"] == REGEN_REVISIONS


def test_regeneration_with_changed_config_hash_is_reported(config: Config, tmp_path: Path) -> None:
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    changed = dataclasses.replace(config, sha256="other-config")
    regeneration = regenerate(changed, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert regeneration.content_hash_equal and regeneration.index_sha256_equal
    assert not regeneration.config_sha256_equal
    assert not regeneration.identical


def test_regeneration_with_changed_index_hash_is_reported(config: Config, tmp_path: Path) -> None:
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    manifest = json.loads(live.manifest_path.read_text())
    manifest["raw_snapshot"]["index_sha256"] = "0" * 64
    live.manifest_path.write_text(json.dumps(manifest))
    regeneration = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert regeneration.config_sha256_equal and regeneration.content_hash_equal
    assert not regeneration.index_sha256_equal
    assert not regeneration.identical


def _cli_config(tmp_path: Path, config_text: str) -> Path:
    path = tmp_path / "dataflows.yaml"
    path.write_text(config_text, encoding="utf-8")
    (tmp_path / "lineage.yaml").write_bytes(LINEAGE_PATH.read_bytes())
    return path


@pytest.mark.parametrize("mismatch", ["config_sha256", "index_sha256"])
def test_regenerate_cli_exits_non_zero_on_hash_mismatch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mismatch: str
) -> None:
    """The CLI prints both comparisons, names the one that differs and exits non-zero."""
    text = yaml.safe_dump(fixture_raw_config(), sort_keys=False, allow_unicode=True)
    cfg_path = _cli_config(tmp_path, text)
    outputs = tmp_path / "outputs"
    live = run_live(load_config(cfg_path), "cpi-monthly", outputs, FakeTransport(), tmp_path)
    args = ["--config", str(cfg_path), "--outputs", str(outputs), "--repo", str(tmp_path)]
    regen_args = [*args, "regenerate", "--dataflow", "cpi-monthly", "--run-id", live.run_id]

    assert main(regen_args) == 0
    out = capsys.readouterr().out
    assert "index_sha256_equal=True config_sha256_equal=True" in out
    assert "hashes_equal=True" in out
    typed_sha = live.manifest["outputs"]["files"]["typed_parquet"]["sha256"]
    assert f"live_typed_sha256={typed_sha}" in out and "typed_view_equal=True" in out

    if mismatch == "config_sha256":
        cfg_path.write_text(text + "# reviewed change\n", encoding="utf-8")
    else:
        manifest = json.loads(live.manifest_path.read_text())
        manifest["raw_snapshot"]["index_sha256"] = "0" * 64
        live.manifest_path.write_text(json.dumps(manifest))
    assert main(regen_args) != 0
    captured = capsys.readouterr()
    expected = {
        "config_sha256": "index_sha256_equal=True config_sha256_equal=False",
        "index_sha256": "index_sha256_equal=False config_sha256_equal=True",
    }[mismatch]
    assert expected in captured.out
    assert f"regeneration mismatch: {mismatch}" in captured.err


def test_network_is_refused_during_regeneration() -> None:
    with network_disabled(), pytest.raises(NetworkDisabledError):
        socket.create_connection(("192.0.2.1", 80), timeout=1)
    with pytest.raises(NetworkDisabledError):
        OfflineTransport().get("http://192.0.2.1/", timeout=1, max_bytes=1)

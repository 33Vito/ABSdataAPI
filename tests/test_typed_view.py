"""The typed Parquet view as a published output (decision of 2026-12-09). Offline.

"Add it to published outputs": the pipeline publishes `{stem}.typed.parquet` next to the
unchanged string Parquet. The string CSV/Parquet bytes and content_hash do not depend on
it; a typed-view failure never blocks or changes publication, leaves no file, and is not
an alert; regeneration rebuilds the same typed view; a snapshot copies the published file.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from absdataapi import pipeline, typedview
from absdataapi.config import Config
from absdataapi.fetch import RawSnapshot
from absdataapi.pipeline import RunResult, fetch_live, process_snapshot, regenerate, run_live
from absdataapi.snapshots import DATA_FILE, TYPED_FILE, snapshot_run
from absdataapi.store import file_sha256
from absdataapi.typedview import OBS_VALUE_TYPE, typed_table
from conftest import FakeTransport

CLOCK = "2026-12-09T00:00:00.000000Z"


def _fixed_run(config: Config, root: Path, run_id: str = "r1") -> RunResult:
    """A live-mode run with a fixed clock and run id, so its outputs are reproducible."""
    flow = config.dataflow("cpi-monthly")
    snapshot = RawSnapshot.create(root / "raw" / run_id)
    fetch_live(config, flow, snapshot, FakeTransport(), clock=lambda: CLOCK)
    return process_snapshot(
        config,
        flow,
        snapshot,
        run_id=run_id,
        out_dir=root / "data",
        store_dir=root / "store",
        repo=root,
        mode="live",
    )


def _fail_with_partial_file(source: Path, dest: Path) -> dict[str, str]:
    """Write part of a typed file, then hit a real TypedViewError (scale 13 > 12)."""
    dest.write_bytes(b"PAR1 partial")
    typed_table(pa.table({"obs_value": pa.array(["1.1234567890123"], pa.string())}))
    raise AssertionError("unreachable: the cast above raises TypedViewError")


def test_typed_view_is_published_next_to_the_string_parquet(config: Config, tmp_path: Path) -> None:
    result = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    assert result.status == "published"
    outputs = result.manifest["outputs"]
    files = outputs["files"]
    assert set(files) == {"csv", "parquet", "typed_parquet"}
    typed_path, string_path = Path(files["typed_parquet"]["path"]), Path(files["parquet"]["path"])
    assert typed_path.parent == string_path.parent
    assert typed_path.name == string_path.name.replace(".parquet", ".typed.parquet")
    assert files["typed_parquet"]["sha256"] == file_sha256(typed_path)
    assert outputs["typed_view"]["status"] == "written"
    assert outputs["typed_view"]["file"] == "typed_parquet"
    assert outputs["typed_view"]["typed_columns"] == {"obs_value": str(OBS_VALUE_TYPE)}
    typed, strings = pq.read_table(typed_path), pq.read_table(string_path)
    assert typed.column_names == strings.column_names
    assert typed.schema.field("obs_value").type == OBS_VALUE_TYPE
    assert set(strings.schema.types) == {pa.string()}
    assert typed.equals(typed_table(strings))
    on_disk = json.loads(result.manifest_path.read_text())
    assert on_disk["outputs"]["files"]["typed_parquet"] == files["typed_parquet"]


def test_string_outputs_and_content_hash_do_not_depend_on_the_typed_view(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_typed = _fixed_run(config, tmp_path / "with")
    monkeypatch.setattr(
        pipeline, "publish_typed_view", lambda *_: {"status": "not_written", "error": "off"}
    )
    without = _fixed_run(config, tmp_path / "without")
    a, b = with_typed.manifest["outputs"], without.manifest["outputs"]
    assert "typed_parquet" in a["files"] and "typed_parquet" not in b["files"]
    for kind in ("csv", "parquet"):
        assert a["files"][kind]["sha256"] == b["files"][kind]["sha256"], kind
    assert with_typed.content_hash == without.content_hash
    assert a["content_hash_definition"] == b["content_hash_definition"]
    assert a["content_hash_excludes"] == b["content_hash_excludes"]


def test_a_typed_view_failure_still_publishes_leaves_no_file_and_raises_no_alert(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ok = _fixed_run(config, tmp_path / "ok")
    monkeypatch.setattr(typedview, "write_typed_parquet", _fail_with_partial_file)
    failed = _fixed_run(config, tmp_path / "failed")
    assert failed.status == "published"
    outputs = failed.manifest["outputs"]
    assert outputs["typed_view"]["status"] == "not_written"
    assert outputs["typed_view"]["error"].startswith("TypedViewError: obs_value")
    assert set(outputs["files"]) == {"csv", "parquet"}
    # Nothing typed on disk, not even the partial temp file.
    data_dir = tmp_path / "failed" / "data"
    assert not [p for p in data_dir.iterdir() if "typed" in p.name]
    assert failed.manifest["alerts"] == ok.manifest["alerts"]
    assert not any("typed" in a for a in failed.manifest["alerts"])
    # Publication is unchanged: same string files and content_hash as a written run.
    for kind in ("csv", "parquet"):
        assert outputs["files"][kind]["sha256"] == ok.manifest["outputs"]["files"][kind]["sha256"]
    assert failed.content_hash == ok.content_hash


def test_regeneration_rebuilds_the_same_typed_view(config: Config, tmp_path: Path) -> None:
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    rebuilt = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert rebuilt.typed_view_equal is True and rebuilt.identical
    live_typed = pq.read_table(live.manifest["outputs"]["files"]["typed_parquet"]["path"])
    regen_typed = pq.read_table(
        rebuilt.result.manifest["outputs"]["files"]["typed_parquet"]["path"]
    )
    # Only run_id (a non-deterministic field) differs; everything else is equal.
    assert live_typed.drop_columns(["run_id"]).equals(regen_typed.drop_columns(["run_id"]))
    assert rebuilt.live_typed_sha256 == live.manifest["outputs"]["files"]["typed_parquet"]["sha256"]


def test_regeneration_with_the_same_run_id_reproduces_the_typed_file_bytes(
    config: Config, tmp_path: Path
) -> None:
    live = _fixed_run(config, tmp_path)
    flow = config.dataflow("cpi-monthly")
    with pipeline.network_disabled():
        regen = process_snapshot(
            config,
            flow,
            RawSnapshot.open(tmp_path / "raw" / "r1"),
            run_id="r1",
            out_dir=tmp_path / "regen",
            store_dir=None,
            repo=tmp_path,
            mode="regenerate",
        )
    for kind in ("csv", "parquet", "typed_parquet"):
        live_sha = live.manifest["outputs"]["files"][kind]["sha256"]
        assert regen.manifest["outputs"]["files"][kind]["sha256"] == live_sha, kind


def test_regeneration_of_a_run_without_a_typed_view_still_compares(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = _older_run(config, tmp_path, monkeypatch)
    monkeypatch.undo()
    rebuilt = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert rebuilt.live_typed_sha256 is None and rebuilt.typed_view_equal is None
    assert rebuilt.identical


def test_regeneration_fails_when_the_live_typed_file_is_not_rebuilt(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    assert "typed_parquet" in live.manifest["outputs"]["files"]
    monkeypatch.setattr(
        pipeline, "publish_typed_view", lambda *_: {"status": "not_written", "error": "off"}
    )
    rebuilt = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert rebuilt.result.status == pipeline.PUBLISHED
    assert rebuilt.content_hash_equal
    assert rebuilt.typed_view_equal is False and not rebuilt.identical


def test_regeneration_fails_when_the_live_typed_file_is_missing(
    config: Config, tmp_path: Path
) -> None:
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    Path(live.manifest["outputs"]["files"]["typed_parquet"]["path"]).unlink()
    rebuilt = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert rebuilt.typed_view_equal is False and not rebuilt.identical


def test_regeneration_fails_when_only_the_rebuild_writes_a_typed_file(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        pipeline, "publish_typed_view", lambda *_: {"status": "not_written", "error": "off"}
    )
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    assert live.manifest["outputs"]["typed_view"]["status"] == "not_written"
    assert "typed_parquet" not in live.manifest["outputs"]["files"]
    monkeypatch.undo()
    rebuilt = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert "typed_parquet" in rebuilt.result.manifest["outputs"]["files"]
    assert rebuilt.content_hash_equal
    assert rebuilt.typed_view_equal is False and not rebuilt.identical


def test_regeneration_where_neither_run_writes_a_typed_file_is_identical(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        pipeline, "publish_typed_view", lambda *_: {"status": "not_written", "error": "off"}
    )
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    rebuilt = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert rebuilt.typed_view_equal is True and rebuilt.identical


def test_regeneration_with_an_unreadable_live_typed_file_is_a_mismatch(
    config: Config, tmp_path: Path
) -> None:
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    Path(live.manifest["outputs"]["files"]["typed_parquet"]["path"]).write_bytes(b"not parquet")
    rebuilt = regenerate(config, "cpi-monthly", tmp_path, live.run_id, tmp_path)
    assert rebuilt.typed_view_equal is False and not rebuilt.identical


@pytest.mark.parametrize(
    "value",
    [
        "1e-1000000000",
        "1e+1000000000",
        "1e-13",
        "1e-1000",
        "1e26",
        "1e1000",
        "123456789012345678901234567",
    ],
)
def test_typed_view_refuses_out_of_range_values_before_arrow(value: str) -> None:
    """Values Arrow could crash on are refused by integer checks first (TypedViewError)."""
    code = (
        "import pyarrow as pa\n"
        "from absdataapi.typedview import TypedViewError, typed_table\n"
        "try:\n"
        f"    typed_table(pa.table({{'obs_value': [{value!r}]}}))\n"
        "except TypedViewError:\n"
        "    print('refused')\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.strip() == "refused", (done.returncode, done.stderr)


@pytest.mark.parametrize(
    "value",
    [
        "0",
        "0e-1000000000",
        "1.000000000000000",
        "12345678901234567890123456",
        "1e-12",
        "-4.86483265",
    ],
)
def test_typed_view_keeps_values_that_fit_exactly(value: str) -> None:
    table = typed_table(pa.table({"obs_value": [value]}))
    assert table.column("obs_value").to_pylist() == [Decimal(value)]


def test_regeneration_from_another_cwd_of_a_run_published_with_relative_outputs(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recorded typed path is relative to the publishing cwd; regenerate uses outputs."""
    monkeypatch.chdir(tmp_path)
    live = run_live(config, "cpi-monthly", Path("out"), FakeTransport(), tmp_path)
    assert not Path(live.manifest["outputs"]["files"]["typed_parquet"]["path"]).is_absolute()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    rebuilt = regenerate(config, "cpi-monthly", tmp_path / "out", live.run_id, tmp_path)
    assert rebuilt.typed_view_equal is True and rebuilt.identical


def test_regeneration_of_a_copied_tree_reads_the_copy_not_the_recorded_path(
    config: Config, tmp_path: Path
) -> None:
    """A corrupted typed file in the copy is a mismatch although the original still exists."""
    original = tmp_path / "a" / "out"
    live = run_live(config, "cpi-monthly", original, FakeTransport(), tmp_path)
    recorded = Path(live.manifest["outputs"]["files"]["typed_parquet"]["path"])
    copy = tmp_path / "b" / "out"
    shutil.copytree(original, copy)
    (copy / "data" / recorded.name).write_bytes(b"not parquet")
    assert recorded.exists()
    rebuilt = regenerate(config, "cpi-monthly", copy, live.run_id, tmp_path)
    assert rebuilt.content_hash_equal
    assert rebuilt.typed_view_equal is False and not rebuilt.identical


def _older_run(config: Config, root: Path, monkeypatch: pytest.MonkeyPatch) -> RunResult:
    """A run as published before the typed view was an output: no typed file, no record."""
    result = run_live(config, "cpi-monthly", root, FakeTransport(), root)
    typed = Path(result.manifest["outputs"]["files"].pop("typed_parquet")["path"])
    typed.unlink()
    result.manifest["outputs"].pop("typed_view")
    result.manifest_path.write_text(json.dumps(result.manifest, indent=2) + "\n")
    return result


def test_a_snapshot_copies_the_published_typed_file(config: Config, tmp_path: Path) -> None:
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    snap = snapshot_run(config, "cpi-monthly", tmp_path, live.run_id, tmp_path / "s", None)
    published = live.manifest["outputs"]["files"]["typed_parquet"]
    assert (snap.path / TYPED_FILE).read_bytes() == Path(published["path"]).read_bytes()
    assert snap.meta["typed_view"]["source"] == "published"
    assert snap.meta["typed_view"]["sha256"] == published["sha256"]
    assert snap.meta["typed_view"]["typed_columns"] == {"obs_value": str(OBS_VALUE_TYPE)}


def test_a_snapshot_of_a_run_without_a_typed_view_says_so(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(typedview, "write_typed_parquet", _fail_with_partial_file)
    live = run_live(config, "cpi-monthly", tmp_path, FakeTransport(), tmp_path)
    monkeypatch.undo()
    snap = snapshot_run(config, "cpi-monthly", tmp_path, live.run_id, tmp_path / "s", None)
    assert not (snap.path / TYPED_FILE).exists()
    assert snap.meta["typed_view"]["file"] is None
    assert snap.meta["typed_view"]["error"].startswith("not_written: TypedViewError")


def test_a_snapshot_of_an_older_run_derives_the_typed_view(
    config: Config, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = _older_run(config, tmp_path, monkeypatch)
    snap = snapshot_run(config, "cpi-monthly", tmp_path, live.run_id, tmp_path / "s", None)
    assert snap.meta["typed_view"]["source"].startswith("derived in snapshot")
    derived = pq.read_table(snap.path / TYPED_FILE)
    assert derived.equals(typed_table(pq.read_table(snap.path / DATA_FILE)))

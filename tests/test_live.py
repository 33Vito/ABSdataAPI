"""Live check against the ABS Data API. Deselected by default; run with `pytest -m live`."""

from __future__ import annotations

from pathlib import Path

import pytest

from absdataapi.config import load_config
from absdataapi.fetch import HttpxTransport
from absdataapi.pipeline import regenerate, run_live
from conftest import CONFIG_PATH, ROOT


@pytest.mark.live
def test_live_bounded_run_and_offline_regeneration(tmp_path: Path) -> None:
    config = load_config(CONFIG_PATH)
    flow = config.dataflows[0]
    live = run_live(config, flow.name, tmp_path, HttpxTransport(config.api.user_agent), ROOT)
    assert live.status == "published", live.manifest["series"]
    regeneration = regenerate(config, flow.name, tmp_path, live.run_id, ROOT)
    regen, original = regeneration.result, regeneration.live_content_hash
    assert original == live.content_hash == regen.content_hash
    assert regeneration.index_sha256_equal and regeneration.config_sha256_equal

"""Invariant 6: completeness."""

from __future__ import annotations

from pathlib import Path

import pytest

from absdataapi.config import Config
from absdataapi.fetch import HttpResponse
from absdataapi.pipeline import run_live
from conftest import ORIGINAL_KEY, SA_KEY, DataHook, FakeTransport


def _run(config: Config, tmp_path: Path, transport: FakeTransport) -> tuple[str, dict[str, dict]]:  # type: ignore[type-arg]
    result = run_live(config, "cpi-monthly", tmp_path, transport, tmp_path)
    series = {s["series_key"]: s for s in result.manifest["series"]}
    return result.status, series


def test_complete_fixture_counts_expected_and_actual(config: Config, tmp_path: Path) -> None:
    status, series = _run(config, tmp_path, FakeTransport())
    assert status == "published"
    for key in (ORIGINAL_KEY, SA_KEY):
        assert series[key]["expected_rows"] == 19
        assert series[key]["actual_rows"] == 19
        assert series[key]["populated_rows"] == 19
        assert series[key]["missing_explicit_rows"] == 0


def _hook_for(key: str, fn: DataHook) -> DataHook:
    def hook(k: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
        return fn(k, rows) if k == key else rows

    return hook


def _drop_one(_k: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [r for r in rows if r["TIME_PERIOD"] != "2025-01"]


def _wrong_period(_k: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    extra = dict(rows[0])
    extra["TIME_PERIOD"] = "2023-12"
    return [*rows, extra]


def _duplicate(_k: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    return [*rows, dict(rows[0])]


def _blank_value(_k: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows[0]["OBS_VALUE"] = ""
    return rows


def _wrong_key(_k: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    rows[0]["REGION"] = "1"
    return rows


@pytest.mark.parametrize(
    ("name", "hook"),
    [
        ("unexplained gap", _drop_one),
        ("wrong-period row", _wrong_period),
        ("duplicate row", _duplicate),
        ("unexplained missing value", _blank_value),
        ("wrong key", _wrong_key),
    ],
)
def test_defects_prevent_publication(
    config: Config, tmp_path: Path, name: str, hook: DataHook
) -> None:
    """Invariant 6 Check: wrong-period rows, duplicates and unexplained missing observations
    prevent publication."""
    status, series = _run(config, tmp_path, FakeTransport(data_hook=_hook_for(SA_KEY, hook)))
    assert status == "quarantined", name
    assert series[SA_KEY]["status"] == "quarantined"
    assert series[SA_KEY]["issues"]
    assert not list((tmp_path / "data").glob("*.csv"))
    assert not (tmp_path / "store" / "observations.csv").exists()


def test_truncated_transport_prevents_publication(config: Config, tmp_path: Path) -> None:
    """Invariant 6 Check: truncated transport prevents publication."""
    base = FakeTransport()

    def respond(url: str) -> HttpResponse | None:
        if f"/{ORIGINAL_KEY}?" in url:
            full = base.get(url, timeout=1, max_bytes=10**6)
            cut = full.body[: len(full.body) // 2]
            # Transport reports a complete transfer but the body stops mid-row.
            return HttpResponse(200, cut, True, len(cut), "text/csv")
        return None

    status, series = _run(config, tmp_path, FakeTransport(respond=respond))
    assert status == "quarantined"
    assert any("parse" in i or "gaps" in i for i in series[ORIGINAL_KEY]["issues"])


def test_missing_status_rows_are_counted_separately_not_zero(
    config: Config, tmp_path: Path
) -> None:
    def mark_missing(_k: str, rows: list[dict[str, str]]) -> list[dict[str, str]]:
        for r in rows:
            if r["TIME_PERIOD"] == "2025-01":
                r["OBS_VALUE"] = ""
                r["OBS_STATUS"] = "m"
        return rows

    result = run_live(
        config,
        "cpi-monthly",
        tmp_path,
        FakeTransport(data_hook=_hook_for(SA_KEY, mark_missing)),
        tmp_path,
    )
    assert result.status == "published"
    sa = next(s for s in result.manifest["series"] if s["series_key"] == SA_KEY)
    assert sa["populated_rows"] == 18
    assert sa["missing_explicit_rows"] == 1
    csv_path = Path(result.manifest["outputs"]["files"]["csv"]["path"])
    lines = [ln for ln in csv_path.read_text().splitlines() if SA_KEY in ln and "2025-01" in ln]
    assert len(lines) == 1
    assert ",2025-01,," in lines[0], "missing value must stay empty, never zero"


def test_release_day_no_records_found_is_unresolved(config: Config, tmp_path: Path) -> None:
    def respond(url: str) -> HttpResponse | None:
        if f"/{SA_KEY}?" in url:
            body = b"NoRecordsFound"
            return HttpResponse(404, body, True, len(body), "text/plain")
        return None

    status, series = _run(config, tmp_path, FakeTransport(respond=respond))
    assert status == "unresolved"
    assert series[SA_KEY]["status"] == "unresolved"
    assert not list((tmp_path / "data").glob("*.csv"))

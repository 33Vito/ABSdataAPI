"""Invariant 4: bounded, versioned fetch; raw capture; split on gateway limit."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path

import pytest

from absdataapi.config import Config
from absdataapi.fetch import (
    DataRequest,
    Fetcher,
    GatewayLimitError,
    HttpResponse,
    RawSnapshot,
    RequestError,
    build_data_url,
)
from absdataapi.invariants import check_completeness
from absdataapi.pipeline import run_live
from absdataapi.structure import parse_dsd
from conftest import FIXTURE_END, FIXTURE_START, FIXTURES, ORIGINAL_KEY, FakeTransport


def _req(**overrides: str) -> DataRequest:
    base = {
        "agency": "ABS",
        "dataflow": "CPI",
        "version": "2.0.0",
        "key": ORIGINAL_KEY,
        "start_period": FIXTURE_START,
        "end_period": FIXTURE_END,
        "frequency": "M",
    }
    base.update(overrides)
    return DataRequest(**base)


@pytest.mark.parametrize("missing", ["version", "start_period", "end_period"])
def test_request_builder_rejects_missing_version_or_bound(config: Config, missing: str) -> None:
    """Invariant 4 Check: the request builder rejects a request that lacks a version or bound."""
    with pytest.raises(RequestError):
        build_data_url(config.api, _req(**{missing: ""}))


def test_request_builder_rejects_updated_after(config: Config) -> None:
    with pytest.raises(RequestError, match="updatedAfter"):
        build_data_url(config.api, _req(), extra={"updatedAfter": "2026-01-01T00:00:00Z"})


def test_request_url_names_version_and_bounds(config: Config) -> None:
    url = build_data_url(config.api, _req())
    assert "ABS,CPI,2.0.0/" in url
    assert f"startPeriod={FIXTURE_START}" in url and f"endPeriod={FIXTURE_END}" in url


def test_raw_response_kept_with_url_time_and_sha256(config: Config, tmp_path: Path) -> None:
    snap = RawSnapshot.create(tmp_path / "raw")
    fetcher = Fetcher(
        config.api, FakeTransport(), snap, clock=lambda: "2026-12-04T00:00:00.000000Z"
    )
    [rec] = fetcher.fetch_series(_req())
    body = (snap.root / str(rec.file)).read_bytes()
    assert rec.url == build_data_url(config.api, _req())
    assert rec.fetched_at_utc == "2026-12-04T00:00:00.000000Z"
    assert rec.sha256 == hashlib.sha256(body).hexdigest()
    reopened = RawSnapshot.open(snap.root)
    assert reopened.records[0].sha256 == rec.sha256


def test_gateway_limit_splits_instead_of_repeating(config: Config, tmp_path: Path) -> None:
    full = build_data_url(config.api, _req())

    def respond(url: str) -> HttpResponse | None:
        if url == full:
            raise GatewayLimitError("size", "simulated")
        return None

    transport = FakeTransport(respond=respond)
    snap = RawSnapshot.create(tmp_path / "raw")
    records = Fetcher(config.api, transport, snap).fetch_series(_req())
    counts = Counter(transport.calls)
    assert counts[full] == 1, "the failing request must not be repeated"
    assert len(records) == 3
    assert records[0].outcome == "gateway_limit:size"
    assert records[1].start_period == FIXTURE_START and records[2].end_period == FIXTURE_END
    assert records[1].end_period is not None and records[2].start_period is not None
    assert records[1].end_period < records[2].start_period

    flow = config.dataflow("cpi-monthly")
    dsd = parse_dsd((FIXTURES / "cpi-structure.json").read_bytes(), "ABS", "CPI", "2.0.0")
    result = check_completeness(
        flow, config.csv, dsd, flow.series[0], snap, config.api.no_records_marker
    )
    assert result.status == "complete"
    assert result.populated == 19


def test_gateway_status_code_also_splits(config: Config, tmp_path: Path) -> None:
    full = build_data_url(config.api, _req())

    def respond(url: str) -> HttpResponse | None:
        if url == full:
            return HttpResponse(504, b"Gateway Timeout", True, 15, "text/plain")
        return None

    snap = RawSnapshot.create(tmp_path / "raw")
    records = Fetcher(config.api, FakeTransport(respond=respond), snap).fetch_series(_req())
    assert records[0].outcome == "gateway_limit:http_504"
    assert len(records) == 3


def test_unsplittable_limit_quarantines_the_run(config: Config, tmp_path: Path) -> None:
    def respond(url: str) -> HttpResponse | None:
        if "/data/" in url:
            raise GatewayLimitError("timeout", "simulated")
        return None

    result = run_live(config, "cpi-monthly", tmp_path, FakeTransport(respond=respond), tmp_path)
    assert result.status == "quarantined"

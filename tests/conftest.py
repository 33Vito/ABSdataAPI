"""Shared fixtures. Unit tests never call the live API: they use FakeTransport."""

from __future__ import annotations

import copy
import csv
import io
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

from absdataapi.config import Config, load_lineage, parse_config
from absdataapi.fetch import HttpResponse
from absdataapi.structure import object_hashes

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
CONFIG_PATH = ROOT / "config" / "dataflows.yaml"
LINEAGE_PATH = ROOT / "config" / "lineage.yaml"

# Fixture bounds: the committed data fixtures cover 2024-04..2025-10.
FIXTURE_START = "2024-04"
FIXTURE_END = "2025-10"
ORIGINAL_KEY = "1.10001.10.50.M"
SA_KEY = "1.999902.20.50.M"


def raw_config() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    return data


def pin_fixture_hashes(raw: dict[str, Any], structure: bytes) -> None:
    """Point the pinned content hashes at a structure body (the fixture is a trimmed copy
    of the live response, so its objects hash differently from the live pin)."""
    pins = raw["dataflows"][0]["pinned_structure"]["content_hashes"]
    served = object_hashes(structure, tuple(pins["volatile_fields"]))
    dsd = raw["dataflows"][0]["pinned_structure"]["dsd"]
    pins["dsd_sha256"] = served.dsds[(dsd["agency"], dsd["id"], dsd["version"])]
    for entry in pins["codelists"]:
        entry["sha256"] = served.codelists[(entry["id"], entry["version"])]


def fixture_raw_config() -> dict[str, Any]:
    """The committed config with series bounds narrowed to the fixture window, and the
    pinned structure hashes taken from the committed structure fixture."""
    raw = copy.deepcopy(raw_config())
    for series in raw["dataflows"][0]["series"]:
        series["start_period"] = FIXTURE_START
        series["end_period"] = FIXTURE_END
    pin_fixture_hashes(raw, (FIXTURES / "cpi-structure.json").read_bytes())
    return raw


def build_config(raw: dict[str, Any]) -> Config:
    return parse_config(raw, load_lineage(LINEAGE_PATH), "test")


@pytest.fixture
def config() -> Config:
    return build_config(fixture_raw_config())


def read_rows(name: str) -> tuple[list[str], list[dict[str, str]]]:
    text = (FIXTURES / name).read_text(encoding="utf-8")
    reader = csv.DictReader(io.StringIO(text))
    return list(reader.fieldnames or []), list(reader)


def to_csv(header: list[str], rows: list[dict[str, str]]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=header, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


DataHook = Callable[[str, list[dict[str, str]]], list[dict[str, str]]]


class FakeTransport:
    """Serves the committed fixtures by URL; filters data rows to the requested bounds."""

    def __init__(
        self,
        *,
        versions: bytes | None = None,
        structure: bytes | None = None,
        data_hook: DataHook | None = None,
        respond: Callable[[str], HttpResponse | None] | None = None,
    ) -> None:
        self.calls: list[str] = []
        self.versions = versions or (FIXTURES / "cpi-versions.json").read_bytes()
        self.structure = structure or (FIXTURES / "cpi-structure.json").read_bytes()
        self.data_hook = data_hook
        self.respond = respond
        self.data: dict[str, tuple[list[str], list[dict[str, str]]]] = {
            ORIGINAL_KEY: read_rows("cpi-data-original.csv"),
            SA_KEY: read_rows("cpi-data-sa.csv"),
        }

    def get(self, url: str, *, timeout: float, max_bytes: int) -> HttpResponse:
        self.calls.append(url)
        if self.respond is not None:
            custom = self.respond(url)
            if custom is not None:
                return custom
        parts = urlsplit(url)
        path = parts.path
        if path.endswith("/all") and "/dataflow/" in path:
            return HttpResponse(200, self.versions, True, len(self.versions), "application/json")
        if "/dataflow/" in path:
            return HttpResponse(200, self.structure, True, len(self.structure), "application/json")
        key = path.rsplit("/", 1)[-1]
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        header, rows = self.data[key]
        start, end = query["startPeriod"], query["endPeriod"]
        picked = [r for r in rows if start <= r["TIME_PERIOD"] <= end]
        if self.data_hook is not None:
            picked = self.data_hook(key, [dict(r) for r in picked])
        body = to_csv(header, picked)
        return HttpResponse(200, body, True, len(body), "application/vnd.sdmx.data+csv")

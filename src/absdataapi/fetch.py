"""Bounded, versioned requests and raw snapshot capture (AGENTS.md invariant 4).

Every data request names agency, dataflow ID and exact version, and carries both
period bounds. Each response body is kept under the run's raw directory with its
request URL, UTC fetch time and sha256. A gateway-limit hit splits the slice.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx

from absdataapi.config import ApiConfig, DataflowConfig
from absdataapi.periods import period_range, split_range


class RequestError(ValueError):
    """A request would break the bounded, versioned fetch rule."""


class GatewayLimitError(RuntimeError):
    """The response hit the gateway timeout or size limit."""

    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind


class NetworkDisabledError(RuntimeError):
    """A network call was attempted while the network is disabled."""


@dataclass(frozen=True)
class DataRequest:
    agency: str
    dataflow: str
    version: str
    key: str
    start_period: str
    end_period: str
    frequency: str


def build_data_url(api: ApiConfig, req: DataRequest, extra: dict[str, str] | None = None) -> str:
    """Build a data URL. Rejects a missing version, a missing bound or a forbidden parameter."""
    for name in ("agency", "dataflow", "version", "key"):
        value = getattr(req, name)
        if not isinstance(value, str) or not value.strip():
            raise RequestError(f"data request is missing {name}")
    if not req.start_period or not req.end_period:
        raise RequestError("data request must carry both start and end period bounds")
    period_range(req.start_period, req.end_period, req.frequency)  # validates both bounds
    params = dict(extra or {})
    for forbidden in api.forbidden_params:
        if forbidden in params:
            raise RequestError(f"parameter {forbidden!r} is not allowed")
    path = api.endpoints["data"].format(
        agency=req.agency, dataflow=req.dataflow, version=req.version, key=req.key
    )
    query = {
        "format": api.data_format,
        api.start_param: req.start_period,
        api.end_param: req.end_period,
        **params,
    }
    return f"{api.base_url}{path}?{urlencode(query)}"


def build_versions_url(api: ApiConfig, flow: DataflowConfig) -> str:
    path = api.endpoints["dataflow_versions"].format(agency=flow.agency, dataflow=flow.id)
    query = {"detail": api.versions_detail, "format": api.structure_format}
    return f"{api.base_url}{path}?{urlencode(query)}"


def build_structure_url(api: ApiConfig, flow: DataflowConfig) -> str:
    if not flow.version:
        raise RequestError("structure request is missing version")
    path = api.endpoints["dataflow_structure"].format(
        agency=flow.agency, dataflow=flow.id, version=flow.version
    )
    query = {
        "references": api.structure_references,
        "detail": api.structure_detail,
        "format": api.structure_format,
    }
    return f"{api.base_url}{path}?{urlencode(query)}"


@dataclass
class HttpResponse:
    status: int
    body: bytes
    complete: bool
    content_length: int | None
    content_type: str


class Transport(Protocol):
    def get(self, url: str, *, timeout: float, max_bytes: int) -> HttpResponse: ...


class HttpxTransport:
    """Live HTTP transport. Enforces the configured gateway timeout and size limit."""

    def __init__(self, user_agent: str) -> None:
        self._client = httpx.Client(
            # identity encoding keeps Content-Length comparable with the body we store
            headers={"User-Agent": user_agent, "Accept-Encoding": "identity"},
            follow_redirects=False,
        )

    def get(self, url: str, *, timeout: float, max_bytes: int) -> HttpResponse:
        deadline = time.monotonic() + timeout
        chunks: list[bytes] = []
        size = 0
        try:
            with self._client.stream("GET", url, timeout=timeout) as resp:
                declared = resp.headers.get("content-length")
                length = int(declared) if declared and declared.isdigit() else None
                complete = True
                try:
                    for chunk in resp.iter_raw():
                        size += len(chunk)
                        if size > max_bytes:
                            raise GatewayLimitError("size", f"body exceeded {max_bytes} bytes")
                        if time.monotonic() > deadline:
                            raise GatewayLimitError("timeout", f"transfer exceeded {timeout}s")
                        chunks.append(chunk)
                except (httpx.RemoteProtocolError, httpx.ReadError):
                    complete = False
                body = b"".join(chunks)
                if length is not None and length != len(body):
                    complete = False
                return HttpResponse(
                    status=resp.status_code,
                    body=body,
                    complete=complete,
                    content_length=length,
                    content_type=resp.headers.get("content-type", ""),
                )
        except httpx.TimeoutException as exc:
            raise GatewayLimitError("timeout", str(exc)) from exc


class OfflineTransport:
    """Refuses every network call. Used to prove regeneration needs no network."""

    def get(self, url: str, *, timeout: float, max_bytes: int) -> HttpResponse:
        raise NetworkDisabledError(f"network disabled; refused GET {url}")


def utc_now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass
class RawRecord:
    """One HTTP attempt, as written to the raw snapshot index."""

    seq: int
    kind: str
    url: str
    fetched_at_utc: str
    outcome: str
    http_status: int | None
    bytes: int
    sha256: str | None
    file: str | None
    content_type: str
    series_key: str | None = None
    start_period: str | None = None
    end_period: str | None = None
    detail: str = ""


@dataclass
class RawSnapshot:
    """A run's raw directory: response bodies plus index.json."""

    root: Path
    records: list[RawRecord] = field(default_factory=list)

    INDEX_FILE = "index.json"

    def add(self, record: RawRecord, body: bytes | None, suffix: str) -> RawRecord:
        if body is not None:
            name = f"{record.seq:03d}-{record.kind}.{suffix}"
            (self.root / name).write_bytes(body)
            record.file = name
            record.sha256 = hashlib.sha256(body).hexdigest()
            record.bytes = len(body)
        self.records.append(record)
        self.write_index()
        return record

    def write_index(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        payload = [asdict(r) for r in self.records]
        (self.root / self.INDEX_FILE).write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )

    def body(self, record: RawRecord) -> bytes:
        if record.file is None:
            raise FileNotFoundError(f"record {record.seq} has no body")
        data = (self.root / record.file).read_bytes()
        if hashlib.sha256(data).hexdigest() != record.sha256:
            raise ValueError(f"raw body {record.file} does not match its recorded sha256")
        return data

    @classmethod
    def open(cls, root: Path) -> RawSnapshot:
        payload = json.loads((root / cls.INDEX_FILE).read_text(encoding="utf-8"))
        return cls(root=root, records=[RawRecord(**r) for r in payload])

    @classmethod
    def create(cls, root: Path) -> RawSnapshot:
        root.mkdir(parents=True, exist_ok=False)
        snap = cls(root=root)
        snap.write_index()
        return snap


class Fetcher:
    def __init__(
        self,
        api: ApiConfig,
        transport: Transport,
        snapshot: RawSnapshot,
        clock: Callable[[], str] = utc_now,
    ) -> None:
        self.api = api
        self.transport = transport
        self.snapshot = snapshot
        self.clock = clock

    def _next_seq(self) -> int:
        return len(self.snapshot.records) + 1

    def _get(self, kind: str, url: str, suffix: str, **slice_info: Any) -> RawRecord:
        limits = self.api.limits
        fetched_at = self.clock()
        base = {
            "seq": self._next_seq(),
            "kind": kind,
            "url": url,
            "fetched_at_utc": fetched_at,
            "bytes": 0,
            "sha256": None,
            "file": None,
            **slice_info,
        }
        try:
            resp = self.transport.get(
                url, timeout=limits.timeout_seconds, max_bytes=limits.max_response_bytes
            )
        except GatewayLimitError as exc:
            rec = RawRecord(
                **base,
                outcome=f"gateway_limit:{exc.kind}",
                http_status=None,
                content_type="",
                detail=str(exc),
            )
            return self.snapshot.add(rec, None, suffix)
        except httpx.TransportError as exc:
            rec = RawRecord(
                **base,
                outcome="transport_error",
                http_status=None,
                content_type="",
                detail=str(exc),
            )
            return self.snapshot.add(rec, None, suffix)
        if resp.status in limits.gateway_limit_statuses:
            outcome = f"gateway_limit:http_{resp.status}"
        elif not resp.complete:
            outcome = "gateway_limit:truncated"
        else:
            outcome = "completed"
        rec = RawRecord(
            **base, outcome=outcome, http_status=resp.status, content_type=resp.content_type
        )
        return self.snapshot.add(rec, resp.body, suffix)

    def fetch_structure(self, flow: DataflowConfig) -> tuple[RawRecord, RawRecord]:
        versions = self._get("versions", build_versions_url(self.api, flow), "json")
        dsd = self._get("structure", build_structure_url(self.api, flow), "json")
        return versions, dsd

    def fetch_series(self, req: DataRequest) -> list[RawRecord]:
        """Fetch one bounded slice; split it on a gateway-limit hit instead of repeating it."""
        url = build_data_url(self.api, req)
        rec = self._get(
            "data",
            url,
            "csv",
            series_key=req.key,
            start_period=req.start_period,
            end_period=req.end_period,
        )
        if not rec.outcome.startswith("gateway_limit"):
            return [rec]
        n_periods = len(period_range(req.start_period, req.end_period, req.frequency))
        if n_periods <= self.api.limits.min_slice_periods:
            rec.detail = (rec.detail + " unsplittable").strip()
            self.snapshot.write_index()
            return [rec]
        (s1, e1), (s2, e2) = split_range(req.start_period, req.end_period, req.frequency)
        left = DataRequest(**{**asdict(req), "start_period": s1, "end_period": e1})
        right = DataRequest(**{**asdict(req), "start_period": s2, "end_period": e2})
        return [rec, *self.fetch_series(left), *self.fetch_series(right)]


@dataclass
class CsvParse:
    header: list[str]
    rows: list[dict[str, str]]
    errors: list[str]


def parse_sdmx_csv(body: bytes) -> CsvParse:
    """Parse an SDMX-CSV body as strings. Records structural errors instead of guessing."""
    errors: list[str] = []
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        return CsvParse([], [], [f"not utf-8: {exc}"])
    if text and not text.endswith("\n"):
        errors.append("body does not end with a newline (possible truncation)")
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        return CsvParse([], [], ["empty body"])
    except csv.Error as exc:
        return CsvParse([], [], [f"csv error: {exc}"])
    rows: list[dict[str, str]] = []
    try:
        for n, fields in enumerate(reader, start=2):
            if not fields:
                continue
            if len(fields) != len(header):
                errors.append(f"line {n}: {len(fields)} fields, header has {len(header)}")
                continue
            rows.append(dict(zip(header, fields, strict=True)))
    except csv.Error as exc:
        errors.append(f"csv error: {exc}")
    return CsvParse(header, rows, errors)

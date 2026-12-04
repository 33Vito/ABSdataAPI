"""Completeness, base-type and reconciliation-gate checks (AGENTS.md invariants 6 and 8).

Completeness: completed transport, successful parse, matching key and period
bounds, no duplicates, and expected vs actual rows from the configured basis.
Explicitly missing rows (missing status code) are counted separately and never
turned into zero. Unexplained gaps quarantine. A NoRecordsFound response leaves
availability unresolved.

Base-type invariant (continuity §5 item 8, reconciliation §6 B1), by configured mode:
- declared_base: the declared base is asserted only on the configured adjustment codes
  (Original); other series are flagged if they equal the base value at a non-declared
  period.
- non_index: no index base applies; the status is not_stated.
- fy_mean_100: the API states no base, so the status is not_stated. On the configured
  adjustment codes the mean over the reference periods is compared with the base value,
  and the result goes to the inferred_base_* fields, never to base_period_status.
- cvm_reference_year: the API states no base, so the status is not_stated. For each
  configured pair, sum(key) is compared with sum(companion key) over the reference
  periods, and the result goes to the key's inferred_base_* fields.
A failed inferred-base check is an unclassified finding, so it blocks publication.

Reconciliation gate: every finding must carry a taxonomy class, or publication
is blocked.
"""

from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from absdataapi.config import CsvConfig, DataflowConfig, SeriesConfig
from absdataapi.fetch import RawRecord, RawSnapshot, parse_sdmx_csv
from absdataapi.periods import (
    PeriodError,
    period_end_date,
    period_from_index,
    period_index,
    period_range,
)
from absdataapi.structure import Dsd

COMPLETE = "complete"
QUARANTINED = "quarantined"
UNRESOLVED = "unresolved"


@dataclass
class Finding:
    check: str
    series_key: str
    detail: str
    taxonomy: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "series_key": self.series_key,
            "detail": self.detail,
            "taxonomy": self.taxonomy,
        }


@dataclass
class SeriesResult:
    series: SeriesConfig
    status: str = COMPLETE
    issues: list[str] = field(default_factory=list)
    expected_periods: list[str] = field(default_factory=list)
    observations: list[dict[str, str]] = field(default_factory=list)
    obs_record: dict[str, int] = field(default_factory=dict)
    populated: int = 0
    missing_explicit: int = 0
    gaps: list[str] = field(default_factory=list)
    populated_periods: list[str] = field(default_factory=list)
    records: list[int] = field(default_factory=list)

    def quarantine(self, issue: str) -> None:
        self.issues.append(issue)
        if self.status != UNRESOLVED:
            self.status = QUARANTINED

    def as_dict(self) -> dict[str, Any]:
        return {
            "series_key": self.series.key,
            "start_period": self.series.start_period,
            "end_period": self.series.end_period,
            "status": self.status,
            "issues": self.issues,
            "expected_rows": len(self.expected_periods),
            "actual_rows": len(self.observations),
            "populated_rows": self.populated,
            "missing_explicit_rows": self.missing_explicit,
            "gap_periods": self.gaps,
            "raw_records": self.records,
        }


def check_completeness(
    flow: DataflowConfig,
    csv_cfg: CsvConfig,
    dsd: Dsd,
    series: SeriesConfig,
    snapshot: RawSnapshot,
    no_records_marker: str,
) -> SeriesResult:
    """Apply invariant 6 to one configured series, using the raw snapshot only."""
    result = SeriesResult(series=series)
    if flow.expected_coverage_basis != "every_period_in_bounds":
        result.quarantine(f"unsupported expected-coverage basis {flow.expected_coverage_basis!r}")
        return result
    result.expected_periods = period_range(series.start_period, series.end_period, flow.frequency)
    records = [r for r in snapshot.records if r.kind == "data" and r.series_key == series.key]
    result.records = [r.seq for r in records]
    if not records:
        result.quarantine("no request recorded for this series")
        return result

    leaves: list[RawRecord] = []
    for rec in records:
        if rec.outcome.startswith("gateway_limit"):
            if "unsplittable" in rec.detail:
                result.quarantine(f"record {rec.seq}: {rec.outcome} on a minimum-size slice")
            continue
        if rec.outcome != "completed":
            result.quarantine(f"record {rec.seq}: transport {rec.outcome}")
            continue
        leaves.append(rec)

    covered: set[str] = set()
    dataflow_ref = f"{flow.agency}:{flow.id}({flow.version})"
    dim_ids = dsd.dimension_ids()
    seen: dict[str, int] = {}
    for rec in leaves:
        assert rec.start_period and rec.end_period
        bounds = period_range(rec.start_period, rec.end_period, flow.frequency)
        body = snapshot.body(rec)
        if rec.http_status == 404 and no_records_marker.encode() in body:
            result.issues.append(
                f"record {rec.seq}: {no_records_marker} for {rec.start_period}..{rec.end_period}; "
                "availability unresolved"
            )
            result.status = UNRESOLVED
            covered.update(bounds)
            continue
        if rec.http_status != 200:
            result.quarantine(f"record {rec.seq}: HTTP {rec.http_status}")
            continue
        parsed = parse_sdmx_csv(body)
        for err in parsed.errors:
            result.quarantine(f"record {rec.seq}: parse: {err}")
        required = [csv_cfg.dataflow_column, csv_cfg.time_column, csv_cfg.value_column, *dim_ids]
        missing_cols = [c for c in required if c not in parsed.header]
        if missing_cols:
            result.quarantine(f"record {rec.seq}: missing columns {missing_cols}")
            continue
        covered.update(bounds)
        bound_set = set(bounds)
        for row in parsed.rows:
            key = ".".join(row[d] for d in dim_ids)
            period = row[csv_cfg.time_column]
            if row[csv_cfg.dataflow_column] != dataflow_ref:
                result.quarantine(
                    f"record {rec.seq}: row dataflow {row[csv_cfg.dataflow_column]!r} "
                    f"is not {dataflow_ref}"
                )
                continue
            if key != series.key:
                result.quarantine(f"record {rec.seq}: row key {key} is not {series.key}")
                continue
            if period not in bound_set:
                result.quarantine(f"record {rec.seq}: period {period} outside request bounds")
                continue
            if period in seen:
                result.quarantine(f"record {rec.seq}: duplicate period {period}")
                continue
            seen[period] = rec.seq
            value = row[csv_cfg.value_column]
            status = row.get(csv_cfg.status_attribute, "")
            if value == "":
                if status == csv_cfg.missing_status_code:
                    result.missing_explicit += 1
                else:
                    result.quarantine(
                        f"record {rec.seq}: period {period} has no value and no missing status"
                    )
            else:
                try:
                    Decimal(value)
                except InvalidOperation:
                    result.quarantine(f"record {rec.seq}: period {period} value {value!r}")
                    continue
                result.populated += 1
                result.populated_periods.append(period)
            result.observations.append(row)
            result.obs_record[period] = rec.seq

    uncovered = [p for p in result.expected_periods if p not in covered]
    if uncovered:
        result.quarantine(f"no completed response covers {uncovered[0]}..{uncovered[-1]}")
    if result.status != UNRESOLVED:
        result.gaps = [p for p in result.expected_periods if p in covered and p not in seen]
        if result.gaps:
            result.quarantine(f"unexplained gaps: {result.gaps}")
    return result


def _last_weekday(year: int, month: int, weekday: int) -> dt.date:
    last = calendar.monthrange(year, month)[1]
    day = dt.date(year, month, last)
    return day - dt.timedelta(days=(day.weekday() - weekday) % 7)


def expected_latest_period(
    rule: str, on: dt.date, frequency: str, lag_days: int | None = None
) -> str:
    """Latest reference period the configured cadence says should be released by `on`."""
    if rule == "approx_lag_after_period_end" and lag_days is not None:
        current = (
            f"{on.year:04d}-{on.month:02d}"
            if frequency == "M"
            else f"{on.year:04d}-Q{(on.month - 1) // 3 + 1}"
        )
        idx = period_index(current, frequency)
        while (
            period_end_date(period_from_index(idx, frequency), frequency)
            + dt.timedelta(days=lag_days)
            > on
        ):
            idx -= 1
        return period_from_index(idx, frequency)
    if rule != "last_wednesday_of_following_month" or frequency != "M":
        raise ValueError(f"unsupported release cadence {rule!r} for frequency {frequency!r}")
    idx = period_index(f"{on.year:04d}-{on.month:02d}", "M") - 1
    while True:
        ref = period_from_index(idx, "M")
        release_month = period_from_index(idx + 1, "M")
        year, month = int(release_month[:4]), int(release_month[5:])
        if _last_weekday(year, month, calendar.WEDNESDAY) <= on:
            return ref
        idx -= 1


def staleness_evaluated(flow: DataflowConfig) -> bool:
    """False when the notes record no release rule, so no staleness check can run."""
    return flow.release_cadence.rule != "not_documented"


def staleness_alert(
    flow: DataflowConfig, series: SeriesConfig, result: SeriesResult, on: dt.date
) -> str | None:
    """Alert when the latest populated period lags the cadence by more than the allowance."""
    cadence = flow.release_cadence
    if not staleness_evaluated(flow):
        return None
    try:
        expected = expected_latest_period(cadence.rule, on, flow.frequency, cadence.lag_days)
    except (ValueError, PeriodError) as exc:
        return f"{series.key}: cadence check not run: {exc}"
    target = min(
        period_index(expected, flow.frequency), period_index(series.end_period, flow.frequency)
    )
    periods = result.populated_periods
    if not periods:
        expected_through = period_from_index(target, flow.frequency)
        return f"{series.key}: no observations; expected through {expected_through}"
    latest = max(period_index(p, flow.frequency) for p in periods)
    if target - latest > cadence.staleness_cycles:
        return (
            f"{series.key}: latest period {period_from_index(latest, flow.frequency)} "
            f"lags expected {period_from_index(target, flow.frequency)} by more than "
            f"{cadence.staleness_cycles} release cycle(s)"
        )
    return None


NOT_STATED_NOTE = "not stated in API"
INFERRED_PASS = "pass"
INFERRED_FAIL = "fail"


@dataclass
class BaseResult:
    status: str
    note: str
    findings: list[Finding]
    # Inferred base (fy_mean_100, cvm_reference_year). Empty where no check applies.
    # inferred_base_period is written only when the check passes.
    inferred_base_period: str = ""
    inferred_base_method: str = ""
    inferred_base_check: str = ""
    inferred_base_detail: str = ""


def check_base(
    flow: DataflowConfig,
    dsd: Dsd,
    series: SeriesConfig,
    observations: list[dict[str, str]],
    csv_cfg: CsvConfig,
    companions: dict[str, list[dict[str, str]]] | None = None,
) -> BaseResult:
    """Base-type-aware reference-period invariant for one series, by configured mode.

    `companions` maps other configured series keys to their observations; the
    cvm_reference_year mode reads the companion key from it.
    """
    cfg = flow.base_invariant
    if cfg.mode == "declared_base":
        return _check_declared_base(flow, dsd, series, observations, csv_cfg)
    findings: list[Finding] = []
    delivered = {row.get(cfg.base_attribute, "") for row in observations}
    delivered.discard("")
    if delivered:
        findings.append(
            Finding(
                "base_period",
                series.key,
                f"API delivered base code(s) {sorted(delivered)} but base mode {cfg.mode} "
                "configures no stated base",
                None,
            )
        )
        return BaseResult("quarantined", "base code delivered where none is configured", findings)
    if cfg.mode == "fy_mean_100":
        pos = dsd.dimension_ids().index(cfg.assert_dimension)
        if series.key.split(".")[pos] not in cfg.assert_codes:
            return BaseResult("not_stated", NOT_STATED_NOTE, findings)
        ok, detail = _fy_mean_check(flow, observations, csv_cfg)
    elif cfg.mode == "cvm_reference_year":
        pair = next((p for p in cfg.pairs if p.key == series.key), None)
        if pair is None:
            return BaseResult("not_stated", NOT_STATED_NOTE, findings)
        companion = (companions or {}).get(pair.companion_key)
        if companion is None:
            ok, detail = False, f"companion series {pair.companion_key} has no observations"
        else:
            ok, detail = _cvm_check(
                flow, series.key, observations, pair.companion_key, companion, csv_cfg
            )
    else:
        # non_index: no index base applies.
        return BaseResult("not_stated", NOT_STATED_NOTE, findings)
    if ok:
        return BaseResult(
            "not_stated",
            NOT_STATED_NOTE,
            findings,
            inferred_base_period=cfg.inferred_base_period,
            inferred_base_method=cfg.mode,
            inferred_base_check=INFERRED_PASS,
            inferred_base_detail=detail,
        )
    findings.append(
        Finding(
            "inferred_base",
            series.key,
            f"{cfg.mode} check for {cfg.inferred_base_period} failed: {detail}",
            None,
        )
    )
    return BaseResult(
        "not_stated",
        NOT_STATED_NOTE,
        findings,
        inferred_base_method=cfg.mode,
        inferred_base_check=INFERRED_FAIL,
        inferred_base_detail=detail,
    )


def _window_values(
    flow: DataflowConfig, observations: list[dict[str, str]], csv_cfg: CsvConfig
) -> tuple[list[Decimal], list[str]]:
    """Delivered values over the reference periods, and the periods without a value."""
    cfg = flow.base_invariant
    window = period_range(cfg.reference_start_period, cfg.reference_end_period, flow.frequency)
    by_period = {row[csv_cfg.time_column]: row[csv_cfg.value_column] for row in observations}
    values: list[Decimal] = []
    missing: list[str] = []
    for period in window:
        raw = by_period.get(period, "")
        try:
            values.append(Decimal(raw))
        except InvalidOperation:
            missing.append(period)
    return values, missing


def _equal(flow: DataflowConfig, a: Decimal, b: Decimal) -> bool:
    comparison = flow.base_invariant.comparison
    if comparison != "exact":
        raise ValueError(f"unsupported base comparison {comparison!r}")
    return a == b


def _window_text(flow: DataflowConfig) -> str:
    cfg = flow.base_invariant
    return f"{cfg.reference_start_period}..{cfg.reference_end_period}"


def _fy_mean_check(
    flow: DataflowConfig, observations: list[dict[str, str]], csv_cfg: CsvConfig
) -> tuple[bool, str]:
    cfg = flow.base_invariant
    values, missing = _window_values(flow, observations, csv_cfg)
    if missing:
        return False, f"reference periods without a value: {missing}"
    total = sum(values, Decimal(0))
    mean = total / Decimal(len(values))
    ok = _equal(flow, mean, Decimal(cfg.base_value))
    return ok, (
        f"mean over {_window_text(flow)} = {total} / {len(values)} = {mean}; "
        f"expected {cfg.base_value} ({cfg.comparison})"
    )


def _cvm_check(
    flow: DataflowConfig,
    key: str,
    observations: list[dict[str, str]],
    companion_key: str,
    companion: list[dict[str, str]],
    csv_cfg: CsvConfig,
) -> tuple[bool, str]:
    cfg = flow.base_invariant
    own, own_missing = _window_values(flow, observations, csv_cfg)
    other, other_missing = _window_values(flow, companion, csv_cfg)
    if own_missing or other_missing:
        return False, (
            f"reference periods without a value: {key} {own_missing}, "
            f"{companion_key} {other_missing}"
        )
    own_sum = sum(own, Decimal(0))
    other_sum = sum(other, Decimal(0))
    ok = _equal(flow, own_sum, other_sum)
    return ok, (
        f"sum over {_window_text(flow)}: {key} = {own_sum}, {companion_key} = {other_sum}, "
        f"difference {own_sum - other_sum} ({cfg.comparison})"
    )


def _check_declared_base(
    flow: DataflowConfig,
    dsd: Dsd,
    series: SeriesConfig,
    observations: list[dict[str, str]],
    csv_cfg: CsvConfig,
) -> BaseResult:
    """declared_base mode: the API states a point-in-time base (unchanged behaviour)."""
    cfg = flow.base_invariant
    findings: list[Finding] = []
    delivered = {row.get(cfg.base_attribute, "") for row in observations}
    delivered.discard("")
    if not delivered:
        return BaseResult("not_stated", NOT_STATED_NOTE, findings)
    if len(delivered) > 1:
        findings.append(
            Finding(
                "base_period",
                series.key,
                f"several base codes delivered: {sorted(delivered)}",
                None,
            )
        )
        return BaseResult("quarantined", "several base codes delivered", findings)
    code = next(iter(delivered))
    if code != cfg.declared_base_code:
        findings.append(
            Finding(
                "base_period",
                series.key,
                f"delivered base code {code} differs from configured {cfg.declared_base_code}",
                None,
            )
        )
        return BaseResult("quarantined", "base code differs from configured base", findings)

    pos = dsd.dimension_ids().index(cfg.assert_dimension)
    adjustment = series.key.split(".")[pos]
    base_value = Decimal(cfg.base_value)
    at_base: dict[str, Decimal] = {}
    for row in observations:
        value = row[csv_cfg.value_column]
        if value != "" and Decimal(value) == base_value:
            at_base[row[csv_cfg.time_column]] = Decimal(value)

    if adjustment in cfg.assert_codes:
        value_at_declared = next(
            (
                row[csv_cfg.value_column]
                for row in observations
                if row[csv_cfg.time_column] == cfg.declared_base_period
            ),
            "",
        )
        if value_at_declared != "" and Decimal(value_at_declared) == base_value:
            return BaseResult(
                "verified",
                f"equals {cfg.base_value} at declared base {cfg.declared_base_period}",
                findings,
            )
        findings.append(
            Finding(
                "base_period",
                series.key,
                f"declared base {cfg.declared_base_period} not met: value "
                f"{value_at_declared or 'absent'}; possible unannounced re-referencing",
                None,
            )
        )
        return BaseResult("quarantined", "declared base not met", findings)

    elsewhere = sorted(p for p in at_base if p != cfg.declared_base_period)
    if elsewhere:
        findings.append(
            Finding(
                "base_period",
                series.key,
                f"equals {cfg.base_value} at non-declared period(s) {elsewhere} while "
                f"base code {code} declares {cfg.declared_base_period}",
                "B1",
            )
        )
        return BaseResult("quarantined", f"equals {cfg.base_value} at {elsewhere}", findings)
    if series.key in cfg.known_mislabelled:
        findings.append(
            Finding(
                "base_period", series.key, "research notes record this base label as wrong", "B1"
            )
        )
        return BaseResult("quarantined", "notes record the base label as wrong", findings)
    # The API declares the base and no contradiction check fails, but this adjustment type
    # does not allow confirming it from observations alone (reconciliation §4 D5).
    return BaseResult(
        "declared_only",
        "base declared by the API; not contradicted by the observations",
        findings,
    )


def publication_gate(findings: list[Finding], taxonomy: tuple[str, ...]) -> list[Finding]:
    """Findings that block publication: those without a known taxonomy class (invariant 8)."""
    return [f for f in findings if f.taxonomy is None or f.taxonomy not in taxonomy]

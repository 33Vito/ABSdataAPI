"""Load and validate the dataflow and lineage configuration.

Every operational value comes from config/ (AGENTS.md invariant 2). The loader
rejects any dataflow, series or evidence-bearing block that lacks an evidence
locator or a verified_on date (invariant 1).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from absdataapi.periods import period_index, period_range, validate_period


class ConfigError(ValueError):
    """The configuration is incomplete or inconsistent."""


# Rebase detection modes the loader accepts. Only "proposed" exists: the notes record
# no ratio tolerance, so a suspected rebase is alerted and rows are never relabelled.
# An evidenced mode is added only when Research records a tolerance.
REBASE_DETECTION_MODES = ("proposed",)

# Base-invariant modes (continuity §5 item 8). Each is a convention, not a dataflow:
# - declared_base: the API states a point-in-time base; assert it on assert_codes.
# - non_index: no index base applies; base_period_status is not_stated.
# - fy_mean_100: the API states no base; the mean over the reference periods is checked
#   against base_value on assert_codes and recorded in the inferred_base_* columns.
# - cvm_reference_year: the API states no base; for each configured pair, the sum of the
#   key over the reference periods is compared with the sum of its companion key.
BASE_MODES = ("declared_base", "non_index", "fy_mean_100", "cvm_reference_year")
# How an inferred-base check compares numbers. Only "exact" exists: the notes record no
# tolerance. A tolerance mode is added only when Research records one.
BASE_COMPARISONS = ("exact",)
# Release-cadence rules the staleness check understands.
CADENCE_RULES = (
    "last_wednesday_of_following_month",
    "approx_lag_after_period_end",
    "not_documented",
)

_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Evidence:
    locator: str
    verified_on: dt.date


@dataclass(frozen=True)
class ComponentPin:
    id: str
    codelist: str | None
    codelist_version: str | None


@dataclass(frozen=True)
class StructureHashes:
    """Pinned sha256 of the DSD body and of each referenced codelist body (invariant 3)."""

    evidence: Evidence
    probed_at_utc: tuple[str, ...]
    hashed_objects: str
    canonical_form: str
    volatile_fields: tuple[str, ...]
    dsd_sha256: str
    codelists: dict[tuple[str, str], str]


@dataclass(frozen=True)
class PinnedStructure:
    evidence: Evidence
    available_versions: tuple[str, ...]
    ceased_marker: str
    dsd_agency: str
    dsd_id: str
    dsd_version: str
    dimensions: tuple[ComponentPin, ...]
    attributes: tuple[ComponentPin, ...]
    content_hashes: StructureHashes


@dataclass(frozen=True)
class SeriesConfig:
    key: str
    role: str
    description: str
    evidence: Evidence
    start_period: str
    end_period: str


@dataclass(frozen=True)
class BasePair:
    """A key whose inferred base is checked against a companion key (cvm_reference_year)."""

    key: str
    companion_key: str


@dataclass(frozen=True)
class BaseInvariantConfig:
    evidence: Evidence
    mode: str
    base_attribute: str
    # declared_base
    declared_base_code: str = ""
    declared_base_period: str = ""
    known_mislabelled: tuple[str, ...] = ()
    # declared_base and fy_mean_100
    base_value: str = ""
    assert_dimension: str = ""
    assert_codes: tuple[str, ...] = ()
    # fy_mean_100 and cvm_reference_year
    reference_start_period: str = ""
    reference_end_period: str = ""
    inferred_base_period: str = ""
    comparison: str = ""
    comparison_evidence: str = ""
    # cvm_reference_year
    pairs: tuple[BasePair, ...] = ()


@dataclass(frozen=True)
class RevisionConfig:
    evidence: Evidence
    rebase_min_share: float
    rebase_ratio_tolerance: float
    rebase_detection: str
    rebase_detection_evidence: str


@dataclass(frozen=True)
class CadenceConfig:
    evidence: Evidence
    rule: str
    staleness_cycles: int
    lag_days: int | None = None


@dataclass(frozen=True)
class DataflowConfig:
    name: str
    agency: str
    id: str
    version: str
    frequency: str
    scope: str
    evidence: Evidence
    pinned_structure: PinnedStructure
    key_validation: dict[str, Any]
    series: tuple[SeriesConfig, ...]
    expected_coverage_basis: str
    expected_coverage_evidence: Evidence
    release_cadence: CadenceConfig
    base_invariant: BaseInvariantConfig
    revisions: RevisionConfig


@dataclass(frozen=True)
class RequestLimits:
    evidence: Evidence
    timeout_seconds: float
    max_response_bytes: int
    gateway_limit_statuses: tuple[int, ...]
    min_slice_periods: int


@dataclass(frozen=True)
class ApiConfig:
    base_url: str
    evidence: Evidence
    endpoints: dict[str, str]
    structure_format: str
    versions_detail: str
    structure_references: str
    structure_detail: str
    data_format: str
    start_param: str
    end_param: str
    forbidden_params: tuple[str, ...]
    limits: RequestLimits
    no_records_marker: str
    user_agent: str


@dataclass(frozen=True)
class CsvConfig:
    dataflow_column: str
    time_column: str
    value_column: str
    status_attribute: str
    missing_status_code: str


@dataclass(frozen=True)
class ScheduleConfig:
    evidence: Evidence
    timezone: str
    poll_from_local: str


@dataclass(frozen=True)
class RightsConfig:
    evidence: Evidence
    fields: dict[str, str]


@dataclass(frozen=True)
class LineageEnd:
    agency: str
    dataflow: str
    version: str
    key: str


@dataclass(frozen=True)
class LineageLink:
    concept: str
    source: LineageEnd | None
    target: LineageEnd
    relation: str
    factor: str | None
    note: str
    evidence: str


@dataclass(frozen=True)
class Config:
    api: ApiConfig
    csv: CsvConfig
    schedule: ScheduleConfig
    rights: RightsConfig
    dataflows: tuple[DataflowConfig, ...]
    taxonomy: tuple[str, ...]
    non_deterministic_fields: tuple[str, ...]
    tracked_metadata_attributes: tuple[str, ...]
    lineage: tuple[LineageLink, ...]
    sha256: str

    def dataflow(self, name: str) -> DataflowConfig:
        for flow in self.dataflows:
            if flow.name == name:
                return flow
        raise ConfigError(f"no dataflow named {name!r} in config")


def _req(block: dict[str, Any], field: str, where: str) -> Any:
    if field not in block or block[field] is None or block[field] == "":
        raise ConfigError(f"{where}: missing required field {field!r}")
    return block[field]


def _str(block: dict[str, Any], field: str, where: str) -> str:
    value = _req(block, field, where)
    if not isinstance(value, str):
        raise ConfigError(f"{where}.{field}: expected a quoted string, got {type(value).__name__}")
    return value


def _evidence(block: dict[str, Any], where: str) -> Evidence:
    """Return the block's evidence, or reject the block (invariant 1)."""
    if not isinstance(block, dict):
        raise ConfigError(f"{where}: expected a mapping")
    locator = block.get("evidence")
    if not isinstance(locator, str) or not locator.strip():
        raise ConfigError(f"{where}: missing evidence locator")
    raw = block.get("verified_on")
    if raw in (None, ""):
        raise ConfigError(f"{where}: missing verified_on")
    try:
        verified = raw if isinstance(raw, dt.date) else dt.date.fromisoformat(str(raw))
    except ValueError as exc:
        raise ConfigError(f"{where}: verified_on {raw!r} is not an ISO date") from exc
    return Evidence(locator=locator, verified_on=verified)


def _component(raw: dict[str, Any], where: str) -> ComponentPin:
    codelist = raw.get("codelist")
    version = raw.get("codelist_version")
    if (codelist is None) != (version is None):
        raise ConfigError(f"{where}: codelist and codelist_version must both be set or both null")
    return ComponentPin(id=_str(raw, "id", where), codelist=codelist, codelist_version=version)


def _sha(value: Any, where: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise ConfigError(f"{where}: expected a lowercase hex sha256")
    return value


def _content_hashes(raw: dict[str, Any], where: str) -> StructureHashes:
    codelists: dict[tuple[str, str], str] = {}
    for i, entry in enumerate(_req(raw, "codelists", where)):
        cwhere = f"{where}.codelists[{i}]"
        ref = (_str(entry, "id", cwhere), _str(entry, "version", cwhere))
        if ref in codelists:
            raise ConfigError(f"{cwhere}: duplicate codelist {ref[0]}({ref[1]})")
        codelists[ref] = _sha(entry.get("sha256"), f"{cwhere}.sha256")
    probed = _req(raw, "probed_at_utc", where)
    if not isinstance(probed, list) or not probed:
        raise ConfigError(f"{where}.probed_at_utc: expected a list of probe times")
    return StructureHashes(
        evidence=_evidence(raw, where),
        probed_at_utc=tuple(str(t) for t in probed),
        hashed_objects=_str(raw, "hashed_objects", where),
        canonical_form=_str(raw, "canonical_form", where),
        volatile_fields=tuple(str(f) for f in raw.get("volatile_fields") or []),
        dsd_sha256=_sha(raw.get("dsd_sha256"), f"{where}.dsd_sha256"),
        codelists=codelists,
    )


def _pinned(raw: dict[str, Any], where: str) -> PinnedStructure:
    dsd = _req(raw, "dsd", where)
    dimensions = tuple(
        _component(d, f"{where}.dimensions[{i}]")
        for i, d in enumerate(_req(raw, "dimensions", where))
    )
    attributes = tuple(
        _component(a, f"{where}.attributes[{i}]")
        for i, a in enumerate(_req(raw, "attributes", where))
    )
    hashes = _content_hashes(_req(raw, "content_hashes", where), f"{where}.content_hashes")
    referenced = {
        (c.codelist, c.codelist_version)
        for c in (*dimensions, *attributes)
        if c.codelist is not None and c.codelist_version is not None
    }
    if set(hashes.codelists) != referenced:
        raise ConfigError(
            f"{where}.content_hashes: codelist hashes must cover exactly the referenced codelists"
        )
    return PinnedStructure(
        evidence=_evidence(raw, where),
        available_versions=tuple(str(v) for v in _req(raw, "available_versions", where)),
        ceased_marker=_str(raw, "ceased_marker", where),
        dsd_agency=_str(dsd, "agency", f"{where}.dsd"),
        dsd_id=_str(dsd, "id", f"{where}.dsd"),
        dsd_version=_str(dsd, "version", f"{where}.dsd"),
        dimensions=dimensions,
        attributes=attributes,
        content_hashes=hashes,
    )


def _cadence(raw: dict[str, Any], where: str) -> CadenceConfig:
    rule = _str(raw, "rule", where)
    if rule not in CADENCE_RULES:
        raise ConfigError(f"{where}.rule: {rule!r} is not one of {CADENCE_RULES}")
    lag_days: int | None = None
    if rule == "approx_lag_after_period_end":
        lag_days = int(_req(raw, "lag_days", where))
        if lag_days < 0:
            raise ConfigError(f"{where}.lag_days: must not be negative")
    return CadenceConfig(
        evidence=_evidence(raw, where),
        rule=rule,
        staleness_cycles=int(_req(raw, "staleness_cycles", where)),
        lag_days=lag_days,
    )


def _bounds_hold(series: SeriesConfig, periods: list[str], frequency: str) -> bool:
    lo = period_index(series.start_period, frequency)
    hi = period_index(series.end_period, frequency)
    return all(lo <= period_index(p, frequency) <= hi for p in periods)


def _assert_position(base: dict[str, Any], where: str, pinned: PinnedStructure) -> int:
    dimension = _str(base, "assert_dimension", where)
    dim_ids = [d.id for d in pinned.dimensions]
    if dimension not in dim_ids:
        raise ConfigError(f"{where}: assert_dimension is not a pinned DSD dimension")
    return dim_ids.index(dimension)


def _reference_window(base: dict[str, Any], where: str, frequency: str) -> tuple[str, str]:
    start = validate_period(_str(base, "reference_start_period", where), frequency)
    end = validate_period(_str(base, "reference_end_period", where), frequency)
    if period_index(start, frequency) > period_index(end, frequency):
        raise ConfigError(f"{where}: reference_start_period is after reference_end_period")
    comparison = _str(base, "comparison", where)
    if comparison not in BASE_COMPARISONS:
        raise ConfigError(f"{where}.comparison: {comparison!r} is not one of {BASE_COMPARISONS}")
    _str(base, "comparison_evidence", where)
    _str(base, "inferred_base_period", where)
    return start, end


def _base_invariant(
    base: dict[str, Any],
    where: str,
    pinned: PinnedStructure,
    series: list[SeriesConfig],
    frequency: str,
) -> BaseInvariantConfig:
    evidence = _evidence(base, where)
    mode = _str(base, "mode", where)
    if mode not in BASE_MODES:
        raise ConfigError(f"{where}.mode: {mode!r} is not one of {BASE_MODES}")
    attribute = _str(base, "base_attribute", where)
    if mode == "non_index":
        return BaseInvariantConfig(evidence=evidence, mode=mode, base_attribute=attribute)

    if mode == "declared_base":
        pos = _assert_position(base, where, pinned)
        cfg = BaseInvariantConfig(
            evidence=evidence,
            mode=mode,
            base_attribute=attribute,
            declared_base_code=_str(base, "declared_base_code", where),
            declared_base_period=validate_period(
                _str(base, "declared_base_period", where), frequency
            ),
            base_value=_str(base, "base_value", where),
            assert_dimension=_str(base, "assert_dimension", where),
            assert_codes=tuple(str(c) for c in _req(base, "assert_codes", where)),
            known_mislabelled=tuple(
                _str(k, "key", f"{where}.known_mislabelled")
                for k in base.get("known_mislabelled") or []
            ),
        )
        for s in series:
            asserted = s.key.split(".")[pos] in cfg.assert_codes
            if asserted and not _bounds_hold(s, [cfg.declared_base_period], frequency):
                raise ConfigError(
                    f"{where}: series {s.key} needs the declared base period inside its bounds"
                )
        return cfg

    start, end = _reference_window(base, where, frequency)
    window = period_range(start, end, frequency)
    common: dict[str, Any] = {
        "evidence": evidence,
        "mode": mode,
        "base_attribute": attribute,
        "reference_start_period": start,
        "reference_end_period": end,
        "inferred_base_period": _str(base, "inferred_base_period", where),
        "comparison": _str(base, "comparison", where),
        "comparison_evidence": _str(base, "comparison_evidence", where),
    }
    if mode == "fy_mean_100":
        pos = _assert_position(base, where, pinned)
        cfg = BaseInvariantConfig(
            **common,
            base_value=_str(base, "base_value", where),
            assert_dimension=_str(base, "assert_dimension", where),
            assert_codes=tuple(str(c) for c in _req(base, "assert_codes", where)),
        )
        asserted_series = [s for s in series if s.key.split(".")[pos] in cfg.assert_codes]
        if not asserted_series:
            raise ConfigError(f"{where}: no configured series has an asserted code")
        for s in asserted_series:
            if not _bounds_hold(s, window, frequency):
                raise ConfigError(
                    f"{where}: series {s.key} needs the reference periods inside its bounds"
                )
        return cfg

    # cvm_reference_year
    by_key = {s.key: s for s in series}
    pairs: list[BasePair] = []
    for i, p in enumerate(_req(base, "pairs", where)):
        pwhere = f"{where}.pairs[{i}]"
        pair = BasePair(_str(p, "key", pwhere), _str(p, "companion_key", pwhere))
        for key in (pair.key, pair.companion_key):
            if key not in by_key:
                raise ConfigError(f"{pwhere}: {key} is not a configured series")
            if not _bounds_hold(by_key[key], window, frequency):
                raise ConfigError(
                    f"{pwhere}: series {key} needs the reference periods inside its bounds"
                )
        pairs.append(pair)
    if not pairs:
        raise ConfigError(f"{where}: cvm_reference_year needs at least one pair")
    return BaseInvariantConfig(**common, pairs=tuple(pairs))


def _dataflow(raw: dict[str, Any], index: int) -> DataflowConfig:
    where = f"dataflows[{index}]"
    evidence = _evidence(raw, where)
    version = _str(raw, "version", where)
    frequency = _str(raw, "frequency", where)
    pinned = _pinned(_req(raw, "pinned_structure", where), f"{where}.pinned_structure")
    if pinned.dsd_version != version:
        raise ConfigError(f"{where}: pinned DSD version differs from the dataflow version")
    key_validation = _req(raw, "key_validation", where)
    _evidence(key_validation, f"{where}.key_validation")
    arity = int(_req(key_validation, "dsd_dimension_count", f"{where}.key_validation"))
    if arity != len(pinned.dimensions):
        raise ConfigError(f"{where}: key_validation arity differs from the pinned DSD dimensions")

    series: list[SeriesConfig] = []
    for j, s in enumerate(_req(raw, "series", where)):
        swhere = f"{where}.series[{j}]"
        key = _str(s, "key", swhere)
        if len(key.split(".")) != arity:
            raise ConfigError(f"{swhere}: key {key!r} does not have {arity} positions")
        start = validate_period(_str(s, "start_period", swhere), frequency)
        end = validate_period(_str(s, "end_period", swhere), frequency)
        if period_index(start, frequency) > period_index(end, frequency):
            raise ConfigError(f"{swhere}: start_period is after end_period")
        series.append(
            SeriesConfig(
                key=key,
                role=_str(s, "role", swhere),
                description=_str(s, "description", swhere),
                evidence=_evidence(s, swhere),
                start_period=start,
                end_period=end,
            )
        )
    if not series:
        raise ConfigError(f"{where}: no series configured")

    coverage = _req(raw, "expected_coverage", where)
    cadence = _cadence(_req(raw, "release_cadence", where), f"{where}.release_cadence")
    base_cfg = _base_invariant(
        _req(raw, "base_invariant", where), f"{where}.base_invariant", pinned, series, frequency
    )

    rev = _req(raw, "revisions", where)
    rwhere = f"{where}.revisions"
    detection = _str(rev, "rebase_detection", rwhere)
    if detection not in REBASE_DETECTION_MODES:
        raise ConfigError(
            f"{rwhere}.rebase_detection: {detection!r} is not one of {REBASE_DETECTION_MODES}"
        )
    return DataflowConfig(
        name=_str(raw, "name", where),
        agency=_str(raw, "agency", where),
        id=_str(raw, "id", where),
        version=version,
        frequency=frequency,
        scope=_str(raw, "scope", where),
        evidence=evidence,
        pinned_structure=pinned,
        key_validation=key_validation,
        series=tuple(series),
        expected_coverage_basis=_str(coverage, "basis", f"{where}.expected_coverage"),
        expected_coverage_evidence=_evidence(coverage, f"{where}.expected_coverage"),
        release_cadence=cadence,
        base_invariant=base_cfg,
        revisions=RevisionConfig(
            evidence=_evidence(rev, f"{where}.revisions"),
            rebase_min_share=float(_req(rev, "rebase_min_share", f"{where}.revisions")),
            rebase_ratio_tolerance=float(_req(rev, "rebase_ratio_tolerance", f"{where}.revisions")),
            rebase_detection=detection,
            rebase_detection_evidence=_str(rev, "rebase_detection_evidence", rwhere),
        ),
    )


def _lineage_end(raw: dict[str, Any] | None, where: str) -> LineageEnd | None:
    if raw is None:
        return None
    return LineageEnd(
        agency=_str(raw, "agency", where),
        dataflow=_str(raw, "dataflow", where),
        version=_str(raw, "version", where),
        key=_str(raw, "key", where),
    )


def load_lineage(path: Path) -> tuple[LineageLink, ...]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    links: list[LineageLink] = []
    for i, link in enumerate(raw.get("links") or []):
        where = f"lineage.links[{i}]"
        target = _lineage_end(_req(link, "to", where), f"{where}.to")
        assert target is not None
        links.append(
            LineageLink(
                concept=_str(link, "concept", where),
                source=_lineage_end(link.get("from"), f"{where}.from"),
                target=target,
                relation=_str(link, "relation", where),
                factor=link.get("factor"),
                note=_str(link, "note", where),
                evidence=_str(link, "evidence", where),
            )
        )
    return tuple(links)


def _tracked_metadata(block: dict[str, Any], csv_cfg: CsvConfig) -> tuple[str, ...]:
    where = "revision_store.tracked_metadata_attributes"
    raw = _req(block, "tracked_metadata_attributes", "revision_store")
    if not isinstance(raw, list) or not raw or not all(isinstance(a, str) and a for a in raw):
        raise ConfigError(f"{where}: expected a non-empty list of attribute IDs")
    if len({a.lower() for a in raw}) != len(raw):
        raise ConfigError(f"{where}: attribute IDs must be unique")
    compared = {csv_cfg.time_column, csv_cfg.value_column, csv_cfg.status_attribute}
    overlap = sorted(compared & set(raw))
    if overlap:
        raise ConfigError(f"{where}: {overlap} are compared as the value, not as metadata")
    return tuple(raw)


def parse_config(raw: dict[str, Any], lineage: tuple[LineageLink, ...], sha256: str) -> Config:
    api = _req(raw, "api", "config")
    limits = _req(api, "request_limits", "api")
    sq = _req(api, "structure_query", "api")
    dq = _req(api, "data_query", "api")
    csv_raw = _req(raw, "sdmx_csv", "config")
    schedule = _req(raw, "schedule", "config")
    rights = _req(raw, "rights", "config")
    recon = _req(raw, "reconciliation", "config")
    regen = _req(raw, "regeneration", "config")
    rstore = _req(raw, "revision_store", "config")
    _evidence(rstore, "revision_store")
    csv_cfg = CsvConfig(
        dataflow_column=_str(csv_raw, "dataflow_column", "sdmx_csv"),
        time_column=_str(csv_raw, "time_column", "sdmx_csv"),
        value_column=_str(csv_raw, "value_column", "sdmx_csv"),
        status_attribute=_str(csv_raw, "status_attribute", "sdmx_csv"),
        missing_status_code=_str(csv_raw, "missing_status_code", "sdmx_csv"),
    )
    tracked = _tracked_metadata(rstore, csv_cfg)
    base_url = _str(api, "base_url", "api")
    if not base_url.endswith("/"):
        raise ConfigError("api.base_url must end with '/'")
    flows = tuple(_dataflow(f, i) for i, f in enumerate(_req(raw, "dataflows", "config")))
    names = [f.name for f in flows]
    if len(set(names)) != len(names):
        raise ConfigError("dataflow names must be unique")
    return Config(
        api=ApiConfig(
            base_url=base_url,
            evidence=_evidence(api, "api"),
            endpoints={k: str(v) for k, v in _req(api, "endpoints", "api").items()},
            structure_format=_str(sq, "format", "api.structure_query"),
            versions_detail=_str(sq, "versions_detail", "api.structure_query"),
            structure_references=_str(sq, "references", "api.structure_query"),
            structure_detail=_str(sq, "detail", "api.structure_query"),
            data_format=_str(dq, "format", "api.data_query"),
            start_param=_str(dq, "start_param", "api.data_query"),
            end_param=_str(dq, "end_param", "api.data_query"),
            forbidden_params=tuple(dq.get("forbidden_params") or []),
            limits=RequestLimits(
                evidence=_evidence(limits, "api.request_limits"),
                timeout_seconds=float(_req(limits, "timeout_seconds", "api.request_limits")),
                max_response_bytes=int(_req(limits, "max_response_bytes", "api.request_limits")),
                gateway_limit_statuses=tuple(
                    int(s) for s in limits.get("gateway_limit_statuses") or []
                ),
                min_slice_periods=int(_req(limits, "min_slice_periods", "api.request_limits")),
            ),
            no_records_marker=_str(api, "no_records_marker", "api"),
            user_agent=_str(api, "user_agent", "api"),
        ),
        csv=csv_cfg,
        schedule=ScheduleConfig(
            evidence=_evidence(schedule, "schedule"),
            timezone=_str(schedule, "timezone", "schedule"),
            poll_from_local=_str(schedule, "poll_from_local", "schedule"),
        ),
        rights=RightsConfig(
            evidence=_evidence(rights, "rights"),
            fields={k: str(v) for k, v in rights.items() if k not in ("evidence", "verified_on")},
        ),
        dataflows=flows,
        taxonomy=tuple(str(t) for t in _req(recon, "taxonomy", "reconciliation")),
        non_deterministic_fields=tuple(
            str(f) for f in _req(regen, "non_deterministic_fields", "regeneration")
        ),
        tracked_metadata_attributes=tracked,
        lineage=lineage,
        sha256=sha256,
    )


def load_config(dataflows_path: Path, lineage_path: Path | None = None) -> Config:
    """Load config/dataflows.yaml and config/lineage.yaml (sibling by default)."""
    data = dataflows_path.read_bytes()
    raw = yaml.safe_load(data)
    if not isinstance(raw, dict):
        raise ConfigError(f"{dataflows_path}: expected a mapping at the top level")
    lineage_file = lineage_path or dataflows_path.with_name("lineage.yaml")
    lineage = load_lineage(lineage_file) if lineage_file.exists() else ()
    digest = hashlib.sha256(data).hexdigest()
    return parse_config(raw, lineage, digest)

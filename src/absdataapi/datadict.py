"""data-dict.yaml for one dataflow: seed it once from the SDMX structure, then check rows.

Prototype (proposed design). Decided 2026-12-09: the dictionary is seeded once per
dataflow (`absdataapi seed`) from a published run's structure response and rows, then
curated by hand and committed under `config/data-dict/`. Runs never regenerate it; they
only check their rows against the committed file, and the check is monitor/report only.

The file follows the tidyverse/data-dict spec 0.1.0 key set (`$version`, `$learn_more`,
`name`, `label`, `description`, `details`, `origin`, `tables[].columns[]` with `type`,
`values`, `range`, `examples`, `units`, `constraints`). That spec rejects unknown keys
(data-dict CLI 0.0.3 error Q-1-18), so ABS provenance goes into `details` text rather than
into extra keys. The seed leaves out everything that differs from pull to pull (retrieval
time, run id, request URLs, row count, a data hash, the observed value range), so the
seeded text does not go stale on the next pull.

The table's `source.parquet` is the typed view (`typedview.py`): exact decimal
`obs_value` and real nulls. The pipeline publishes it next to the string Parquet and a
snapshot copies it as `data.typed.parquet`, the file the official `data-dict
validate-data` reads.

Validation reuses data-dict's check codes for the checks implemented here:
M01 type mismatch, M02 missing column, M03 undocumented column (warning),
D01 nulls in a required column, D02 duplicate primary key, D04 value outside enum.
It reads either Parquet: on the string Parquet an empty string counts as null and numbers
are checked on the strings; on the typed view nulls are real and numbers are decimals.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

from absdataapi.structure import Component, Dsd

SPEC_VERSION = "0.1.0"
LEARN_MORE = "https://data-dict.tidyverse.org/"
TABLE_NAME = "observations"
TYPED_SOURCE = "data.typed.parquet"
# The output contract's base_period_status values (AGENTS.md, Output contract).
BASE_PERIOD_STATUSES = ("verified", "declared_only", "quarantined", "not_stated")
N_EXAMPLES = 5

Row = dict[str, Any]


def _null(value: Any) -> bool:
    return value is None or value == ""


def _examples(values: list[str], n: int = N_EXAMPLES) -> list[str]:
    """data-dict's draft baseline: n evenly spaced values along the sorted unique values."""
    uniq = sorted({v for v in values if not _null(v)})
    if len(uniq) <= n:
        return uniq
    step = (len(uniq) - 1) / (n - 1)
    return [uniq[round(i * step)] for i in range(n)]


def _decimal(value: str) -> Decimal | None:
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _concepts(body: dict[str, Any]) -> dict[str, str]:
    """Concept id -> name from any concept schemes the structure response carries."""
    names: dict[str, str] = {}
    for scheme in body.get("conceptSchemes") or []:
        for concept in scheme.get("concepts") or []:
            names.setdefault(str(concept["id"]), str(concept.get("name", "")))
    return names


def _components(body: dict[str, Any], dsd: Dsd) -> dict[str, dict[str, Any]]:
    """Raw DSD component entries (dimensions, attributes, measures) keyed by id."""
    out: dict[str, dict[str, Any]] = {}
    for d in body.get("dataStructures") or []:
        if (d.get("agencyID"), d.get("id"), str(d.get("version"))) != (
            dsd.agency,
            dsd.id,
            dsd.version,
        ):
            continue
        comps = d.get("dataStructureComponents") or {}
        for group, key in (
            ("dimensionList", "dimensions"),
            ("attributeList", "attributes"),
            ("measureList", "measures"),
        ):
            for c in (comps.get(group) or {}).get(key) or []:
                out[str(c["id"])] = {**c, "_group": key}
    return out


def _codelist_ref(comp: Component) -> str:
    cl = comp.codelist
    return f"{cl.agency}:{cl.id}({cl.version})" if cl else ""


def _coded_column(
    comp: Component, dsd: Dsd, values: list[str], concept: str, kind: str, required: bool
) -> dict[str, Any]:
    col: dict[str, Any] = {"name": comp.id.lower()}
    if concept:
        col["label"] = concept
    codes = (
        dsd.codelists.get((comp.codelist.id, comp.codelist.version), {}) if comp.codelist else {}
    )
    details = f"SDMX {kind} `{comp.id}`, codelist `{_codelist_ref(comp)}`."
    col["description"] = (
        f"Code as delivered ({kind} `{comp.id}`). Join and diff key; labels are derived."
    )
    if codes:
        col["type"] = "enum"
        col["values"] = dict(sorted(codes.items()))
    else:
        details += " The structure response carried no codes for this codelist."
        seen = _examples(values)
        if seen:
            col["type"] = "string"
            col["examples"] = seen
        else:
            col["todo"] = [
                "No codes in the structure response and no value in the seeding run: "
                "set the type when a value is seen."
            ]
    col["details"] = details
    if required:
        col["constraints"] = ["required"]
    return col


def _label_column(comp: Component, dsd: Dsd, values: list[str], required: bool) -> dict[str, Any]:
    col: dict[str, Any] = {
        "name": f"{comp.id.lower()}_label",
        "type": "string",
        "description": (
            f"Verbatim ABS label for `{comp.id.lower()}`, resolved against "
            f"`{_codelist_ref(comp)}` (the DSD-pinned version). Null when "
            f"`{comp.id.lower()}` is absent."
        ),
    }
    seen = _examples(values)
    if seen:
        col["examples"] = seen
    else:
        codes = (
            dsd.codelists.get((comp.codelist.id, comp.codelist.version), {})
            if comp.codelist
            else {}
        )
        labels = _examples(list(codes.values()))
        if labels:
            col["examples"] = labels
            col["details"] = (
                "The seeding run had no value in this column; the examples are labels from "
                "the codelist, not observed values."
            )
        else:
            del col["type"]
            col["todo"] = [
                "No codelist labels and no value in the seeding run: set the type when a "
                "value is seen."
            ]
    if required:
        col["constraints"] = ["required"]
    return col


_PROVENANCE: dict[str, str] = {
    "dataflow_name": "Official dataflow name from the structure response.",
    "base_period_note": "Why base_period_status has its value.",
    "inferred_base_period": "Reference period inferred by a configured check; empty if none.",
    "inferred_base_method": "Method of the inferred-base check; empty if none.",
    "inferred_base_check": "Result of the inferred-base check; empty if none.",
    "vintage": "Source release vintage; `unknown` unless the source states it.",
    "lineage_relation": "Lineage note from config/lineage.yaml; read only to warn and label.",
    "fetched_at_utc": "UTC time the response holding this row was fetched.",
    "raw_record_seq": "Sequence number of the raw response in the run's raw snapshot.",
    "raw_sha256": "sha256 of the raw response body holding this row.",
    "run_id": "Run that produced this row; resolves to its manifest.",
}


def seed(
    structure_body: bytes,
    dsd: Dsd,
    rows: list[Row],
    columns: list[str],
    manifest: dict[str, Any],
    *,
    source_parquet: str = TYPED_SOURCE,
) -> dict[str, Any]:
    """A first data-dict.yaml (as a mapping) for a dataflow, from one published run.

    Run once per dataflow, then curate the file by hand. Nothing in the result depends on
    when the run was fetched; `examples` come from the run's rows.
    """
    body = json.loads(structure_body).get("data") or {}
    concepts = _concepts(body)
    raw_comps = _components(body, dsd)

    def concept_name(cid: str) -> str:
        return concepts.get(cid, "")

    def values_of(name: str) -> list[str]:
        return [str(r.get(name) or "") for r in rows]

    by_name: dict[str, dict[str, Any]] = {}
    flow = manifest.get("dataflow") or {}
    for name, value in (
        ("agency_id", flow.get("agency")),
        ("dataflow_id", flow.get("id")),
        ("dataflow_version", flow.get("version")),
    ):
        by_name[name] = {
            "name": name,
            "type": "enum",
            "values": [str(value)],
            "constraints": ["required"],
            "description": "Pinned identity of the source dataflow (part of series identity).",
        }
    by_name["series_key"] = {
        "name": "series_key",
        "type": "string",
        "constraints": ["primary_key"],
        "description": "Full SDMX series key: dimension codes joined by `.` in DSD order.",
        "details": "Dimensions in order: " + ", ".join(f"`{d.id}`" for d in dsd.dimensions) + ".",
        "examples": _examples(values_of("series_key")),
    }
    for dim in dsd.dimensions:
        name = dim.id.lower()
        col = _coded_column(dim, dsd, values_of(name), concept_name(dim.id), "dimension", True)
        pos = (raw_comps.get(dim.id) or {}).get("position")
        if pos is not None:
            col["details"] += f" Position {pos} in the series key."
        by_name[name] = col
        by_name[f"{name}_label"] = _label_column(dim, dsd, values_of(f"{name}_label"), True)
    by_name["time_period"] = {
        "name": "time_period",
        "type": "string",
        "constraints": ["primary_key"],
        "description": "SDMX TIME_PERIOD as delivered (`YYYY-MM` monthly, `YYYY-Qn` quarterly).",
        "examples": _examples(values_of("time_period")),
    }
    units = sorted({v for v in values_of("unit_measure_label") if v})
    measure = next((c for c in raw_comps.values() if c["_group"] == "measures"), {})
    measure_id = str(measure.get("id", "not stated"))
    text_type = ((measure.get("localRepresentation") or {}).get("format") or {}).get("textType")
    obs: dict[str, Any] = {
        "name": "obs_value",
        "label": concept_name(measure_id) or "Observation value",
        "type": "number(quantity)",
        "description": (
            "Observation value as delivered, never rounded: a decimal string in the "
            "published Parquet, an exact decimal in the typed view. Null (empty in the "
            "published Parquet) when the observation status marks the value missing; never "
            "zero-filled. The range is left open: levels and rates move with each release."
        ),
        "details": (
            f"SDMX measure `{measure_id}`, declared text type `{text_type or 'not stated'}`. "
            "Read with `unit_measure` and `unit_mult`."
        ),
    }
    if len(units) == 1:
        obs["units"] = units[0]
    elif units:
        obs["details"] += " Units differ by series: " + "; ".join(units) + "."
    obs["range"] = [float("-inf"), float("inf")]
    by_name["obs_value"] = obs
    for attr in dsd.attributes:
        name = attr.id.lower()
        raw = raw_comps.get(attr.id) or {}
        usage = raw.get("usage") or raw.get("assignmentStatus") or "not stated"
        if attr.codelist is not None:
            col = _coded_column(
                attr, dsd, values_of(name), concept_name(attr.id), "attribute", False
            )
            col["details"] += f" Usage: {usage}."
            by_name[name] = col
            by_name[f"{name}_label"] = _label_column(attr, dsd, values_of(f"{name}_label"), False)
        else:
            col = {
                "name": name,
                "description": f"Uncoded SDMX attribute `{attr.id}` as delivered. Usage: {usage}.",
            }
            seen = _examples(values_of(name))
            if seen:
                col.update({"type": "string", "examples": seen})
            by_name[name] = col
    by_name["base_period_status"] = {
        "name": "base_period_status",
        "type": "enum",
        "values": list(BASE_PERIOD_STATUSES),
        "constraints": ["required"],
        "description": "Status of the base period the API states (AGENTS.md output contract).",
    }
    for name, text in _PROVENANCE.items():
        if name in by_name:
            continue
        col = {"name": name, "description": text}
        seen = _examples(values_of(name))
        if seen:
            col.update({"type": "string", "examples": seen})
        by_name[name] = col

    ordered = [
        by_name.get(c, {"name": c, "todo": "Column not known to the generator."}) for c in columns
    ]
    structure = manifest.get("structure") or {}
    dsd_ref = f"{dsd.agency}:{dsd.id}({dsd.version})"
    rights = manifest.get("rights_and_attribution") or {}
    details_lines = [
        f"- Source: ABS Data API, dataflow `{flow.get('agency')}:{flow.get('id')}"
        f"({flow.get('version')})`, DSD `{dsd_ref}`.",
        "- Requests, bounds, retrieval times and hashes: each run's manifest. Series keys "
        "and bounds: `config/dataflows.yaml`.",
        "- Codelists: " + ", ".join(f"`{c}`" for c in structure.get("codelists") or []),
        "- Grain: one row per (series_key, time_period).",
        f"- Licence: {rights.get('licence', 'not recorded')}; creator: "
        f"{rights.get('creator', 'not recorded')}.",
    ]
    doc: dict[str, Any] = {
        "$version": SPEC_VERSION,
        "$learn_more": LEARN_MORE,
        "name": f"{flow.get('agency')}-{flow.get('id')}-{flow.get('version')}".lower(),
        "label": manifest.get("dataset_title") or flow.get("official_name") or "",
        "description": flow.get("description") or flow.get("official_name") or "",
        "details": "\n".join(details_lines) + "\n",
        "origin": "src/absdataapi/pipeline.py",
    }
    doc["tables"] = [
        {"name": TABLE_NAME, "source": {"parquet": source_parquet}, "columns": ordered}
    ]
    return doc


class _Dumper(yaml.SafeDumper):
    pass


def _str_presenter(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _str_presenter)


def dump(doc: dict[str, Any]) -> str:
    return yaml.dump(doc, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)


def load(path: Path) -> dict[str, Any]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not doc.get("tables"):
        raise ValueError(f"{path}: not a data-dict.yaml document with tables")
    return doc


def table_columns(doc: dict[str, Any], table: str = TABLE_NAME) -> list[dict[str, Any]]:
    for t in doc.get("tables") or []:
        if t.get("name") == table:
            cols: list[dict[str, Any]] = t.get("columns") or []
            return cols
    raise KeyError(f"table {table!r} not in dictionary")


def primary_key(doc: dict[str, Any], table: str = TABLE_NAME) -> list[str]:
    return [
        str(c["name"])
        for c in table_columns(doc, table)
        if "primary_key" in (c.get("constraints") or [])
    ]


@dataclass(frozen=True)
class Problem:
    code: str
    severity: str  # "error" | "warning"
    column: str
    message: str
    count: int = 1
    samples: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "column": self.column,
            "message": self.message,
            "count": self.count,
            "samples": list(self.samples),
        }

    def line(self) -> str:
        tail = f" e.g. {', '.join(self.samples)}" if self.samples else ""
        return f"{self.severity}[{self.code}] {self.column}: {self.message} ({self.count}){tail}"


def _type_ok(declared: str, value: str) -> bool:
    if declared.startswith("number"):
        return _decimal(value) is not None
    if declared == "boolean":
        return value.lower() in {"true", "false"}
    return True


def validate(
    doc: dict[str, Any], rows: list[Row], columns: list[str], table: str = TABLE_NAME
) -> list[Problem]:
    """Check rows against a dictionary. Monitor/report only: callers record the result
    and never change a run's publication status because of it."""
    problems: list[Problem] = []
    specs = table_columns(doc, table)
    declared = {str(c["name"]): c for c in specs}
    present = set(columns)
    for name in declared:
        if name not in present:
            problems.append(Problem("M02", "error", name, "described in the dictionary, absent"))
    for name in columns:
        if name not in declared:
            problems.append(Problem("M03", "warning", name, "in the data, not in the dictionary"))
    for name, spec in declared.items():
        if name not in present or "type" not in spec:
            continue
        values = [r.get(name) for r in rows]
        kind = str(spec["type"])
        constraints = spec.get("constraints") or []
        bad_type = sorted({str(v) for v in values if not _null(v) and not _type_ok(kind, str(v))})
        if bad_type:
            problems.append(
                Problem(
                    "M01",
                    "error",
                    name,
                    f"values not readable as {kind}",
                    sum(1 for v in values if str(v) in bad_type),
                    tuple(bad_type[:3]),
                )
            )
        if {"required", "primary_key"} & set(constraints):
            nulls = sum(1 for v in values if _null(v))
            if nulls:
                problems.append(Problem("D01", "error", name, "nulls in a required column", nulls))
        if "unique" in constraints:
            dups = [v for v, n in Counter(v for v in values if not _null(v)).items() if n > 1]
            if dups:
                problems.append(
                    Problem(
                        "D02",
                        "error",
                        name,
                        "duplicate values",
                        len(dups),
                        tuple(str(d) for d in dups[:3]),
                    )
                )
        if kind == "enum":
            allowed = {str(v) for v in spec.get("values") or []}
            unknown = Counter(str(v) for v in values if not _null(v) and str(v) not in allowed)
            if unknown:
                problems.append(
                    Problem(
                        "D04",
                        "error",
                        name,
                        "value outside enum (unknown code)",
                        sum(unknown.values()),
                        tuple(sorted(unknown)[:3]),
                    )
                )
    pk = [c for c in primary_key(doc, table) if c in present]
    if pk:
        keys = Counter(
            tuple(str(r.get(c)) for c in pk) for r in rows if not any(_null(r.get(c)) for c in pk)
        )
        dup_keys = [k for k, n in keys.items() if n > 1]
        if dup_keys:
            problems.append(
                Problem(
                    "D02",
                    "error",
                    "+".join(pk),
                    "primary key does not identify rows",
                    len(dup_keys),
                    tuple("/".join(k) for k in dup_keys[:3]),
                )
            )
    return problems


def summary(problems: list[Problem]) -> dict[str, Any]:
    errors = [p for p in problems if p.severity == "error"]
    return {
        "result": "fail" if errors else "pass",
        "errors": len(errors),
        "warnings": len(problems) - len(errors),
        "problems": [p.as_dict() for p in problems],
    }

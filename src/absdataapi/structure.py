"""Structure check before fetch (AGENTS.md invariant 3).

Compares the served version list, the CEASED marker, and the selected version's
DSD and codelist references with the pinned snapshot in config. It also compares
the sha256 of the DSD object and of each referenced codelist object with the pinned
hashes, so a body changed under an unchanged version string quarantines. A newly
available version raises an alert and never switches the request. An
incompatible change to the selected version quarantines ingestion. The
NonProductionDataflow annotation is ignored: it is not a status test.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from absdataapi.config import ComponentPin, PinnedStructure, StructureHashes

_URN = re.compile(r"=(?P<agency>[^:]+):(?P<id>[^()]+)\((?P<version>[^)]+)\)$")


class StructureParseError(ValueError):
    """A structure response could not be read."""


@dataclass(frozen=True)
class CodelistRef:
    agency: str
    id: str
    version: str


@dataclass(frozen=True)
class Component:
    id: str
    codelist: CodelistRef | None


@dataclass(frozen=True)
class VersionStub:
    version: str
    name: str
    description: str


@dataclass(frozen=True)
class Dsd:
    agency: str
    id: str
    version: str
    dataflow_name: str
    dataflow_description: str
    dimensions: tuple[Component, ...]
    attributes: tuple[Component, ...]
    codelists: dict[tuple[str, str], dict[str, str]]

    def dimension_ids(self) -> list[str]:
        return [d.id for d in self.dimensions]


def parse_urn(urn: str) -> CodelistRef:
    match = _URN.search(urn)
    if not match:
        raise StructureParseError(f"cannot parse URN {urn!r}")
    return CodelistRef(match["agency"], match["id"], match["version"])


def _data(body: bytes) -> dict[str, Any]:
    try:
        doc = json.loads(body)
    except json.JSONDecodeError as exc:
        raise StructureParseError(f"structure body is not JSON: {exc}") from exc
    data = doc.get("data") if isinstance(doc, dict) else None
    if not isinstance(data, dict):
        raise StructureParseError("structure body has no data object")
    return data


def parse_versions(body: bytes, agency: str, dataflow_id: str) -> list[VersionStub]:
    flows = _data(body).get("dataflows") or []
    return [
        VersionStub(
            version=str(f["version"]),
            name=str(f.get("name", "")),
            description=str(f.get("description", "")),
        )
        for f in flows
        if f.get("id") == dataflow_id and f.get("agencyID") == agency
    ]


def _component(raw: dict[str, Any]) -> Component:
    enum = (raw.get("localRepresentation") or {}).get("enumeration")
    return Component(id=str(raw["id"]), codelist=parse_urn(enum) if enum else None)


def parse_dsd(body: bytes, agency: str, dataflow_id: str, version: str) -> Dsd:
    data = _data(body)
    flows = [
        f
        for f in data.get("dataflows") or []
        if f.get("id") == dataflow_id
        and f.get("agencyID") == agency
        and str(f.get("version")) == version
    ]
    if len(flows) != 1:
        raise StructureParseError("structure response does not hold exactly the pinned dataflow")
    flow = flows[0]
    structure_ref = parse_urn(str(flow.get("structure", "")))
    dsds = [
        d
        for d in data.get("dataStructures") or []
        if d.get("id") == structure_ref.id
        and str(d.get("version")) == structure_ref.version
        and d.get("agencyID") == structure_ref.agency
    ]
    if len(dsds) != 1:
        raise StructureParseError("structure response does not hold the referenced DSD")
    comps = dsds[0].get("dataStructureComponents") or {}
    dims = sorted(
        (comps.get("dimensionList") or {}).get("dimensions") or [],
        key=lambda d: int(d.get("position", 0)),
    )
    attrs = (comps.get("attributeList") or {}).get("attributes") or []
    codelists: dict[tuple[str, str], dict[str, str]] = {}
    for cl in data.get("codelists") or []:
        codelists[(str(cl["id"]), str(cl["version"]))] = {
            str(c["id"]): str(c.get("name", "")) for c in cl.get("codes") or []
        }
    return Dsd(
        agency=structure_ref.agency,
        id=structure_ref.id,
        version=structure_ref.version,
        dataflow_name=str(flow.get("name", "")),
        dataflow_description=str(flow.get("description", "")),
        dimensions=tuple(_component(d) for d in dims),
        attributes=tuple(_component(a) for a in attrs),
        codelists=codelists,
    )


@dataclass(frozen=True)
class ServedHashes:
    """sha256 of the served DSD objects and codelist objects, keyed by their identity."""

    dsds: dict[tuple[str, str, str], str]
    codelists: dict[tuple[str, str], str]


def _drop_path(doc: Any, path: str) -> None:
    *parents, leaf = path.split(".")
    node = doc
    for part in parents:
        if not isinstance(node, dict) or part not in node:
            return
        node = node[part]
    if isinstance(node, dict):
        node.pop(leaf, None)


def canonical_sha256(obj: Any) -> str:
    """sha256 of sorted-key compact JSON (UTF-8, non-ASCII kept as is)."""
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def object_hashes(body: bytes, volatile_fields: tuple[str, ...]) -> ServedHashes:
    """Per-object hashes of a structure response, after dropping the volatile fields.

    The volatile fields are dotted paths from the message root. Each object in
    data.dataStructures[] and data.codelists[] is hashed as parsed, in canonical form.
    """
    _data(body)  # raises StructureParseError on a malformed body
    doc = json.loads(body)
    for path in volatile_fields:
        _drop_path(doc, path)
    data = doc["data"]
    dsds = {
        (str(d.get("agencyID")), str(d.get("id")), str(d.get("version"))): canonical_sha256(d)
        for d in data.get("dataStructures") or []
    }
    codelists = {
        (str(c.get("id")), str(c.get("version"))): canonical_sha256(c)
        for c in data.get("codelists") or []
    }
    return ServedHashes(dsds=dsds, codelists=codelists)


@dataclass
class HashComparison:
    """Served versus pinned sha256 for the DSD and each referenced codelist."""

    rows: list[dict[str, Any]] = field(default_factory=list)

    @property
    def all_equal(self) -> bool:
        return bool(self.rows) and all(r["equal"] for r in self.rows)

    def as_dict(self) -> dict[str, Any]:
        return {"all_equal": self.all_equal, "objects": self.rows}


def compare_hashes(
    pinned: PinnedStructure, pins: StructureHashes, served: ServedHashes
) -> HashComparison:
    result = HashComparison()
    dsd_key = (pinned.dsd_agency, pinned.dsd_id, pinned.dsd_version)
    got = served.dsds.get(dsd_key)
    result.rows.append(
        {
            "object": f"DSD {dsd_key[0]}:{dsd_key[1]}({dsd_key[2]})",
            "pinned_sha256": pins.dsd_sha256,
            "served_sha256": got,
            "equal": got == pins.dsd_sha256,
        }
    )
    for (cl_id, cl_version), sha in sorted(pins.codelists.items()):
        got = served.codelists.get((cl_id, cl_version))
        result.rows.append(
            {
                "object": f"codelist {cl_id}({cl_version})",
                "pinned_sha256": sha,
                "served_sha256": got,
                "equal": got == sha,
            }
        )
    return result


@dataclass
class StructureCheck:
    alerts: list[str] = field(default_factory=list)
    quarantine: list[str] = field(default_factory=list)
    new_versions: list[str] = field(default_factory=list)
    ceased: bool = False
    content_hashes: HashComparison | None = None

    @property
    def ok(self) -> bool:
        return not self.quarantine

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "alerts": self.alerts,
            "quarantine": self.quarantine,
            "new_versions": self.new_versions,
            "ceased": self.ceased,
            "content_hashes": self.content_hashes.as_dict() if self.content_hashes else None,
        }


def _pin_tuple(pins: tuple[ComponentPin, ...]) -> list[tuple[str, str | None, str | None]]:
    return [(p.id, p.codelist, p.codelist_version) for p in pins]


def _served_tuple(comps: tuple[Component, ...]) -> list[tuple[str, str | None, str | None]]:
    return [
        (c.id, c.codelist.id if c.codelist else None, c.codelist.version if c.codelist else None)
        for c in comps
    ]


def check_structure(
    pinned: PinnedStructure,
    selected_version: str,
    versions: list[VersionStub],
    dsd: Dsd | None,
    served_hashes: ServedHashes | None,
) -> StructureCheck:
    """Compare served structure with the pin. Never changes the selected version."""
    result = StructureCheck()
    served = {v.version: v for v in versions}
    if selected_version not in served:
        result.quarantine.append(
            f"pinned version {selected_version} is not in the served version list"
        )
    new = sorted(set(served) - set(pinned.available_versions))
    if new:
        result.new_versions = new
        result.alerts.append(
            f"new version(s) available: {', '.join(new)}; request stays on {selected_version}"
        )
    gone = sorted(set(pinned.available_versions) - set(served) - {selected_version})
    if gone:
        result.alerts.append(f"previously listed version(s) no longer served: {', '.join(gone)}")
    for v in versions:
        if v.description.startswith(pinned.ceased_marker):
            if v.version == selected_version:
                result.ceased = True
                result.quarantine.append(
                    f"selected version {selected_version} is marked {pinned.ceased_marker}"
                )
            else:
                result.alerts.append(f"version {v.version} is marked {pinned.ceased_marker}")
    if dsd is None:
        result.quarantine.append("selected version DSD could not be read")
        return result
    if (dsd.agency, dsd.id, dsd.version) != (pinned.dsd_agency, pinned.dsd_id, pinned.dsd_version):
        result.quarantine.append(
            f"dataflow now references DSD {dsd.agency}:{dsd.id}({dsd.version}), "
            f"pinned {pinned.dsd_agency}:{pinned.dsd_id}({pinned.dsd_version})"
        )
    if _served_tuple(dsd.dimensions) != _pin_tuple(pinned.dimensions):
        result.quarantine.append(
            "DSD dimensions or their codelist references changed in place: "
            f"served {_served_tuple(dsd.dimensions)}, pinned {_pin_tuple(pinned.dimensions)}"
        )
    if sorted(_served_tuple(dsd.attributes), key=str) != sorted(
        _pin_tuple(pinned.attributes), key=str
    ):
        result.quarantine.append(
            "DSD attributes or their codelist references changed in place: "
            f"served {_served_tuple(dsd.attributes)}, pinned {_pin_tuple(pinned.attributes)}"
        )
    for comp in (*dsd.dimensions, *dsd.attributes):
        if comp.codelist and (comp.codelist.id, comp.codelist.version) not in dsd.codelists:
            result.quarantine.append(
                f"referenced codelist {comp.codelist.id}({comp.codelist.version}) "
                "missing from the structure response"
            )
    if served_hashes is None:
        result.quarantine.append("structure object hashes could not be computed")
        return result
    comparison = compare_hashes(pinned, pinned.content_hashes, served_hashes)
    result.content_hashes = comparison
    for row in comparison.rows:
        if not row["equal"]:
            result.quarantine.append(
                f"{row['object']} body differs from the pinned sha256 under the same version: "
                f"served {row['served_sha256']}, pinned {row['pinned_sha256']}"
            )
    return result

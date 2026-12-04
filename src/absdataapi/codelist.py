"""Codelist resolution keyed by (codelist_id, codelist_version) (AGENTS.md invariant 5).

Labels are derived display text. Codes stay the stored values. An unversioned or
"latest" lookup is rejected.
"""

from __future__ import annotations

from dataclasses import dataclass

from absdataapi.structure import Component, Dsd

_UNVERSIONED = {"", "latest", "*", "+", "~", "all"}


class UnversionedLookupError(ValueError):
    """A codelist lookup did not name an exact version."""


class UnknownCodeError(KeyError):
    """A code is not in the referenced codelist version."""


@dataclass(frozen=True)
class LabelChange:
    codelist_id: str
    codelist_version: str
    code: str
    old_label: str
    new_label: str


class CodelistRegistry:
    def __init__(self) -> None:
        self._lists: dict[tuple[str, str], dict[str, str]] = {}

    @classmethod
    def from_dsd(cls, dsd: Dsd) -> CodelistRegistry:
        reg = cls()
        for (cl_id, version), codes in dsd.codelists.items():
            reg.add(cl_id, version, codes)
        return reg

    def add(self, codelist_id: str, version: str | None, codes: dict[str, str]) -> None:
        self._check(codelist_id, version)
        assert version is not None
        self._lists[(codelist_id, version)] = dict(codes)

    @staticmethod
    def _check(codelist_id: str, version: str | None) -> None:
        if not codelist_id:
            raise UnversionedLookupError("codelist id is required")
        if version is None or version.strip().lower() in _UNVERSIONED:
            raise UnversionedLookupError(
                f"codelist {codelist_id} lookup must name an exact version, got {version!r}"
            )

    def label(self, codelist_id: str, version: str | None, code: str) -> str:
        self._check(codelist_id, version)
        assert version is not None
        try:
            codes = self._lists[(codelist_id, version)]
        except KeyError as exc:
            raise UnknownCodeError(f"codelist {codelist_id}({version}) not loaded") from exc
        if code not in codes:
            raise UnknownCodeError(f"code {code!r} not in {codelist_id}({version})")
        return codes[code]

    def resolve(self, component: Component, code: str) -> str:
        """Label for a code of a DSD component, using the DSD-pinned codelist version."""
        if component.codelist is None:
            raise UnknownCodeError(f"component {component.id} is not coded")
        return self.label(component.codelist.id, component.codelist.version, code)

    def snapshot(self) -> dict[str, dict[str, str]]:
        return {f"{cid}({ver})": dict(codes) for (cid, ver), codes in sorted(self._lists.items())}


def label_changes(
    previous: dict[str, dict[str, str]], current: dict[str, dict[str, str]]
) -> list[LabelChange]:
    """Labels that changed for the same (codelist, version, code). Logged, not a new series."""
    changes: list[LabelChange] = []
    for ref, codes in current.items():
        old = previous.get(ref)
        if old is None:
            continue
        cl_id, _, rest = ref.partition("(")
        version = rest.rstrip(")")
        for code, label in codes.items():
            if code in old and old[code] != label:
                changes.append(LabelChange(cl_id, version, code, old[code], label))
    return changes

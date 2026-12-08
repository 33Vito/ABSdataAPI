"""Diff two pulls (rows by declared key) and two data dictionaries. Prototype (proposed design).

Vocabulary follows hadley/data-diff: `table_key`, `col_add`, `col_drop`, `col_edit`,
`row_add`, `row_drop`, `row_edit` (rows grouped by the set of columns that changed).
Unlike data-diff, the key is always declared (the dictionary's primary key), and there is
no rename, swap, reorder or key-guessing inference: SDMX output columns are fixed by the
DSD, so a column that appears or disappears is reported as such.

Monitor/report only (decided 2026-12-09): a diff never changes a run's publication status
and is not wired into the manifest's alerts. Whether a re-poll changed anything is decided
by the caller from the RevisionStore result and this diff, never from `content_hash`
(see `snapshots.diff_snapshots`).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

Row = dict[str, Any]
MAX_SAMPLES = 8


def _s(value: Any) -> str:
    return "" if value is None else str(value)


@dataclass
class RowEdit:
    columns: tuple[str, ...]
    keys: list[tuple[str, ...]] = field(default_factory=list)
    cells: list[dict[str, tuple[str, str]]] = field(default_factory=list)

    @property
    def changes(self) -> int:
        return sum(len(c) for c in self.cells)


@dataclass
class TableDiff:
    key: list[str]
    col_add: list[str]
    col_drop: list[str]
    col_type_edit: list[tuple[str, str, str]]
    row_add: list[tuple[str, ...]]
    row_drop: list[tuple[str, ...]]
    row_edits: list[RowEdit]
    ignored: list[str]
    old_rows: int
    new_rows: int

    @property
    def unchanged(self) -> bool:
        return not (
            self.col_add
            or self.col_drop
            or self.col_type_edit
            or self.row_add
            or self.row_drop
            or self.row_edits
        )

    def lines(self) -> list[str]:
        out = [f"table_key([{', '.join(self.key)}], basis: declared)"]
        out += [f"col_add({c})" for c in self.col_add]
        out += [f"col_drop({c})" for c in self.col_drop]
        out += [f"col_edit({c}, type: {a} -> {b})" for c, a, b in self.col_type_edit]
        if self.row_add:
            out.append(f"row_add(rows: {len(self.row_add)})")
        if self.row_drop:
            out.append(f"row_drop(rows: {len(self.row_drop)})")
        for e in self.row_edits:
            out.append(
                f"row_edit(rows: {len(e.keys)}, changes: {e.changes}, "
                f"columns: [{', '.join(e.columns)}])"
            )
        return out


def diff_tables(
    old: list[Row],
    new: list[Row],
    old_columns: list[str],
    new_columns: list[str],
    key: list[str],
    *,
    ignore: tuple[str, ...] = (),
    old_types: dict[str, str] | None = None,
    new_types: dict[str, str] | None = None,
) -> TableDiff:
    """Match rows on `key` and report added, dropped and edited rows and columns.

    `ignore` names columns whose values are expected to differ between pulls (run ids,
    fetch times, raw hashes); they are excluded from cell comparison only.
    """
    missing = [k for k in key if k not in old_columns or k not in new_columns]
    if missing:
        raise ValueError(f"key columns missing on one side: {missing}")
    old_set, new_set = set(old_columns), set(new_columns)
    shared = [c for c in new_columns if c in old_set and c not in key and c not in ignore]
    type_edits = [
        (c, (old_types or {})[c], (new_types or {})[c])
        for c in new_columns
        if c in old_set
        and c in (old_types or {})
        and c in (new_types or {})
        and (old_types or {})[c] != (new_types or {})[c]
    ]

    def index(rows: list[Row]) -> dict[tuple[str, ...], Row]:
        out: dict[tuple[str, ...], Row] = {}
        for r in rows:
            k = tuple(_s(r.get(c)) for c in key)
            if k in out:
                raise ValueError(f"duplicate key {k}; validate the pull before diffing")
            out[k] = r
        return out

    o, n = index(old), index(new)
    groups: dict[tuple[str, ...], RowEdit] = {}
    for k in sorted(o.keys() & n.keys()):
        cells = {
            c: (_s(o[k].get(c)), _s(n[k].get(c)))
            for c in shared
            if _s(o[k].get(c)) != _s(n[k].get(c))
        }
        if cells:
            cols = tuple(cells)
            edit = groups.setdefault(cols, RowEdit(cols))
            edit.keys.append(k)
            edit.cells.append(cells)
    return TableDiff(
        key=key,
        col_add=[c for c in new_columns if c not in old_set],
        col_drop=[c for c in old_columns if c not in new_set],
        col_type_edit=type_edits,
        row_add=sorted(n.keys() - o.keys()),
        row_drop=sorted(o.keys() - n.keys()),
        row_edits=sorted(groups.values(), key=lambda e: (-len(e.keys), e.columns)),
        ignored=[c for c in ignore if c in old_set | new_set],
        old_rows=len(old),
        new_rows=len(new),
    )


def _values_map(col: dict[str, Any]) -> dict[str, str]:
    values = col.get("values")
    if isinstance(values, dict):
        return {str(k): str(v) for k, v in values.items()}
    if isinstance(values, list):
        return {str(v): "" for v in values}
    return {}


CONTRACT_KEYS = ("type", "constraints", "units")
DESCRIPTIVE_KEYS = ("label", "description", "details", "range")
DATASET_KEYS = ("name", "label", "description", "details", "version")


@dataclass
class DictDiff:
    dataset: list[tuple[str, Any, Any]]
    col_add: list[str]
    col_drop: list[str]
    contract: list[tuple[str, str, Any, Any]]
    codes_added: dict[str, list[str]]
    codes_removed: dict[str, list[str]]
    codes_relabelled: dict[str, list[tuple[str, str, str]]]
    descriptive: list[tuple[str, str, Any, Any]]

    @property
    def unchanged(self) -> bool:
        return not (
            self.dataset
            or self.col_add
            or self.col_drop
            or self.contract
            or self.codes_added
            or self.codes_removed
            or self.codes_relabelled
            or self.descriptive
        )

    def lines(self) -> list[str]:
        out = [f"dict_edit({k})" for k, _, _ in self.dataset]
        out += [f"dict_col_add({c})" for c in self.col_add]
        out += [f"dict_col_drop({c})" for c in self.col_drop]
        out += [f"dict_col_edit({c}, {k}: {a} -> {b})" for c, k, a, b in self.contract]
        out += [f"codes_add({c}, n: {len(v)})" for c, v in self.codes_added.items()]
        out += [f"codes_drop({c}, n: {len(v)})" for c, v in self.codes_removed.items()]
        out += [f"codes_relabel({c}, n: {len(v)})" for c, v in self.codes_relabelled.items()]
        out += [f"dict_col_doc({c}, {k})" for c, k, _, _ in self.descriptive]
        return out


def diff_dicts(old: dict[str, Any], new: dict[str, Any], table: str = "observations") -> DictDiff:
    """Compare two dictionaries: dataset keys, columns, contract keys, codes, prose."""

    def cols(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
        for t in doc.get("tables") or []:
            if t.get("name") == table:
                return {str(c["name"]): c for c in t.get("columns") or []}
        return {}

    oc, nc = cols(old), cols(new)
    result = DictDiff(
        dataset=[(k, old.get(k), new.get(k)) for k in DATASET_KEYS if old.get(k) != new.get(k)],
        col_add=[c for c in nc if c not in oc],
        col_drop=[c for c in oc if c not in nc],
        contract=[],
        codes_added={},
        codes_removed={},
        codes_relabelled={},
        descriptive=[],
    )
    for name in (c for c in nc if c in oc):
        a, b = oc[name], nc[name]
        for k in CONTRACT_KEYS:
            if a.get(k) != b.get(k):
                result.contract.append((name, k, a.get(k), b.get(k)))
        for k in DESCRIPTIVE_KEYS:
            if a.get(k) != b.get(k):
                result.descriptive.append((name, k, a.get(k), b.get(k)))
        va, vb = _values_map(a), _values_map(b)
        if added := sorted(vb.keys() - va.keys()):
            result.codes_added[name] = added
        if removed := sorted(va.keys() - vb.keys()):
            result.codes_removed[name] = removed
        relabel = [(c, va[c], vb[c]) for c in sorted(va.keys() & vb.keys()) if va[c] != vb[c]]
        if relabel:
            result.codes_relabelled[name] = relabel
    return result


def _delta(old: str, new: str) -> str:
    try:
        return str(Decimal(new) - Decimal(old))
    except InvalidOperation:
        return ""


def _md_cell(value: Any) -> str:
    text = _s(value).replace("|", "\\|").replace("\n", " ")
    return text if len(text) <= 120 else text[:117] + "..."


def render_report(
    title: str,
    table: TableDiff,
    dicts: DictDiff | None,
    *,
    validation: list[str] | None = None,
    context: dict[str, str] | None = None,
    verdict: str | None = None,
) -> str:
    """Readable markdown: summary lines first, then the details of each operation.

    `verdict` is the caller's overall result; without one, "no changes" is shown when
    both diffs are empty.
    """
    out = [f"# {title}", ""]
    if verdict is not None:
        out += [f"Verdict: **{verdict}** (monitor only; publication status is unaffected).", ""]
    for name, text in (context or {}).items():
        out.append(f"- {name}: {text}")
    out += ["", "## Summary", "", "```"]
    out += table.lines() + (dicts.lines() if dicts else [])
    empty = table.unchanged and (dicts is None or dicts.unchanged)
    if verdict == "no changes" or (verdict is None and empty):
        out.append("no changes")
    out += ["```", ""]
    out.append(
        f"Rows: {table.old_rows} -> {table.new_rows}. Columns ignored for value comparison "
        f"(expected to differ per pull): {', '.join(table.ignored) or 'none'}."
    )
    if validation is not None:
        out += ["", "## Check of the new pull against its curated dictionary", ""]
        out += [f"- `{line}`" for line in validation] or ["- no problems"]
    if table.col_add or table.col_drop or table.col_type_edit:
        out += ["", "## Schema changes", ""]
        out += [f"- added column `{c}`" for c in table.col_add]
        out += [f"- dropped column `{c}`" for c in table.col_drop]
        out += [f"- `{c}` type {a} -> {b}" for c, a, b in table.col_type_edit]
    for label, row_keys in (("Added rows", table.row_add), ("Dropped rows", table.row_drop)):
        if row_keys:
            out += ["", f"## {label} ({len(row_keys)})", "", "| " + " | ".join(table.key) + " |"]
            out.append("|" + "---|" * len(table.key))
            out += ["| " + " | ".join(k) + " |" for k in row_keys[:MAX_SAMPLES]]
            if len(row_keys) > MAX_SAMPLES:
                out.append(f"\n... and {len(row_keys) - MAX_SAMPLES} more")
    for edit in table.row_edits:
        out += ["", f"## Changed values: {', '.join(edit.columns)} ({len(edit.keys)} rows)", ""]
        out.append("| " + " | ".join(table.key) + " | column | old | new | delta |")
        out.append("|" + "---|" * (len(table.key) + 4))
        shown = 0
        for k, cells in zip(edit.keys, edit.cells, strict=True):
            for c, (a, b) in cells.items():
                if shown < MAX_SAMPLES:
                    out.append(
                        "| "
                        + " | ".join(k)
                        + f" | {c} | {_md_cell(a)} | {_md_cell(b)} | {_delta(a, b)} |"
                    )
                shown += 1
        if shown > MAX_SAMPLES:
            out.append(f"\n... and {shown - MAX_SAMPLES} more cells")
    if dicts is not None and not dicts.unchanged:
        out += ["", "## Dictionary changes", ""]
        for what, a, b in dicts.dataset:
            if isinstance(a, str) and isinstance(b, str) and ("\n" in a or "\n" in b):
                old_lines, new_lines = a.splitlines(), b.splitlines()
                out.append(f"- dataset `{what}` lines changed:")
                out += [f"  - `-{_md_cell(x)}`" for x in old_lines if x not in new_lines]
                out += [f"  - `+{_md_cell(x)}`" for x in new_lines if x not in old_lines]
            else:
                out.append(f"- dataset `{what}`: `{_md_cell(a)}` -> `{_md_cell(b)}`")
        out += [f"- column added to dictionary: `{c}`" for c in dicts.col_add]
        out += [f"- column removed from dictionary: `{c}`" for c in dicts.col_drop]
        for c, what, a, b in dicts.contract:
            out.append(f"- `{c}` {what}: `{_md_cell(a)}` -> `{_md_cell(b)}`")
        for c, codes in dicts.codes_added.items():
            out.append(f"- `{c}` codes added: {', '.join(codes[:MAX_SAMPLES])}")
        for c, codes in dicts.codes_removed.items():
            out.append(f"- `{c}` codes removed: {', '.join(codes[:MAX_SAMPLES])}")
        for c, triples in dicts.codes_relabelled.items():
            for code, a, b in triples[:MAX_SAMPLES]:
                out.append(f"- `{c}` code `{code}` relabelled: `{a}` -> `{b}`")
        grouped: dict[str, list[str]] = defaultdict(list)
        for c, what, _, _ in dicts.descriptive:
            grouped[c].append(what)
        for c, whats in grouped.items():
            out.append(f"- `{c}` documentation changed: {', '.join(whats)}")
    return "\n".join(out) + "\n"

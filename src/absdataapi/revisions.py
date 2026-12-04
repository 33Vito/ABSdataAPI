"""Append-only revision store (AGENTS.md invariant 7).

Series identity is (agency, dataflow ID, exact version, full series key).
Values are compared only within one identity. A revision is a new row with its
fetch time; earlier rows are never rewritten. Replaying a snapshot adds no rows:
an incoming row is a replay only when its raw sha256 is that of the latest stored
row for its (identity, period). An older snapshot's value reappearing after a later
value is a new revision row. A bulk shift at a near-constant ratio within one
identity raises a `rebase_suspected` alert whose basis is the configured detection
mode; the rows stay ordinary revisions and are never relabelled. Nothing is
spliced across versions or dataflows.

Delivered metadata that can change without a value change (the SDMX attributes config
lists under revision_store.tracked_metadata_attributes) is stored with each row. An
incoming row is unchanged only when its value, status and every tracked attribute equal
the latest stored row; a row whose value and status are equal but whose tracked metadata
differs is written with revision_kind "metadata" and counted apart from value revisions.
Rebase detection looks at value revisions only.

Store schema. The store's header must equal `store_columns(tracked)`. A store written
under another header (for example the pre-metadata schema, which had no metadata
columns) is refused with StoreSchemaError and is never rewritten. The documented
migration is `python -m absdataapi migrate-store`: it renames the file, bytes unchanged,
to a read-only legacy segment `observations.legacy-<n>.csv`, and the next run starts a
new `observations.csv` under the current header. Legacy segments are read with every
tracked attribute their header lacks as absent; absent-versus-present is never by itself
a metadata revision.

Metadata baseline. When the latest stored row for an (identity, period) lacks a tracked
attribute (its key is absent, as in a legacy segment), and an incoming row that is not a
replay has an equal value and status, the incoming row is written once with
revision_kind "metadata_baseline" and counted apart from value and metadata revisions.
It then is the latest row, so later rows are compared on every tracked attribute. A
value or status change on such a period is an ordinary "revision", which also carries
full metadata. Rebase detection ignores metadata and metadata_baseline rows.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

IDENTITY = ("agency_id", "dataflow_id", "dataflow_version", "series_key")
# Columns every store segment must carry, legacy or current.
CORE_COLUMNS = (*IDENTITY, "time_period", "obs_value", "obs_status", "raw_sha256")
LEGACY_GLOB = "observations.legacy-*.csv"
_LEGACY_RE = re.compile(r"^observations\.legacy-(\d+)\.csv$")

Identity = tuple[str, str, str, str]


class StoreSchemaError(RuntimeError):
    """The store file's header is not the current schema; nothing was read or written."""


def metadata_columns(tracked: tuple[str, ...]) -> tuple[str, ...]:
    """Store column names of the tracked SDMX attributes (as in the output rows)."""
    return tuple(a.lower() for a in tracked)


def store_columns(tracked: tuple[str, ...]) -> tuple[str, ...]:
    return (
        *IDENTITY,
        "time_period",
        "obs_value",
        "obs_status",
        *metadata_columns(tracked),
        "fetched_at_utc",
        "raw_sha256",
        "run_id",
        "revision_kind",
    )


def _read_header(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as fh:
        return next(csv.reader(fh), [])


def _legacy_index(path: Path) -> int:
    match = _LEGACY_RE.match(path.name)
    return int(match.group(1)) if match else -1


def legacy_segments(store_dir: Path) -> list[Path]:
    found = [p for p in store_dir.glob(LEGACY_GLOB) if _legacy_index(p) >= 0]
    return sorted(found, key=_legacy_index)


def migrate_store(path: Path, tracked: tuple[str, ...]) -> Path | None:
    """Move a store file written under another header aside as a legacy segment.

    The file is renamed, bytes unchanged; no row is rewritten. Returns the segment path,
    or None when the file is absent or already has the current header.
    """
    if not path.exists() or tuple(_read_header(path)) == store_columns(tracked):
        return None
    header = _read_header(path)
    missing = [c for c in CORE_COLUMNS if c not in header]
    if missing:
        raise StoreSchemaError(f"{path}: cannot migrate, header lacks {missing}")
    taken = [_legacy_index(p) for p in legacy_segments(path.parent)]
    target = path.with_name(f"observations.legacy-{max(taken, default=0) + 1}.csv")
    path.rename(target)
    return target


@dataclass
class IdentityReport:
    identity: Identity
    new: int = 0
    revised: int = 0
    metadata_revised: int = 0
    metadata_baseline: int = 0
    unchanged: int = 0
    replayed: int = 0
    rebase_suspected: bool = False
    rebase_basis: str | None = None
    rebase_ratio: str | None = None
    revised_periods: list[str] = field(default_factory=list)
    metadata_revised_periods: list[str] = field(default_factory=list)
    metadata_baseline_periods: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "identity": dict(zip(IDENTITY, self.identity, strict=True)),
            "new": self.new,
            "revised": self.revised,
            "metadata_revised": self.metadata_revised,
            "metadata_baseline": self.metadata_baseline,
            "unchanged": self.unchanged,
            "replayed": self.replayed,
            "rebase_suspected": self.rebase_suspected,
            "rebase_basis": self.rebase_basis,
            "rebase_ratio": self.rebase_ratio,
            "revised_periods": self.revised_periods,
            "metadata_revised_periods": self.metadata_revised_periods,
            "metadata_baseline_periods": self.metadata_baseline_periods,
        }


def _identity(row: dict[str, str]) -> Identity:
    return (row["agency_id"], row["dataflow_id"], row["dataflow_version"], row["series_key"])


def _dec(value: str) -> Decimal | None:
    try:
        return Decimal(value) if value != "" else None
    except InvalidOperation:
        return None


class RevisionStore:
    def __init__(
        self,
        path: Path,
        rebase_min_share: float,
        rebase_ratio_tolerance: float,
        rebase_detection: str,
        tracked_metadata: tuple[str, ...],
    ) -> None:
        self.path = path
        self.columns = store_columns(tracked_metadata)
        self.metadata = metadata_columns(tracked_metadata)
        self.min_share = rebase_min_share
        self.tolerance = Decimal(str(rebase_ratio_tolerance))
        # The basis recorded on a rebase_suspected alert. Rows are never relabelled.
        self.rebase_detection = rebase_detection

    def check_schema(self) -> None:
        """Raise StoreSchemaError unless the store file is absent or has the current header."""
        if not self.path.exists():
            return
        header = tuple(_read_header(self.path))
        if header != self.columns:
            raise StoreSchemaError(
                f"{self.path} was written under another schema (header {list(header)}; "
                f"expected {list(self.columns)}). The store is append-only and is not "
                "rewritten. Run `python -m absdataapi migrate-store` to keep this file, "
                "bytes unchanged, as a read-only legacy segment and start a new store file."
            )
        for seg in legacy_segments(self.path.parent):
            missing = [c for c in CORE_COLUMNS if c not in _read_header(seg)]
            if missing:
                raise StoreSchemaError(f"{seg}: legacy segment header lacks {missing}")

    def load(self) -> list[dict[str, str]]:
        """Every stored row, legacy segments first, in append order. A legacy row has no
        key for a tracked attribute its segment's header lacks (absent, not empty)."""
        self.check_schema()
        rows: list[dict[str, str]] = []
        for path in [*legacy_segments(self.path.parent), self.path]:
            if path.exists():
                with path.open(newline="", encoding="utf-8") as fh:
                    rows.extend(csv.DictReader(fh))
        return rows

    def _metadata_differs(self, prev: dict[str, str], row: dict[str, str]) -> bool:
        return any(prev[c] != row.get(c, "") for c in self.metadata)

    def _lacks_metadata(self, prev: dict[str, str]) -> bool:
        # A key absent from the stored row (legacy segment), not merely an empty value.
        return any(c not in prev for c in self.metadata)

    def apply(self, incoming: list[dict[str, str]]) -> list[IdentityReport]:
        existing = self.load()
        latest: dict[tuple[Identity, str], dict[str, str]] = {}
        for r in existing:
            latest[(_identity(r), r["time_period"])] = r

        reports: dict[Identity, IdentityReport] = {}
        to_add: dict[Identity, list[dict[str, str]]] = {}
        prior_counts: dict[Identity, int] = {}
        for ident, _period in latest:
            prior_counts[ident] = prior_counts.get(ident, 0) + 1

        for row in incoming:
            ident = _identity(row)
            rep = reports.setdefault(ident, IdentityReport(ident))
            prev = latest.get((ident, row["time_period"]))
            if prev is not None and prev["raw_sha256"] == row["raw_sha256"]:
                # Only the latest row's snapshot counts as a replay. An older hash
                # reappearing after a later value falls through to a revision row.
                rep.replayed += 1
                continue
            out = {c: row.get(c, "") for c in self.columns}
            same_value = (
                prev is not None
                and prev["obs_value"] == row["obs_value"]
                and prev["obs_status"] == row["obs_status"]
            )
            if prev is None:
                out["revision_kind"] = "new"
                rep.new += 1
            elif same_value and prev is not None and self._lacks_metadata(prev):
                out["revision_kind"] = "metadata_baseline"
                rep.metadata_baseline += 1
                rep.metadata_baseline_periods.append(row["time_period"])
            elif same_value and not self._metadata_differs(prev, row):
                rep.unchanged += 1
                continue
            elif same_value:
                out["revision_kind"] = "metadata"
                rep.metadata_revised += 1
                rep.metadata_revised_periods.append(row["time_period"])
            else:
                out["revision_kind"] = "revision"
                out["_previous"] = prev["obs_value"]
                rep.revised += 1
                rep.revised_periods.append(row["time_period"])
            to_add.setdefault(ident, []).append(out)

        for ident, rows in to_add.items():
            rep = reports[ident]
            # Value revisions only: metadata and metadata_baseline rows never feed rebase
            # detection.
            revised = [r for r in rows if r["revision_kind"] == "revision"]
            prior = prior_counts.get(ident, 0)
            if prior and len(revised) >= 2 and len(revised) / prior > self.min_share:
                ratios: list[Decimal] = []
                for r in revised:
                    old, new = _dec(r["_previous"]), _dec(r["obs_value"])
                    if old is None or old == 0 or new is None:
                        ratios = []
                        break
                    ratios.append(new / old)
                if ratios:
                    mean = sum(ratios, Decimal(0)) / len(ratios)
                    if mean != 0 and (max(ratios) - min(ratios)) / abs(mean) <= self.tolerance:
                        rep.rebase_suspected = True
                        rep.rebase_basis = self.rebase_detection
                        rep.rebase_ratio = f"{mean:.6f}"

        added = [r for rows in to_add.values() for r in rows]
        if added:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_header = not self.path.exists()
            with self.path.open("a", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=self.columns, extrasaction="ignore")
                if write_header:
                    writer.writeheader()
                writer.writerows(added)
        return list(reports.values())

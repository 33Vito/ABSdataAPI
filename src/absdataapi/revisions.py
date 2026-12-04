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
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

IDENTITY = ("agency_id", "dataflow_id", "dataflow_version", "series_key")
COLUMNS = (
    *IDENTITY,
    "time_period",
    "obs_value",
    "obs_status",
    "fetched_at_utc",
    "raw_sha256",
    "run_id",
    "revision_kind",
)

Identity = tuple[str, str, str, str]


@dataclass
class IdentityReport:
    identity: Identity
    new: int = 0
    revised: int = 0
    unchanged: int = 0
    replayed: int = 0
    rebase_suspected: bool = False
    rebase_basis: str | None = None
    rebase_ratio: str | None = None
    revised_periods: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "identity": dict(zip(IDENTITY, self.identity, strict=True)),
            "new": self.new,
            "revised": self.revised,
            "unchanged": self.unchanged,
            "replayed": self.replayed,
            "rebase_suspected": self.rebase_suspected,
            "rebase_basis": self.rebase_basis,
            "rebase_ratio": self.rebase_ratio,
            "revised_periods": self.revised_periods,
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
    ) -> None:
        self.path = path
        self.min_share = rebase_min_share
        self.tolerance = Decimal(str(rebase_ratio_tolerance))
        # The basis recorded on a rebase_suspected alert. Rows are never relabelled.
        self.rebase_detection = rebase_detection

    def load(self) -> list[dict[str, str]]:
        if not self.path.exists():
            return []
        with self.path.open(newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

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
            out = {c: row.get(c, "") for c in COLUMNS}
            if prev is None:
                out["revision_kind"] = "new"
                rep.new += 1
            elif prev["obs_value"] == row["obs_value"] and prev["obs_status"] == row["obs_status"]:
                rep.unchanged += 1
                continue
            else:
                out["revision_kind"] = "revision"
                out["_previous"] = prev["obs_value"]
                rep.revised += 1
                rep.revised_periods.append(row["time_period"])
            to_add.setdefault(ident, []).append(out)

        for ident, rows in to_add.items():
            rep = reports[ident]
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
                writer = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
                if write_header:
                    writer.writeheader()
                writer.writerows(added)
        return list(reports.values())

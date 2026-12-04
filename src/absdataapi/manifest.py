"""Run manifest: the provenance record that travels with each output stem."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from absdataapi.config import Config, DataflowConfig
from absdataapi.fetch import RawSnapshot


def code_commit(repo: Path) -> dict[str, Any]:
    """The producing code commit, and whether the working tree had uncommitted changes."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return {"sha": "unknown", "dirty": None}
    return {"sha": sha, "dirty": bool(dirty)}


def dataset_title(flow: DataflowConfig, official_name: str) -> str:
    return f"{official_name} [{flow.agency}:{flow.id}({flow.version})], {flow.scope}"


def rights_record(
    config: Config, flow: DataflowConfig, official_name: str, access_dates: list[str]
) -> dict[str, Any]:
    """Rights and attribution fields from config (evidence: abs-data-licence.md)."""
    fields = config.rights.fields
    return {
        "evidence": config.rights.evidence.locator,
        "evidence_checked_on": config.rights.evidence.verified_on.isoformat(),
        "creator": fields.get("creator", ""),
        "source_title": official_name,
        "source_dataflow": f"{flow.agency}:{flow.id}({flow.version})",
        "source_url": config.api.base_url,
        "access_dates_utc": sorted(set(access_dates)),
        "reference_period": "see bounds per series",
        "licence": fields.get("licence", ""),
        "licence_url": fields.get("licence_url", ""),
        "licence_scope_note": fields.get("licence_scope_note", ""),
        "terms_url": fields.get("terms_url", ""),
        "citation_guide_url": fields.get("citation_guide_url", ""),
        "modification_notice": fields.get("modification_notice", ""),
        "supplied_notices": "none supplied in the API response",
        "product_rights_checked": False,
    }


def raw_records(snapshot: RawSnapshot) -> list[dict[str, Any]]:
    return [
        {
            "seq": r.seq,
            "kind": r.kind,
            "url": r.url,
            "fetched_at_utc": r.fetched_at_utc,
            "outcome": r.outcome,
            "http_status": r.http_status,
            "content_type": r.content_type,
            "bytes": r.bytes,
            "sha256": r.sha256,
            "raw_path": str(snapshot.root / r.file) if r.file else None,
            "series_key": r.series_key,
            "start_period": r.start_period,
            "end_period": r.end_period,
            "detail": r.detail,
        }
        for r in snapshot.records
    ]


def write_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

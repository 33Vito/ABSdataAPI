"""Command line: `python -m absdataapi run|regenerate|migrate-store|seed|snapshot|validate|diff`.

`regenerate` rebuilds a pipeline run from its raw snapshot (offline). It has nothing to do
with the data dictionary, which is seeded once (`seed`) and then curated by hand.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from absdataapi import datadict
from absdataapi.config import Config, load_config
from absdataapi.fetch import HttpxTransport, RawSnapshot
from absdataapi.pipeline import PUBLISHED, regenerate, run_live
from absdataapi.revisions import StoreSchemaError, migrate_store
from absdataapi.snapshots import (
    curated_dict_path,
    diff_snapshots,
    load_manifest,
    per_pull_columns,
    read_parquet,
    snapshot_run,
)
from absdataapi.structure import parse_dsd

EXIT = {PUBLISHED: 0, "unresolved": 3, "quarantined": 2}
_DICT_HELP = "curated data-dict.yaml (default: CONFIG_DIR/data-dict/DATAFLOW.yaml)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="absdataapi")
    parser.add_argument("--config", type=Path, default=Path("config/dataflows.yaml"))
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--repo", type=Path, default=Path("."))
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="live bounded run for one configured dataflow")
    run.add_argument("--dataflow", required=True, help="dataflow entry name in config")
    run.add_argument(
        "--snapshot",
        action="store_true",
        help="prototype: after a published run, store a snapshot, check it against the "
        "curated data-dict and diff it with the previous snapshot (report only; the exit "
        "code is the run's)",
    )
    run.add_argument("--data-dir", type=Path, default=None, help="snapshot dir")
    run.add_argument("--dict", type=Path, default=None, dest="dict_path", help=_DICT_HELP)
    regen = sub.add_parser("regenerate", help="rebuild a run from its raw snapshot, no network")
    regen.add_argument("--dataflow", required=True)
    regen.add_argument("--run-id", required=True)
    sub.add_parser(
        "migrate-store",
        help="move a revision store written under another header aside, bytes unchanged, "
        "as a read-only legacy segment",
    )
    seed = sub.add_parser(
        "seed",
        help="prototype: write the first data-dict.yaml for a dataflow from a published run "
        "(once; curate it by hand afterwards)",
    )
    seed.add_argument("--dataflow", required=True)
    seed.add_argument("--run-id", required=True, help="published run to seed from")
    seed.add_argument("--dict", type=Path, default=None, dest="dict_path", help=_DICT_HELP)
    seed.add_argument("--force", action="store_true", help="overwrite an existing dict")
    snap = sub.add_parser(
        "snapshot", help="prototype: snapshot a published run and check it (report only)"
    )
    snap.add_argument("--dataflow", required=True)
    snap.add_argument("--run-id", required=True)
    snap.add_argument("--data-dir", type=Path, default=None, help="default: OUTPUTS/snapshots")
    snap.add_argument("--dict", type=Path, default=None, dest="dict_path", help=_DICT_HELP)
    val = sub.add_parser("validate", help="prototype: validate a Parquet file against a dict")
    val.add_argument("--dict", type=Path, required=True, dest="dict_path")
    val.add_argument("--data", type=Path, required=True)
    dif = sub.add_parser("diff", help="prototype: diff two snapshot directories")
    dif.add_argument("old", type=Path)
    dif.add_argument("new", type=Path)
    dif.add_argument("--report", type=Path, default=None, help="write the markdown report here")
    args = parser.parse_args(argv)

    if args.command == "validate":
        columns, rows, _types = read_parquet(args.data)
        problems = datadict.validate(datadict.load(args.dict_path), rows, columns)
        for p in problems:
            print(p.line())
        verdict = datadict.summary(problems)
        print(
            f"result={verdict['result']} errors={verdict['errors']} warnings={verdict['warnings']}"
        )
        return 0 if verdict["result"] == "pass" else 6
    config = load_config(args.config)
    if args.command == "diff":
        return _diff(config, args.old, args.new, args.report)
    if args.command == "seed":
        return _seed(config, args, args.dict_path or curated_dict_path(args.config, args.dataflow))
    if args.command == "snapshot":
        _snapshot(config, args, args.run_id)
        return 0
    if args.command == "migrate-store":
        store_file = args.outputs / "store" / "observations.csv"
        try:
            moved = migrate_store(store_file, config.tracked_metadata_attributes)
        except StoreSchemaError as exc:
            print(f"store schema error: {exc}", file=sys.stderr)
            return 5
        print(f"migrated={moved is not None} legacy_segment={moved}")
        return 0
    if args.command == "run":
        try:
            result = run_live(
                config,
                args.dataflow,
                args.outputs,
                HttpxTransport(config.api.user_agent),
                args.repo,
            )
        except StoreSchemaError as exc:
            print(f"store schema error: {exc}", file=sys.stderr)
            return 5
        print(f"run_id={result.run_id} status={result.status}")
        print(f"manifest={result.manifest_path}")
        print(f"content_hash={result.content_hash}")
        if result.status == PUBLISHED:
            _print_typed(result.manifest)
        if args.snapshot and result.status == PUBLISHED:
            # Monitor/report only: nothing the snapshot, check or diff finds changes the
            # run's status or exit code.
            try:
                _snapshot(config, args, result.run_id)
            except Exception as exc:  # noqa: BLE001 - reported, never fatal to the run
                print(f"snapshot_error={type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT.get(result.status, 1)

    rebuilt = regenerate(config, args.dataflow, args.outputs, args.run_id, args.repo)
    result = rebuilt.result
    print(f"regen_run_id={result.run_id} status={result.status} network=disabled")
    print(f"manifest={result.manifest_path}")
    print(f"live_manifest_found={rebuilt.live_manifest_found}")
    print(f"live_content_hash={rebuilt.live_content_hash}")
    print(f"regen_content_hash={result.content_hash}")
    print(f"hashes_equal={rebuilt.content_hash_equal}")
    print(f"live_index_sha256={rebuilt.live_index_sha256}")
    print(f"regen_index_sha256={rebuilt.regen_index_sha256}")
    if result.status == PUBLISHED:
        _print_typed(result.manifest)
    print(f"live_typed_sha256={rebuilt.live_typed_sha256}")
    print(f"regen_typed_sha256={rebuilt.regen_typed_sha256}")
    print(
        f"typed_view_equal={rebuilt.typed_view_equal} "
        "(tables without the non-deterministic fields; None: the live run predates the typed view)"
    )
    print(f"live_config_sha256={rebuilt.live_config_sha256}")
    print(f"regen_config_sha256={rebuilt.regen_config_sha256}")
    print(
        f"index_sha256_equal={rebuilt.index_sha256_equal} "
        f"config_sha256_equal={rebuilt.config_sha256_equal}"
    )
    mismatched = [
        name
        for name, ok in (
            ("index_sha256", rebuilt.index_sha256_equal),
            ("config_sha256", rebuilt.config_sha256_equal),
            ("content_hash", rebuilt.content_hash_equal),
            ("typed_view", rebuilt.typed_view_equal is not False),
        )
        if not ok
    ]
    if mismatched:
        print(f"regeneration mismatch: {', '.join(mismatched)}", file=sys.stderr)
        return 4
    return 0


def _print_typed(manifest: dict[str, Any]) -> None:
    outputs = manifest.get("outputs") or {}
    typed = outputs.get("typed_view") or {}
    published = (outputs.get("files") or {}).get("typed_parquet")
    if published:
        print(f"typed_view={published['path']} sha256={published['sha256']}")
    else:
        print(f"typed_view={typed.get('status')} error={typed.get('error')}")


def _seed(config: Config, args: argparse.Namespace, dest: Path) -> int:
    if dest.exists() and not args.force:
        print(f"seed refused: {dest} exists (it is curated; use --force to overwrite)")
        return 7
    flow = config.dataflow(args.dataflow)
    manifest = load_manifest(config, args.dataflow, args.outputs, args.run_id)
    manifest.pop("_path")
    if manifest.get("status") != PUBLISHED:
        print(f"seed refused: run {args.run_id} is {manifest.get('status')}", file=sys.stderr)
        return 7
    raw = RawSnapshot.open(args.outputs / "raw" / args.run_id)
    structure = [r for r in raw.records if r.kind == "structure" and r.http_status == 200]
    if not structure:
        print(f"seed refused: run {args.run_id} has no structure response", file=sys.stderr)
        return 7
    body = raw.body(structure[-1])
    dsd = parse_dsd(body, flow.agency, flow.id, flow.version)
    columns, rows, _ = read_parquet(Path(manifest["outputs"]["files"]["parquet"]["path"]))
    doc = datadict.seed(body, dsd, rows, columns, manifest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(datadict.dump(doc), encoding="utf-8")
    print(f"seeded={dest} from_run={args.run_id} columns={len(columns)}")
    print("next: curate the file by hand and commit it; runs only check against it")
    return 0


def _snapshot(config: Config, args: argparse.Namespace, run_id: str) -> None:
    dict_path = args.dict_path or curated_dict_path(args.config, args.dataflow)
    data_dir = args.data_dir or args.outputs / "snapshots"
    snap = snapshot_run(config, args.dataflow, args.outputs, run_id, data_dir, dict_path)
    check = snap.meta["check"]
    print(f"snapshot={snap.path}")
    print(f"dict={snap.meta['dict']['curated_path']} dict_sha256={snap.meta['dict'].get('sha256')}")
    typed = snap.meta["typed_view"]
    print(
        f"snapshot_typed_view={typed.get('file') or 'not written: ' + str(typed.get('error'))}"
        f" source={typed.get('source')}"
    )
    if check["result"] == "skipped":
        print("check=skipped (no curated dict; run `seed` once, then curate it)")
    else:
        print(
            f"check={check['result']} file={check['checked_file']} errors={check['errors']} "
            f"warnings={check['warnings']} (report only)"
        )
        for p in check["problems"]:
            print(f"> check: {p['severity']}[{p['code']}] {p['column']}: {p['message']}")
    if snap.previous is None:
        print("previous_snapshot=none")
        return
    print(f"previous_snapshot={snap.previous}")
    _diff(config, snap.previous, snap.path, snap.path / "diff-from-previous.md")


def _diff(config: Config, old: Path, new: Path, report: Path | None) -> int:
    result = diff_snapshots(old, new, per_pull_columns(config))
    for line in result.table.lines() + result.dicts.lines():
        print(f"> {line}")
    store = result.revision_store
    print(
        f"revision_store_added={store.get('added')} replayed={store.get('replayed')} "
        f"unchanged={store.get('unchanged')}"
    )
    print(f"diff_verdict={result.verdict}")
    if report is not None:
        report.write_text(result.report, encoding="utf-8")
        print(f"report={report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Command line: `python -m absdataapi run|regenerate|migrate-store`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from absdataapi.config import load_config
from absdataapi.fetch import HttpxTransport
from absdataapi.pipeline import PUBLISHED, regenerate, run_live
from absdataapi.revisions import StoreSchemaError, migrate_store

EXIT = {PUBLISHED: 0, "unresolved": 3, "quarantined": 2}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="absdataapi")
    parser.add_argument("--config", type=Path, default=Path("config/dataflows.yaml"))
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--repo", type=Path, default=Path("."))
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="live bounded run for one configured dataflow")
    run.add_argument("--dataflow", required=True, help="dataflow entry name in config")
    regen = sub.add_parser("regenerate", help="rebuild a run from its raw snapshot, no network")
    regen.add_argument("--dataflow", required=True)
    regen.add_argument("--run-id", required=True)
    sub.add_parser(
        "migrate-store",
        help="move a revision store written under another header aside, bytes unchanged, "
        "as a read-only legacy segment",
    )
    args = parser.parse_args(argv)

    config = load_config(args.config)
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
        )
        if not ok
    ]
    if mismatched:
        print(f"regeneration mismatch: {', '.join(mismatched)}", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())

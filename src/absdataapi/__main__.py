"""Command line: `python -m absdataapi run|regenerate`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from absdataapi.config import load_config
from absdataapi.fetch import HttpxTransport
from absdataapi.pipeline import PUBLISHED, regenerate, run_live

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
    args = parser.parse_args(argv)

    config = load_config(args.config)
    if args.command == "run":
        result = run_live(
            config, args.dataflow, args.outputs, HttpxTransport(config.api.user_agent), args.repo
        )
        print(f"run_id={result.run_id} status={result.status}")
        print(f"manifest={result.manifest_path}")
        print(f"content_hash={result.content_hash}")
        return EXIT.get(result.status, 1)

    result, original = regenerate(config, args.dataflow, args.outputs, args.run_id, args.repo)
    print(f"regen_run_id={result.run_id} status={result.status} network=disabled")
    print(f"manifest={result.manifest_path}")
    print(f"live_content_hash={original}")
    print(f"regen_content_hash={result.content_hash}")
    match = original is not None and original == result.content_hash
    print(f"hashes_equal={match}")
    return 0 if match else 4


if __name__ == "__main__":
    sys.exit(main())

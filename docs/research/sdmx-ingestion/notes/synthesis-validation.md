# Synthesis integration and retained-evidence checks

Authoring metadata: Research Bot, 2026-12-11 Australia/Adelaide; initial coordinator checks ran on 2026-12-10 UTC and final frozen-snapshot coordinator checks ran on 2026-12-11 Australia/Adelaide. These are integration/prototype checks, not an independent review PASS or economic reconciliation.

## Scope and input snapshots

Frozen main: `9cf75cfd5a9960397a664d493c526f265d3dc522`.

| Lane | Integrated source commit | Study files |
| --- | --- | --- |
| Python | `316989f07b6fdb03c3b805f8c56680b23aea95d9` | 6 |
| JavaScript, including replay correction | `388ecc8ad09a0a49802049e2babacced783b2f6d` | 7 |
| Power Query, including free-local-runtime experiment | `4b878491a4d54b1599225b5eac353bc17bd50698` | 14 |

Python and JavaScript were integrated in ordinary local non-fast-forward merges, ending at `60d9d9cdad1ee3b2d4e374e26143cd11b5c0b5b4`. Power Query was integrated in ordinary local non-fast-forward merges (`266d227` and `211754b`), preserving `4b878491a4d54b1599225b5eac353bc17bd50698` as its second parent. No history replacement/graft, main integration or prototype content edit was used. Python's rename changed no captured file bytes.

Command: compare every lane's `git diff --name-only BASE SOURCE` path, `git show SOURCE:path` bytes and the integrated worktree file's SHA-256. Result: **27/27 byte matches** (Python 6, JavaScript 7, Power Query 14). Full path/source/hash inventory: `coordinator/integrated-files.json` under the retained root below. The setup worker also compared every other tracked path to frozen main, including README, governance, branch-map and absent production paths; no differences were reported.

## Retention

Retained local root, outside Git and the OS temporary directories:

```text
/Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/
```

| Inventory | Copy result | Bound source |
| --- | --- | --- |
| `python-retention.json` | 392 regular files matched; venv and bytecode excluded, `python-runtime-freeze.txt` retained separately | `/tmp/abs-sdmx-python-study` |
| `javascript-retention.json` | 470 regular files matched | `/private/tmp/abs-sdmx-javascript-20261211` |
| `powerquery-retention.json` | 506 regular files matched | `/tmp/absdataapi-powerquery-20261211` |
| `powerquery-runtime-retention.json` | 61 regular files matched (`evidence/`, `record-command.py`, `arithmetic.pq`, `engine-study.mez`, `sdktools-2.160.2-docs/`); ~3.8 GiB disposable `downloads/`, `dotnet-10/`, `sdktools-*`, `wine-*` trees excluded and pinned in `runtime-pins.json` | `/tmp/absdataapi-powerquery-runtime-20261211` |

Each inventory records relative filenames, bytes, SHA-256, source/destination and lane commit. Neither raw bytes nor these inventories are committed as datasets. Local retention is not an implemented production archival/backup policy. Original temporary evidence was left intact.

Key evidence identifiers and raw hashes are in the [Python live record](python.md#final-sdmx1-run), [JavaScript live record](javascript.md#final-abs-library-probe-and-retained-evidence) and [quarterly HTTP record](powerquery.md#bounded-http-request-evidence-and-offline-replay).

## Coordinator replay after integration and relocation

The integrated workspace was `/Users/yanjunliu/orca/workspaces/ABSdataAPI/sdmx-ingestion-synthesis`. Python and Power Query HTTP replays ran on fresh copies of their retained run directories under `coordinator/python-replay/sdmx-validated` and `coordinator/powerquery-replay/run-20261210t2311z` so that in-place writes (`probe.py` and `http_replay.py --replay`, which rewrites `http-result.json`'s `normalized_path` in its target directory) leave the retained evidence trees unchanged. An earlier coordinator run of `http_replay.py --replay` against `powerquery-7203703/run-20261210t2311z` rewrote `http-result.json` (`normalized_path` only); that file was restored from the untouched original at `/private/tmp/absdataapi-powerquery-20261211/run-20261210t2311z/http-result.json` (`742d529fa7f42a914a3a1ebfee71755c0b5b4574488a5ac750f849dd003c1ab0`), all four retention inventories were re-verified with zero mismatches (392/392, 470/470, 506/506, 61/61), and the replay was re-run on the fresh `coordinator/powerquery-replay/run-20261210t2311z` copy. The original installed Python environment was used for Python replay; future recreation uses the committed dependency pins and recorded Python version.

```sh
/tmp/abs-sdmx-python-study/venv/bin/python docs/research/sdmx-ingestion/prototypes/python/probe.py --library sdmx --evidence-dir /Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/coordinator/python-replay/sdmx-validated

STUDY_RUNTIME=/Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/javascript-958d286/runtime-reproduction node docs/research/sdmx-ingestion/prototypes/javascript/study.cjs --replay /Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/javascript-958d286/live-03

python3 docs/research/sdmx-ingestion/prototypes/powerquery/http_replay.py --replay /Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/coordinator/powerquery-replay/run-20261210t2311z
```

All three exited **0**. Full argv/exit results are `coordinator/replay-results.json`; stdout/stderr are `coordinator/python-replay.log`, `coordinator/javascript-replay.log` and `coordinator/powerquery-http-replay.log`.

- Python: 3 selected populated observations; normalized SHA-256 `9995caece182122472b2f85daf068f862f94461976c1e33324d9f9b3de76501d`, equal to its captured live output.
- JavaScript: 3 selected populated observations; normalized SHA-256 `9b1802f9d681fa3e65bd66558c55b8fa72954d856a605bc8a4cfde240f14b4da`, equal to its captured live output. The corrected runner resolved the supplied retained snapshots instead of the original absolute temporary paths.
- Power Query HTTP baseline (Python-only, not M execution): 2 selected populated observations; normalized SHA-256 `a9e7cded0cf65db74c3a13f429e0b864d8fc0b5adf8715cad4b19321a792902b`, `replay_matches_previous: true`, run on the fresh `coordinator/powerquery-replay/run-20261210t2311z` copy with `powerquery-7203703/` intact at 506/506.

The JavaScript lane separately reproduced the original relocation failure, then recorded restricted-filesystem replay permitting only the study, retained runtime and retained snapshots. Its twenty checks include absent original paths, immutable manifest bytes, no fallback, wrong/swapped content and symlink/path escapes. `javascript-relocation-fix/permission-replay.log`, `self-check.log`, `retained-before.json` and `retained-after.json` record the result and **470 unchanged regular files**. The original manifest hash remains `c8d8395020d4b3f0789e0d6026e93ae88c9e4960c5b75a34ead12182ad583341`.

No new live ABS request was made by these coordinator checks. They verify integrated paths and retained evidence, not additional provider behavior. In the integrated workspace after merging `4b878491a4d54b1599225b5eac353bc17bd50698`, the coordinator also verified all five Power Query `.pq` files parse (`abs-cpi.pq`, `engine-study.pq`, `engine-synthetic.pq`, `normalize.pq`, `study-config.pq`), the 8 **Python-only** synthetic checks pass, the Power Query HTTP baseline replay matches (`a9e7cded0cf65db74c3a13f429e0b864d8fc0b5adf8715cad4b19321a792902b`), and `build-engine-study.py` deterministically reproduces `engine-study.mez` (`f5c08149afb1b867134712c3e4b9e92b4f54951f2347cc6b66be01e78ca1888b`). No M evaluation or SIS-CC connector execution succeeded in the Wine/Rosetta experiment (`Couldn't impersonate token.`).

## Cross-format sample comparison

Command: load the two retained monthly normalized outputs, key rows by `(agency_id, dataflow_id, dataflow_version, series_key, time_period)`, and compare numeric observation representations with decimal conversion. Result: **3 identities matched; 3 values matched** for `ABS,CPI,2.0.0`, `1.10001.10.50.M`, 2025-09 to 2025-11. Evidence: `coordinator/sample-comparison.json` plus the two referenced immutable run manifests.

This test does not compare lexical numeric precision, source-vintage equivalence, all metadata, other observations, independent economic meaning or published ABS/RBA tables. The experiments' different normalization hashes are not asserted to match each other. Missing/status/unit and failure checks are separate synthetic lane checks; their counts have different definitions and are not summed.

## Documentation and protected paths

The coordinator's scoped Markdown link/heading check across all study Markdown files (including `prototypes/powerquery/runtime-setup.md`) reported `Study Markdown local links/anchors: 62 checked; 0 unresolved`. `git diff --check` returned exit 0. `git diff --exit-code 9cf75cfd5a9960397a664d493c526f265d3dc522 -- README.md AGENTS.md CLAUDE.md docs/branch-map.html scripts/build_branch_map.py src config tests pyproject.toml` returned exit 0 with no output. This frozen snapshot is prepared for independent Coding Bot and Critic Bot reviews; these checks are scoped to this study and its protected baseline paths, not a repository-wide test suite, a self-review PASS or production approval.

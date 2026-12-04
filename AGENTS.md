# ABSdataAPI: agent instructions (v0.1, 2026-12-04)

This file says how any agent works in this repo. It holds rules and pointers only, and no API values: no host, dataflow ID, version, clock time, size, rate or timeout. Those live in the files listed under [Read first](#read-first).

## Product

A proof of concept that ingests Australian Bureau of Statistics (ABS) data for Reserve Bank of Australia (RBA) economists. It makes bounded pulls from the ABS Data API, resolves codes to official labels, and writes CSV/Parquet with provenance. Status and scope are in [README](README.md). The output is good when every row traces to a pinned dataflow version and series key, and reconciles with the published ABS and RBA tables or carries a classified reason why not. Version changes, rebases, gaps and metadata defects are reported, not hidden.

## Read first

Read [README](README.md) before you create, move or rename any file. It owns layout, naming and the evidence labels. Then read the file that owns the topic you are working on:

| When your task touches | Read first (the owner of those facts) |
| :--- | :--- |
| Endpoints, query parameters, gateway limits, verified dataflows and versions | [abs-api-research.md](docs/research/abs-api-research.md) §5 and §8 |
| Release timing and the polling window | [abs-api-research.md](docs/research/abs-api-research.md#6-release-schedule--timing) §6; summary in [README Evidence rules](README.md#evidence-rules) |
| Dataflow versions, codelists, reference bases, ceased or frozen series, lineage | [abs-series-continuity.md](docs/research/abs-series-continuity.md#5-what-phase-1-should-do) §5 |
| Parity with ABS workbooks and RBA tables, rounding, missing-value rows, canaries | [published-table-reconciliation.md](docs/research/published-table-reconciliation.md#6-decision-taxonomy-justified-transformations-vs-comparability-problems) §6 and §8 |
| Why the pipeline makes a bounded, auditable pull | [central bank ingestion report](docs/research/central-bank-ingestion/report.md) |
| Runtime pins, once code exists | `config/`, where each entry cites its evidence |
| Model pin and Claude-only rules | [CLAUDE.md](CLAUDE.md) |

## Facts and evidence

- A value lives in the research note that recorded the probe. README's Evidence rules section keeps the labels and a summary. AGENTS.md and CLAUDE.md keep pointers and prohibitions, never the value.
- When a probe changes a fact, update the note that recorded it first, then README and any config that pins it, in the same commit. This file changes only when a path it points to moves.
- When two documents disagree, neither wins by date or by being the main note. Mark the claim contested, link both, and settle it with a fresh probe recorded in the owning note. Until then, no config or code depends on it. In abs-api-research.md, the §9 architecture sketch never overrides the §5 table or a fresh metadata read.
- Label every claim with README's evidence labels. Anything not yet built is "proposed design". A bot's report or an agent's paraphrase is not an ABS fact.
- A claim about current reality carries a locator: `[checked: URL + section + source date + date checked | path:line @ commit | command + key output]`, `[from @bot]` or `[unverified]`. A claim about API behaviour also needs the probe itself (exact request, UTC time, HTTP status, key output) in the owning note's request log.
- Never claim that something is active, complete, unchanged, free of revisions, reconciled or a hard limit without evidence for that exact claim. HTTP 200, a successful parse or a row count does not prove any of them on its own.

## Ingestion invariants

These hold from the first line of pipeline code. Each one has a check that passes or fails.

1. **Source to config.** Only dataflows that the owning note lists as verified enter `config/`. Each entry carries agency, ID, version (an opaque string), series keys, an evidence locator and `verified_on`. Validate key arity against the DSD, and confirm with a bounded probe that the series has data; a codelist code is not proof of data. Check: the config loader rejects an entry without evidence or `verified_on`.
2. **Config, not code.** Dataflow IDs, versions, keys, slices, schedule and timezone, request limits, published decimals, canaries, tolerances and the lineage file all live in `config/`. Check: `src/` contains none of these as literals. Tests may use fixtures.
3. **Structural check before each fetch.** Compare the live versions, the ceased marker and the DSD's codelist references with the pinned snapshot. On any difference, alert and keep fetching the pinned version. Never switch automatically. `NonProductionDataflow` is not a status signal. Check: in a fixture test where a new version appears, an alert is raised and the request is unchanged.
4. **Bounded, versioned fetch.** Every request names agency, ID and exact version, and carries `startPeriod` and `endPeriod`. Never use `updatedAfter` or an unversioned request. Size requests to the documented gateway limits, never to an unverified cap. When a request hits a limit, split the slice instead of repeating it. Keep each raw response with its request, UTC fetch time and sha256. Check: the request builder rejects a request that lacks a version or a bound.
5. **Codelist resolution.** Resolve against the codelists that the pinned DSD references, keyed by `(codelist_id, codelist_version)`, never "latest". Codes are the stored values and labels are derived. A label change is logged, not treated as a new series.
6. **Completeness.** Compare expected and actual rows per slice, counting `OBS_STATUS=m` rows separately. A release-day `404 NoRecordsFound` means unresolved, not stopped. Alert when the latest period falls more than one release cycle behind. Check: a mismatch fails the run with a non-zero exit.
7. **Revisions and lineage.** Series identity is (agency, dataflow ID, exact version, full series key). Compare revisions only within one identity. Running the same snapshot again adds no rows. A bulk shift within one version is flagged as an in-place rebase. Never splice across versions or dataflows; the pipeline reads the lineage file only to warn and to label.
8. **Reconciliation.** Compare numbers at published precision, never raw strings. Classify every difference by the taxonomy in published-table-reconciliation.md §6. When a published table is ahead of the API, the difference is `api_not_yet_updated`, not a mismatch. Check: any unclassified comparability problem fails.

## Output contract

- Codes are the join and diff keys. Verbatim ABS labels go in paired `*_label` columns. Values the pipeline computes are prefixed `derived_`, and their formula and rounding go in the manifest.
- Every row carries `agency_id`, `dataflow_id`, `dataflow_version`, `series_key`, `time_period`, `obs_value` as delivered, `obs_status`, and `fetched_at_utc` or `run_id`.
- Each run writes `<stem>.manifest.json` with: request URLs and bounds, HTTP status, response bytes and sha256, DSD and codelist URNs, expected, populated and `OBS_STATUS=m` row counts, invariant results, lineage warnings, and the producing git commit.
- A dataset title gives the official dataflow name, ID and exact version, so that two dataflows on one topic cannot be mistaken for each other.
- Never invent: an ABS or RBA series ID that is not in a reviewed, committed mapping; a base period the API does not state (write "not stated in API", and put an inferred base in its own column with its method); "verified" on an inferred link; parity between RBA analytical series and raw ABS series.

## Roles and routing

- Research Bot: probes, evidence and reconciliation proposals. Owns `docs/research/` and README's Evidence rules section. A finding is not approval to implement.
- Coding Bot: pipeline, config schema, tests and their verification. Owns `src/`, `tests/`, `config/` and `pyproject.toml` once they exist. If a code probe finds a changed fact, the owning note is updated before code relies on it.
- Design Bot: the output schema and labels as economists see them, and README wording. Owns no code paths.
- Critic Bot: independent check of a committed snapshot. Owns nothing.
- Chief Bot: splits work across bots and relays to Tony. Owns no files.
- If Tony asks one bot, that bot owns the task and reports to Tony. If Tony asks Chief Bot, or the work spans bots, Chief Bot owns it: it dispatches with Task id, artifact id, goal and done-means, and closes the task.
- A single agent working alone follows every rule here, owns its scope end to end, and never issues a review PASS on its own work.

## Delivery rules (adapted from v2026-12-03)

1. A review binds what it saw. For docs and code it names the path, commit, sha256, scope and exclusions, and any later byte change voids it. For datasets, which are never in git, it names the run manifest, the retained raw snapshot that the manifest names, and the processing commit. A hash typed into a note is not an acceptance.
2. Commit before review. Docs and code that cannot be reopened from git get no PASS. A check whose command and output were not recorded did not pass.
3. Finished docs live at their README path. Generated data is never finished work in git. No reader is routed into a scratch or review folder.
4. A version, date, base period or label shown in a doc or output is copied from the source or response that delivered it, or says that the source stated none. Agent and model names appear only on a line marked as authoring metadata, never in statistical provenance or output.
5. Nothing reaches main or a delivered dataset while it carries a mismatched source label, a candidate ID shown as verified, an unmarked quarantined field, an unfilled placeholder, or third-party material whose licence terms are not recorded in [abs-api-research.md](docs/research/abs-api-research.md).
6. A dispute about wording or design gets at most two Critic rounds per artifact; after that, both sides go to Tony. A dispute about API behaviour is settled by a fresh probe, not by rounds.

## Repo conventions

- Branches: `feat/`, `fix/`, `docs/`, `research/`. Pushing a branch is fine. A PR, a merge to main, a tag or a release needs Tony's yes.
- Never commit `outputs/`, raw API responses, local ABS or RBA workbooks, `.env`, keys or credentials. `.gitignore` is not the ban, because `git add -f` gets past it. An Indicator API key, if one is ever issued, is read from the environment only.
- Never weaken, skip or delete a test or an assertion to make it pass. Never skip hooks, force-push or rewrite shared history.
- Unit tests never call the live API. Live checks run only behind an explicit opt-in marker. Committed fixtures are small and record their source URL and fetch date.
- Do not create `pyproject.toml`, `src/`, `tests/`, `config/` or `outputs/` before there is code for them.
- After you move or rename a file, update every relative link to it and check that each one resolves, including `#section` anchors. Names follow README's [Naming and placement](README.md#naming-and-placement).
- Files, code, commit messages and outputs are in English.

## Definition of done

- **Research:** the probe or repro script ran, with the exact request, UTC time and quoted output. Every claim it supersedes is updated, or listed as open, in the owning note.
- **Pipeline code:** (1) lint, type check and offline tests ran, with the command and pass/fail counts quoted. (2) One bounded live run per changed path, quoting the command, dataflow and version, bounds, HTTP status, expected and actual rows per slice, one sample row with every provenance field, and the output path with its sha256. (3) The outputs were rebuilt from that run's raw snapshot without network access, and the content hash equals the live run's (excluding the fields that config lists as non-deterministic), with both hashes quoted. (4) If parsing, labels, transforms or provenance changed, the reconciliation canaries were rerun, with counts per class. (5) The change is committed on a branch, with its sha named.
- **AGENTS.md, CLAUDE.md or README changed:** every relative link and `#anchor` resolves, and AGENTS.md and CLAUDE.md contain no API value (host, dataflow version, clock time, size, rate or timeout). Quote the check's output. Once `tests/` exists, this check becomes a test.
- Whatever was not verified is named, with the reason and the last step Tony can take to check it.

## Out of scope

No arena fan-out, candidate agents, cross-family judging or grafting: no such agents work in this repo. No `sources/`, `design/`, `review/`, `slides/` or `arena/` paths. No published copy in any language other than English, and no translation of the research notes.

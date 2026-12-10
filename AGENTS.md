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

- A value is recorded in the research note that probed it. README's Evidence rules section is the summary that this file and CLAUDE.md point to. AGENTS.md and CLAUDE.md keep pointers and prohibitions, never the value.
- When a probe changes a fact, record it in the relevant specialist note, reconcile it into abs-api-research.md, then update README and any consuming config before code relies on it. Complete these dependent updates in the same change. AGENTS.md and CLAUDE.md change when policy or pointers change; operational API values stay in the owning evidence and the README summary.
- When documents disagree, neither wins by date or by being the main note. Mark the claim contested and link both evidence records. Research resolves the conflict from the exact source records, using a fresh scoped probe when existing evidence is insufficient for an empirical claim. Record the decision and its scope in the consolidated note. Until resolved, no code or config relies on the contested claim. The architecture sketch never overrides verified evidence, and metadata alone proves neither data completeness nor economic equivalence.
- Label every claim verified, inferred, contested, unverified or unreliable, and anything not yet built as "proposed design". Verified means a probe or primary source recorded in a research note. Inferred means derived from verified data but not probed directly. Contested means two records disagree and no scoped probe has settled it. Unreliable means the notes found the behaviour inconsistent. A bot's report or an agent's paraphrase is not an ABS fact.
- A claim about current reality carries a locator: `[checked: URL + section + source date + date checked | path:line @ commit | command + key output]`, `[from @bot]` or `[unverified]`. A claim about API behaviour also needs the probe itself (exact request, UTC time, HTTP status, key output) in the owning note, in its request log or reproduction section.
- Never claim that something is active, complete, unchanged, free of revisions, reconciled or a hard limit without evidence for that exact claim. HTTP 200, a successful parse or a row count does not prove any of them on its own.
- Never treat the website or Indicator API release time as the time data reaches the Data API, and never schedule on the community-assumed arrival time. Poll in the window that README's Evidence rules give, and accept variable latency.

## Ingestion invariants

These hold from the first line of pipeline code. Each one has a check that passes or fails.

1. **Source to config.** Only dataflows that the owning note lists as verified enter `config/`. Each entry carries agency, ID, version (an opaque string), series keys, an evidence locator and `verified_on`. Validate key arity against the DSD, and confirm with a bounded probe that the series has data; a codelist code is not proof of data. Check: the config loader rejects an entry without evidence or `verified_on`.
2. **Config, not code.** Dataflow IDs, versions, keys, slices, schedule and timezone, request limits, published decimals, canaries, tolerances and the lineage file all live in `config/`. Check: `src/` contains none of these as literals. Tests may use fixtures.
3. **Structural checks.** Compare available versions and status markers, and the selected version's DSD and codelist snapshots, before ingestion. A newly available version raises an alert but does not switch the request. Continue the pin only while its own structure and semantics remain validated. An incompatible or unexplained change to the selected version quarantines the affected ingestion until resolved. `NonProductionDataflow` alone is not a currentness test. Check: fixtures distinguish a newer available version from an incompatible in-place metadata change.
4. **Bounded, versioned fetch.** Every request names agency, ID and exact version, and carries `startPeriod` and `endPeriod`. Never use `updatedAfter` or an unversioned request. Size requests to the documented gateway limits, never to an unverified cap. When a request hits a limit, split the slice instead of repeating it. Keep each raw response with its request, UTC fetch time and sha256. Check: the request builder rejects a request that lacks a version or a bound.
5. **Codelist resolution.** Resolve against the codelists that the pinned DSD references, keyed by `(codelist_id, codelist_version)`, never "latest". Codes are the stored values and labels are derived. A label change is logged, not treated as a new series. Check: a fixture with two active versions of one codelist resolves each dataflow to its DSD-pinned label and rejects an unversioned lookup; a label change does not change the stored series key.
6. **Completeness.** Require completed transport, successful parsing, matching keys and period bounds, and expected coverage from a recorded basis. Count populated and explicitly missing rows separately; never turn a missing value into zero. Quarantine unexplained coverage differences. A release-day `NoRecordsFound` result leaves availability unresolved. Alert against the configured expected release cadence. Check: truncated transport, wrong-period rows, duplicates and unexplained missing observations prevent publication.
7. **Revisions and lineage.** Series identity is (agency, dataflow ID, exact version, full series key). A dataflow version is not a release vintage: record the vintage when known, otherwise "unknown". Compare revisions only within one identity. A revision is added with its fetch time and never overwrites the earlier value. Running the same snapshot again adds no rows. A bulk shift within one version is flagged as an in-place rebase. Never splice across versions or dataflows; the pipeline reads the lineage file only to warn and to label. Check: replaying a snapshot adds no rows; a fixture revision keeps both values; a value change under a different version or dataflow is not a revision of the pinned identity; a bulk shift within one version raises a rebase flag and does not splice.
8. **Reconciliation.** Compare compatible periods, vintages, units, adjustments and bases using the comparison's documented precision, transformations and tolerance. Classify differences with the taxonomy in published-table-reconciliation.md §6. If the published table has a newer period, record suspected `api_not_yet_updated` and defer parity until the vintages are aligned; this provisional classification does not prove the cause of an older difference. Check: any unclassified comparability problem prevents publication.

## Output contract

- Codes are the join and diff keys. Verbatim ABS labels go in paired `*_label` columns. Values the pipeline computes are prefixed `derived_`, and their formula and rounding go in the manifest.
- Every row carries `agency_id`, `dataflow_id`, `dataflow_version`, `series_key` (the full series key), `time_period`, `obs_value` as delivered, `obs_status`, `base_period_status` (`verified`, `declared_only`, `quarantined` or `not_stated`), and a `run_id` that resolves unambiguously to its manifest. Use `declared_only` when the API states a base, no contradiction check fails, and the series adjustment does not allow confirming the base from observations alone. Preserve frequency, unit, multiplier, adjustment and base semantics in the row or its versioned metadata record. An unknown source release or vintage is written as unknown, never inferred from fetch time.
- Each run manifest records exact requests and response formats, bounds, UTC fetch times, transport and HTTP outcomes, raw and metadata snapshot locations and hashes, DSD and referenced codelist versions, expected-coverage basis and actual counts, derived-column formulas and rounding rules, invariant results, lineage warnings, rights and attribution, and the producing code commit. Retain the referenced snapshots so another operator can reproduce the result.
- A dataset title gives the official dataflow name, ID, exact version, and scope or frequency, so that two extracts on one topic cannot be mistaken for each other.
- Never invent or hide: an ABS or RBA series ID that is not in a reviewed, committed mapping; a base period the API does not state (write "not stated in API", and put an inferred base in its own column with its method); a contradicted base period (keep the delivered value, mark `base_period_status = quarantined`, and log the mismatch); "verified" on an inferred link; parity between RBA analytical series and raw ABS series.

## Roles and routing

- Research Bot: probes, evidence and reconciliation proposals. Owns `docs/research/` and README's Evidence rules section. A finding is not approval to implement.
- Coding Bot: pipeline, config schema, tests and their verification. Owns `src/`, `tests/`, `config/`, `pyproject.toml` (once they exist), and repo-maintenance edits to AGENTS.md and CLAUDE.md. If a code probe finds a changed fact, the owning note is updated before code relies on it.
- Design Bot: the output schema and labels as economists see them, README wording outside the Research-owned Evidence rules section, and AGENTS.md structure and wording. Owns no code paths.
- Critic Bot: independent check of a committed snapshot. Owns nothing.
- Chief Bot: splits work across bots and relays to Tony. Owns no files.
- If Tony asks one bot, that bot owns the task and reports to Tony. If Tony asks Chief Bot, or the work spans bots, Chief Bot owns it: it dispatches with Task id, artifact id, goal and done-means, and closes the task.
- A single agent working alone follows every rule here, owns its scope end to end, and never issues a review PASS on its own work.

## Delivery rules (adapted from v2026-12-03)

1. A review binds what it saw. For docs and code it names path, commit, sha256, scope and exclusions; later byte changes require review of the changed bytes. Datasets stay outside git; their review names the immutable manifest identifier and hash, the retrievable raw and metadata snapshots it references, the processing commit, scope and exclusions. A hash typed into a note is not an acceptance.
2. Commit before formal review. Docs and code that cannot be reopened from git get no PASS. A check without its recorded command and result is unverified and cannot support acceptance.
3. Finished docs live at their README path. Generated data is never finished work in git. No reader is routed into a scratch or review folder.
4. A version, date, base period or label shown in a doc or output is copied from the source or response that delivered it, or says that the source stated none. Agent and model names appear only on a line marked as authoring metadata, never in statistical provenance or output.
5. Nothing reaches main or a delivered dataset while it carries a mismatched source label, a candidate ID shown as verified, an unmarked quarantined field, an unfilled placeholder, or third-party material whose licence and attribution terms are not recorded. Before distributing a dataset, retain the applicable source, licence, attribution and modification notices, preserve supplied notices, check excluded or third-party inputs separately, and link those records from the dataset manifest. See [ABS data licence evidence](docs/research/abs-data-licence.md).
6. A wording or design dispute gets at most two Critic rounds per artifact, and round two requires a blocking finding in round one; after the cap, unresolved positions go to Tony. Research resolves an empirical API dispute from scoped evidence, using a fresh probe when needed. Documentary scope and licence questions use their authoritative sources. If evidence cannot settle a claim, label it unresolved and block only the dependent use.

## Repo conventions

- Branches: `feat/`, `fix/`, `docs/`, `research/`. Pushing a branch is fine. A PR, a merge to main, a tag or a release needs Tony's yes.
- When you create, merge, rename or delete a branch, or finish a milestone on one, update [docs/branch-map.html](docs/branch-map.html) and [scripts/build_branch_map.py](scripts/build_branch_map.py) on `main`, never on the feature branch. Do this in the worktree that has `main` checked out (find it with `git worktree list`): run `git fetch --all --prune` and `git pull --ff-only`, then add, change or remove the branch's entry in `BRANCHES` (parent, purpose, done, next; update any child's `parent` if you remove an entry) and run `python3 scripts/build_branch_map.py` there. The script reads a local branch before its `origin` copy, so a stale local `main`, `CONTENT_REF` or `SPEC_REF` is what it shows; when the page marks `CONTENT_REF` or `SPEC_REF` as behind `origin`, fast-forward that local branch in its worktree (`git merge --ff-only origin/<branch>`, or `git fetch origin <branch>:<branch>` if no worktree has it checked out) and rebuild. The script skips, with a warning, a branch in `BRANCHES` it cannot find, and stops if `main`, `CONTENT_REF` or `SPEC_REF` (the refs it reads code and spec from) is missing. Commit the script and the page together on `main`. Never edit the HTML by hand.
- Exception to the merge rule: routine branch-map updates — adding, changing or removing a `BRANCHES` entry (for a branch created, merged, renamed or deleted, or a milestone finished on one), updating `CONTENT_REF` or `SPEC_REF`, updating the `MERGE_ORDER` line, a `WATCH` note or a `TIMELINE` row for that same branch event, or a crash fix in the script after which, on refs where the old script still ran, the old and the fixed script build byte-identical pages except for the date (the page stamps today's date) — are committed directly on `main` and pushed to `origin` (`git push origin main`). Anything else goes on a `docs/` or `fix/` branch and is merged with Tony's yes, like any other change: adding or editing a `DECISIONS` row, any other `TIMELINE` milestone, a `GLOSSARY` term or a `SUB_NAMES` entry, rewriting the page's prose, layout or template, or changing what the generator gathers or renders.
- Never commit `outputs/`, raw API responses, local ABS or RBA workbooks, `.env`, keys or credentials. `.gitignore` is not the ban, because `git add -f` gets past it. An Indicator API key, if one is ever issued, is read from the environment only.
- Never weaken, skip or delete a test or an assertion to make it pass. Never skip hooks, force-push or rewrite shared history.
- Unit tests never call the live API. Live checks run only behind an explicit opt-in marker. Committed fixtures are small and record their source URL and fetch date.
- Do not create `pyproject.toml`, `src/`, `tests/`, `config/` or `outputs/` before there is code for them.
- After you move or rename a file, update every relative link to it and check that each one resolves, including `#section` anchors. Names follow README's [Naming and placement](README.md#naming-and-placement).
- Files, code, commit messages and outputs are in English.

## Definition of done

- **Research:** the probe or repro script ran, with the exact request, UTC time and quoted output. Every claim it supersedes is updated, or listed as open, in the owning note.
- **Pipeline code:** (1) lint, type check and offline tests ran, with the command and pass/fail counts quoted. (2) One bounded live run per changed path, quoting the command, dataflow and version, bounds, HTTP status, expected and actual rows per slice, one sample row with every provenance field, and the output path with its sha256. (3) The outputs were rebuilt from that run's raw snapshot without network access, and the content hash equals the live run's (excluding the fields that config lists as non-deterministic), with both hashes quoted. (4) If parsing, labels, transforms or provenance changed, the reconciliation canaries were rerun, with counts per class. (5) The change is committed on a branch, with its sha named.
- **AGENTS.md, CLAUDE.md or README changed:** every relative link and `#anchor` resolves, and AGENTS.md and CLAUDE.md contain no API value (host, dataflow ID, version, clock time, size, rate or timeout). Quote the check's output. Once `tests/` exists, this check becomes a test.
- Whatever was not verified is named, with the reason and the last step Tony can take to check it.

## Out of scope

No arena fan-out, candidate agents, cross-family judging or grafting: no such agents work in this repo. No `sources/`, `design/`, `review/`, `slides/` or `arena/` paths. No published copy in any language other than English, and no translation of the research notes.

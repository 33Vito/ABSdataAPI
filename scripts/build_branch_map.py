#!/usr/bin/env python3
"""Build docs/branch-map.html: a newcomer guide and dated record of the repository's branches.

Facts that git knows (branch tips, commit counts, diff summaries, dates, commit lists, push status, module
docstrings, configured dataflows, data dictionaries, open questions) are read from the local
repository each time the script runs. The prose (what each branch is for, glossary, decisions)
is curated in this file: update it when the work changes.

Usage (from the repository root, after `git fetch --all --prune`):

    python3 scripts/build_branch_map.py            # writes docs/branch-map.html
    python3 scripts/build_branch_map.py --out PATH

Standard library only. It reads git; it never changes a branch or a remote.
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import html
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

# Volatile figures: values that move on every push to main even when nothing else on the page
# changes (main's tip, date, latest commits and their count, behind counts, main's lead over open
# branches), the build date, and facts about this machine's local branches (push status, the
# "not fully pushed" and local-only "not described" notes, and the tree hit widths, which follow
# the status text). Each is wrapped in vol() while the page is built. The written page drops the
# markers; the branch-map-stable fingerprint in <head> is the sha256 of the page with every
# marked value removed, so CI commits a rebuild only when something outside them changed, and
# a page built by hand fingerprints like the CI build of the same origin state.
_V0, _V1 = "\x02", "\x03"
_VOL = re.compile(f"{_V0}[^{_V0}{_V1}]*{_V1}")


def vol(x: object) -> str:
    return f"{_V0}{x}{_V1}"


def unvol(s: str) -> str:
    return s.replace(_V0, "").replace(_V1, "")

REPO = Path(__file__).resolve().parent.parent

# Ref whose files describe the most complete state of the code (modules, config, spec).
CONTENT_REF = "feat/data-dictionary"
SPEC_REF = "feat/data-dictionary"
SPEC_PATH = "docs/spec/ingestion-pipeline.md"
PROTOTYPE_PATH = "research/data-dictionary/prototype.md"

# ---------------------------------------------------------------------------------------------
# Curated content
# ---------------------------------------------------------------------------------------------


@dataclass
class Branch:
    id: str
    name: str
    parent: str | None
    kind: str  # main | docs | feat | spec | res | fix
    purpose: str
    done: list[str]
    next: list[str] = field(default_factory=list)
    # Id of another BRANCHES entry this branch was merged into, when that is not its parent or main.
    # Left as None, branch_facts() tries to detect it (see detect_merged_into).
    merged_into: str | None = None


BRANCHES: list[Branch] = [
    Branch(
        "main", "main", None, "main",
        "The research that started the project, the v0.1 agent rules and this page. There is no pipeline code here yet.",
        [
            "ABS API implementation evidence: <code>docs/research/abs-api-research.md</code> "
            "(verified dataflows and the Phase 1 architecture).",
            "How five central banks design data ingestion: <code>docs/research/central-bank-ingestion/</code>.",
            "Research on ABS series continuity and on reconciling with published tables.",
        ],
        ["Merge the branch chain in order (see <a href=\"#merge\">Merging into main</a>)."],
    ),
    Branch(
        "docs", "docs/agents-md-v0.1", "main", "docs",
        "The base rules for coding agents. Every other branch builds on this one. "
        "Merged into <code>main</code> on 2026-12-09.",
        [
            "Rewrote <code>AGENTS.md</code> as the v0.1 agent instructions: ingestion invariants, "
            "output contract, roles and routing.",
            "Reconciled the ABS evidence and recorded the licence conditions.",
            "Pointed the release-timing rule at its research note. <code>CLAUDE.md</code> now links "
            "to the research notes.",
            "Added research notes on the ABS data licence and on reconciliation status.",
        ],
        ["Merged. New rules go into <code>AGENTS.md</code> on <code>main</code>. Keep the branch until the "
         "branches built on it are merged."],
    ),
    Branch(
        "readrba", "research/readrba-review", "docs", "res",
        "What we can learn from how the <code>readrba</code> R package ingests RBA data. "
        "A side branch that nothing else builds on.",
        [
            "<code>docs/research/readrba-ingestion-review.md</code>, plus a commit fixing three "
            "accuracy statements in it.",
        ],
        ["Eligible to merge into <code>main</code> now, because its parent is merged. Merging needs Tony's yes "
         "(<a href=\"../AGENTS.md#repo-conventions\">AGENTS.md</a>)."],
    ),
    Branch(
        "phase1", "feat/phase1-pipeline", "docs", "feat",
        "The Phase 1 ingestion pipeline (channel C1, the ABS Data API): the core codebase.",
        [
            "Python package <code>src/absdataapi/</code>: see <a href=\"#pipeline\">How the pipeline "
            "works</a> for each module.",
            "Started as a single CPI 2.0.0 monthly slice; now covers 5 dataflows (see "
            "<a href=\"#coverage\">Dataflow coverage</a>).",
            "Append-only revision store, including revisions where only the metadata changed; "
            "<code>base_period_status</code>; completeness checks; series lineage in "
            "<code>config/lineage.yaml</code>.",
            "Research sub-branches with live API probes were merged in, and fixes from Critic "
            "review rounds were applied.",
        ],
        [
            "Milestones M0 and M1 of the spec are done here. Phase 2 starts at M2.",
            "Not yet observed on a real ABS release day.",
        ],
    ),
    Branch(
        "docspec", "docs/spec", "main", "docs",
        "The architecture document for the built Phase 1 pipeline (C1). "
        "Merged into <code>feat/phase1-pipeline</code> on 2026-12-10 (merge <code>4da89e4</code>).",
        [
            "<code>docs/spec/phase1-pipeline.md</code>: how a run works, outcomes and exit codes, the output "
            "contract, the eight invariants, what is not built, and where the notes and the code differ.",
            "Revised after several rounds of review against the code at <code>53767aa</code> and the research notes.",
        ],
        ["Merged. The document now lives on <code>feat/phase1-pipeline</code>; the branch is kept."],
        merged_into="phase1",
    ),
    Branch(
        "spec", "spec/multi-channel-ingestion", "phase1", "spec",
        "The Phase 2 design, built on top of the Phase 1 pipeline. Phase 1 is merged into this branch.",
        [
            "<code>docs/spec/phase2-pipeline.md</code> (Draft v0.2): channels C2–C7, series "
            "mapping, reconciliation engine, decision matrix and milestones M2–M6.",
            "The last fix covers the RBA lag alert trigger and staleness of alerts and refresh schedules.",
            "Its tip is where all the data-dictionary work starts.",
        ],
        [
            "Still a draft for review by the TL.",
            "Next build milestone is M2: ABS Excel (C2) for the headline tables, "
            "<code>series-map.yaml</code> and <code>reconcile.py</code>.",
            "See <a href=\"#questions\">Open questions</a> (spec §12).",
        ],
    ),
    Branch(
        "ddres", "research/data-dictionary-research", "spec", "res",
        "Background research on data dictionaries and on watching ABS for changes.",
        [
            "<code>docs/research/data-dictionary-research.md</code>, including a clarification on "
            "string observation types and unit constraints.",
        ],
        ["Merged into <code>feat/data-dictionary</code> on 2026-12-10 (<code>df4195a</code>). Its note had been copied "
         "there earlier with a decision note added; the merge kept that version."],
        merged_into="featdd",
    ),
    Branch(
        "dddesign", "research/data-dictionary-design", "spec", "res",
        "Design for <code>data-dict.yaml</code> and the per-release data-diff report.",
        [
            "<code>design.md</code>, a mock CPI-monthly <code>data-dict.yaml</code>, and a mock "
            "release diff report in Markdown and HTML.",
            "Fixes from the UI review (B1, N1–N6) and from Critic R1 (the no-change gate and the "
            "config boundary) are applied.",
        ],
        [
            "Merged into <code>feat/data-dictionary</code> on 2026-12-10 (<code>59e2fa5</code>). The mocks had been "
            "copied there unchanged and merged cleanly; <code>design.md</code> had been copied with a decisions note, "
            "and its add/add conflict was resolved by keeping that version.",
        ],
        merged_into="featdd",
    ),
    Branch(
        "ddproto", "research/data-dictionary-prototype", "spec", "res",
        "A working prototype of the data-dict and data-diff tools.",
        [
            "<code>datadict.py</code> (generate and validate), <code>datadiff.py</code>, "
            "<code>snapshots.py</code> and command-line hooks, with tests.",
            "The write-up records a run against the live ABS API.",
        ],
        ["Superseded by <code>feat/data-dictionary</code>, which builds on it."],
    ),
    Branch(
        "featdd", "feat/data-dictionary", "ddproto", "feat",
        "Turns the prototype into a pipeline feature.",
        [
            "The data dictionary is seeded once (<code>absdataapi seed</code>), then only checked. "
            "<code>cpi-monthly</code> and <code>lf-monthly</code> are seeded and curated by hand.",
            "Checks and diffs only report problems; they never block a run. The snapshot diff says "
            "\"no changes\" only when the revision store added no rows, the keyed row diff is empty and "
            "the dictionary diff is empty.",
            "<code>typedview.py</code> publishes a typed Parquet view next to the string Parquet. "
            "Regenerating it reads the live view from the outputs directory you pass in.",
            "Spec §4.3 (storage layout) and the prototype doc are updated to match.",
            "Merges in <code>research/data-dictionary-research</code> and <code>research/data-dictionary-design</code> "
            "(2026-12-10), so all three data-dictionary branches are in its history. The merges changed no files.",
        ],
        [
            "Not yet tested across a real ABS release: all pulls so far were on 2026-12-08 with no "
            "release in between. The next monthly CPI or LF release is the real test.",
            "Prototype open questions Q4–Q6 remain (see <a href=\"#questions\">Open questions</a>).",
            "Seed dictionaries for <code>cpi-quarterly</code>, <code>ana-agg-quarterly</code> and "
            "<code>wpi-quarterly</code>.",
        ],
    ),
    Branch(
        "guide", "docs/branch-map-guide", "main", "docs",
        "Integration branch for changes to this page and <code>scripts/build_branch_map.py</code>. "
        "Merged into <code>main</code> on 2026-12-09 (<code>d955193</code> and <code>3ae0167</code>).",
        [
            "Purpose and status-at-a-glance at the top; the 12 configured series with date ranges; "
            "what a run prints and where its files land; terms explained at first use.",
            "Separates \"eligible to merge\" from \"approved\", and records the exception that routine "
            "branch-map updates are committed directly on <code>main</code>.",
            "Adds per-branch diff summaries (vs parent and vs <code>main</code>), GitHub compare and "
            "commit links, a top-right dark/light theme toggle, and merged-into-parent support.",
            "Follow-up branch <code>docs/branch-map-diff-summary</code> was merged and deleted (visible under "
            "<em>Show sub-branches</em>).",
        ],
        ["Merged. The branch and its Orca worktree are kept on purpose for future branch-map work; do not delete."],
    ),
    Branch(
        "newcomer", "fix/newcomer-docs", "main", "fix",
        "Fixes from the newcomer review of this page, <code>README.md</code> and <code>AGENTS.md</code>. "
        "Merged into <code>main</code> on 2026-12-10.",
        [
            "Sub-branches: a merge on <code>main</code>'s own first-parent line is no longer shown as a "
            "sub-branch of another branch.",
            "<code>AGENTS.md</code> output contract adds <code>declared_only</code> to "
            "<code>base_period_status</code>, matching <code>feat/data-dictionary</code>.",
            "The dictionary-checks decision now says ingestion checks still quarantine the run.",
        ],
        ["Merged. Keep the branch as a record of the review fixes."],
    ),
    Branch(
        "mergedinto", "fix/branch-map-merged-into", "main", "fix",
        "This page can now draw a merge into a branch that is not the parent. "
        "Merged into <code>main</code> on 2026-12-10.",
        [
            "Optional <code>merged_into</code> field on a <code>BRANCHES</code> entry: the id of the branch "
            "it was merged into, kept apart from <code>parent</code>.",
            "A dashed arrow from the branch to its merge target in the tree, with a legend entry, a tooltip "
            "naming the merge commit and date, and a Status line on the card.",
            "Automatic detection when the field is absent: drawn only when exactly one other mapped branch "
            "(not <code>main</code>, not the parent) has a merge of this branch on its own first-parent line.",
        ],
        ["Merged. Kept as a record."],
    ),
    Branch(
        "fixkind", "fix/branch-map-fix-kind", "main", "fix",
        "<code>fix</code> is its own kind on this page, so repair branches no longer borrow the docs colour; "
        "and the tree stays fully lit until a branch is picked. "
        "Merged into <code>main</code> on 2026-12-10 (<code>f6a821f</code>).",
        [
            "<code>KIND_LABEL</code> gains <code>fix</code>.",
            "A light/dark <code>--fix</code> colour pair (cyan <code>#0c8599</code> / <code>#3bc9db</code>) "
            "declared in every theme block.",
            "<code>fix/newcomer-docs</code> and <code>fix/branch-map-merged-into</code> moved from "
            "<code>docs</code> to <code>fix</code>.",
            "The branch legend gains the fix swatch.",
            "With nothing selected the tree is fully lit.",
            "Clicking the selected node again, clicking outside the tree's dots and the panel, or pressing "
            "<kbd>Escape</kbd> clears the selection.",
            "Hit boxes hug the label, so blank space to the right of a short name no longer selects that row.",
        ],
        ["Merged."],
    ),    Branch(
        "githubci", "feat/Github-CI", "main", "feat",
        "The page now repairs itself: a GitHub Actions workflow rebuilds it after each push to "
        "<code>main</code> and commits it if it changed. "
        "Merged into <code>main</code> on 2026-12-10 (<code>ef1f91a</code>).",
        [
            "<code>.github/workflows/branch-map.yml</code>: runs on a push to <code>main</code> and on a manual "
            "run, with <code>contents: write</code> only.",
            "Full-history checkout; every origin branch is mirrored locally, so the CI page matches a page "
            "built by hand in a synced clone.",
            "Builds once, and commits <code>docs/branch-map.html</code> only when it changed; a failed build "
            "fails the job and commits nothing.",
            "No loop: the push uses <code>GITHUB_TOKEN</code>, which starts no new runs, plus "
            "<code>[skip ci]</code> and a <code>github-actions[bot]</code> guard.",
        ],
        ["Merged."],
    ),
    Branch(
        "mask", "fix/branch-map-mask", "main", "fix",
        "The page keeps every number it prints, but the CI rebuild commits only when something outside "
        "those numbers changed.",
        [
            "Masked fingerprint: the script wraps volatile values in <code>vol()</code> and writes a "
            "<code>branch-map-stable</code> fingerprint, the sha256 of the page without them; the workflow "
            "commits a rebuild only when the fingerprint differs from the committed page.",
            "The build date (title, header, footer) is inside the mask.",
            "Origin refs are read first, and this machine's push status and local-only branches are masked, "
            "so a page built by hand fingerprints like the CI build of the same origin state.",
            "The count of <code>main</code>'s latest commits is inside the mask.",
        ],
        ["Merged into <code>main</code> on 2026-12-11 (<code>9fc2287</code>)."],
    ),
    Branch(
        "groupmerged", "feat/branch-map-group-merged", "main", "feat",
        "The branch map folds fully-merged leaf branches into one collapsed group on the page.",
        [
            "Merged leaves are computed from git: a branch merged into <code>main</code> with no unmerged "
            "branch built on it.",
            "They fold into one “Merged into main” row under <code>main</code>, collapsed by default and "
            "kept in sync with a “Show merged branches” checkbox.",
            "The group is sorted by prefix, then by the time each branch was merged into <code>main</code>.",
        ],
        ["Merged into <code>main</code> on 2026-12-11 (<code>b000677</code>)."],
    ),
    Branch(
        "freshbranch", "fix/branch-map-fresh-branch", "main", "fix",
        "A branch just cut from <code>main</code> shows on the branch map as open with nothing ahead, not as merged.",
        [
            "A branch counts as merged only when a merge commit on the target's first-parent line brought "
            "its tip in; before, any tip already inside <code>main</code> got a green tick.",
            "The same rule applies to branches merged into a parent other than <code>main</code>.",
            "A build-time check stops the build if a branch on <code>main</code>'s first-parent line is "
            "shown as merged. A fast-forwarded branch cannot be told from a fresh one and shows as open.",
        ],
        ["Merged into <code>main</code> on 2026-12-11 (<code>74a21b6</code>)."],
    ),
    Branch(
        "sdmx", "research/sdmx-ingestion-synthesis", "main", "res",
        "Synthesis of the SDMX ingestion study: compares Python, JavaScript and Power Query clients "
        "for the ABS SDMX API, with runnable research prototypes.",
        [
            "<code>docs/research/sdmx-ingestion/report.md</code> and "
            "<code>notes/synthesis-validation.md</code>, frozen at <code>1afd457</code>.",
            "Merges the Python, JavaScript and Power Query lanes.",
        ],
        ["Coding Bot and Critic Bot both passed the frozen snapshot <code>1afd457</code>. Research only: "
         "not for merging into <code>main</code> as code."],
    ),
    Branch(
        "sdmxpy", "research/SDMX-ingestion-python", "main", "res",
        "Python lane of the SDMX ingestion study: compatibility notes and an offline replay prototype.",
        ["Pinned Python experiment with recorded compatibility and replay evidence (<code>316989f</code>)."],
        ["Reviewed as part of the synthesis."],
    ),
    Branch(
        "sdmxjs", "research/SDMX-ingestion-js", "main", "res",
        "JavaScript lane: research on <code>sdmx-rest4js</code> and a minimal prototype.",
        ["Isolated JavaScript prototype with a portable lockfile and retained-snapshot replay "
         "(<code>388ecc8</code>)."],
        ["Reviewed as part of the synthesis."],
    ),
    Branch(
        "sdmxpq", "research/SDMX-ingestion-powerquery", "main", "res",
        "Power Query lane: the SIS-CC Power Query SDMX connector and a minimal query prototype.",
        ["Bounded query prototype, HTTP replay evidence and a record of free local M-runtime attempts "
         "(<code>4b87849</code>)."],
        ["The connector's M evaluation is still unverified: the local runtime failed with "
         "\u201cCouldn't impersonate token.\u201d"],
    ),
    Branch(
        "agentclaude", "fix/agent_claude_md", "main", "fix",
        "Applies the converged cross-agent review fixes to <code>AGENTS.md</code>, <code>CLAUDE.md</code>, "
        "<code>README.md</code> and two research notes.",
        [
            "<code>CLAUDE.md</code> now pins <code>claude-opus-5-5</code> for coding and points evidence at "
            "README Start here.",
            "<code>AGENTS.md</code> separates observation pulls from metadata requests, names the evidence "
            "labels, the polling start, config items and the single editor for each instruction file.",
            "<code>RT</code> and <code>CPI_M</code> move to a ceased-flows section; the base-period trigger "
            "contradiction is recorded as contested.",
        ],
        ["Merge into <code>main</code> needs Tony's yes."],
    ),
]

# Names for merged-and-deleted research lines whose merge commit did not record a branch name,
# keyed by the short hash of the line's first commit.
SUB_NAMES = {
    "f21241b": "research/(unnamed) ABS-P1-4 probes",
}

# Plain-language replacements for spec defaults that only point elsewhere in the spec.
SPEC_DEFAULTS = {
    "Q4": "Treat \u201cmanual\u201d as the ABS Excel downloads (C2); use HTML scraping (C6) only for scheduling "
          "and workbook links (spec \u00a73).",
}

KIND_LABEL = {"main": "base", "docs": "docs", "feat": "code", "spec": "design", "res": "research", "fix": "fix"}

# Steps of one live run, in order. "module" is a file under src/absdataapi/.
PIPELINE_STEPS = [
    ("config", "config.py", "Load config", "Dataflows, versions, keys and evidence from <code>config/</code>."),
    ("structure", "structure.py", "Structure check", "Compare versions, DSD and codelist hashes with the pin, before any fetch."),
    ("fetch", "fetch.py", "Bounded fetch", "Versioned request with period bounds; raw response kept with its sha256."),
    ("codelist", "codelist.py", "Resolve labels", "Codes stay as stored values; labels come from the pinned codelists."),
    ("invariants", "invariants.py", "Checks", "Completeness, base period and reconciliation gate. Failures quarantine."),
    ("store", "store.py", "Write outputs", "CSV and string Parquet, plus the regeneration <code>content_hash</code>."),
    ("typedview", "typedview.py", "Typed view", "<code>{stem}.typed.parquet</code> with decimal values and real nulls."),
    ("revisions", "revisions.py", "Revision store", "Append-only; a changed value becomes a new row, never an overwrite."),
    ("manifest", "manifest.py", "Manifest", "Provenance record that travels with each output."),
]
PIPELINE_SIDE = [
    ("snapshots", "snapshots.py", "Snapshot", "Copy the published run and the curated dict into a snapshot store."),
    ("datadict", "datadict.py", "Check against dict", "Validate rows against <code>config/data-dict/&lt;dataflow&gt;.yaml</code>."),
    ("datadiff", "datadiff.py", "Diff", "Keyed row and dict diff against the previous snapshot."),
]
PIPELINE_SUPPORT = [
    ("pipeline", "pipeline.py", "Orchestration", "Runs the steps; live run and offline regeneration share one path."),
    ("periods", "periods.py", "Periods", "Monthly and quarterly SDMX period arithmetic."),
    ("main", "__main__.py", "Command line", "<code>python -m absdataapi …</code>"),
]

GETTING_STARTED = [
    ("Get the code", "The pipeline is not on <code>main</code> yet. Use the newest branch. If git says the branch "
     "is already used by another worktree, open that folder instead.",
     "git fetch --all --prune\ngit switch feat/data-dictionary\ngit worktree list    # where each branch is checked out"),
    ("Install", "Python 3.11 or later. Dependencies are <code>httpx</code>, <code>pyarrow</code> and <code>pyyaml</code>.",
     "python3 -m venv .venv && source .venv/bin/activate\npip install -e '.[dev]'"),
    ("Run the tests", "Offline: no network needed.", "pytest"),
    ("Live API tests (optional)", "Tests marked <code>live</code> call the real ABS Data API. They are skipped by default.",
     "pytest -m live"),
    ("Run one dataflow", "From the root of the checkout. Names come from <code>config/dataflows.yaml</code>. "
     "It prints <code>run_id=…</code>, <code>status=</code> <code>published</code>, <code>quarantined</code> or "
     "<code>unresolved</code> (exit code 0, 2 or 3) and the manifest path.",
     "python -m absdataapi run --dataflow cpi-monthly"),
    ("Look at the result", "Files go under <code>outputs/</code>, which is never committed. For CPI monthly the stem is "
     "<code>abs-cpi-2.0.0-m-RUN_ID</code>. After <code>status=published</code>, expect a <code>.csv</code> and a string "
     "<code>.parquet</code>, plus a <code>.typed.parquet</code> with real decimals when that conversion succeeds. "
     "A <code>.manifest.json</code> saying exactly what was fetched is always written: for a quarantined or unresolved "
     "run, read it to see why. Open the CSV in Excel, or preview it with the standard library. Values are kept "
     "exactly as the ABS delivered them, so read them as text.",
     "ls outputs/data/            # published files and the manifest\nls outputs/raw/RUN_ID/      # the raw API responses\n"
     "python -c \"import csv; rows = list(csv.DictReader(open('outputs/data/abs-cpi-2.0.0-m-RUN_ID.csv'))); "
     "[print(r['series_key'], r['time_period'], r['obs_value']) for r in rows[-5:]]\""),
    ("Rebuild a run offline (optional)", "Reprocesses the raw responses of an earlier run with the network disabled and "
     "checks the output matches. Use the <code>run_id</code> printed by <code>run</code>.",
     "python -m absdataapi regenerate --dataflow cpi-monthly --run-id RUN_ID"),
    ("Check and diff against the last run (optional)", "Keeps a snapshot of the published run, checks it against the "
     "data dictionary and diffs it with the previous snapshot. It only reports; it never blocks the run.",
     "python -m absdataapi run --dataflow cpi-monthly --snapshot"),
    ("Read the rules", "Before changing anything, read <a href=\"../README.md\">README.md</a> (layout, naming, evidence rules) "
     "and <a href=\"../AGENTS.md\">AGENTS.md</a> (ingestion invariants, output contract, who decides what).", ""),
]

# Dated milestones. Date and subject are read from git for the commit named.
TIMELINE = [
    ("6e2704e", "Research baseline recorded", "ABS API evidence, central-bank design study, series continuity and reconciliation research."),
    ("6e1a9c1", "Agent rules v0.1 written", "AGENTS.md rewritten, on its own branch, with the ingestion invariants every later change follows."),
    ("4686534", "First pipeline slice", "Phase 1 thin slice for CPI 2.0.0 monthly."),
    ("37d2ac2", "Metadata-only revisions", "The revision store records a change even when only the metadata moved."),
    ("5ce04c0", "Five dataflows", "Pipeline extended to CPI_Q, LF, ANA_AGG and WPI."),
    ("9f956db", "Phase 2 spec", "Ingestion spec rewritten as the Phase 2 design on top of the built C1 pipeline."),
    ("c82ba84", "Data-dict prototype", "Prototype of data-dict.yaml generate/validate, snapshot store and data diff."),
    ("4442264", "Data-dict decisions applied", "Seed once and check only; typed view; report only; no-change verdict."),
    ("1be79ec", "Typed view published", "The typed Parquet view becomes a pipeline output."),
    ("1149fff", "Agent rules merged into main", "docs/agents-md-v0.1 merged; main now carries the v0.1 AGENTS.md. The first merge into main."),
    ("60cc193", "Branch-map rules tightened", "docs/agents-md-branch-map-wording merged; AGENTS.md now says where and how to update this page and what is routine on main."),
    ("3ae0167", "Branch map diff summaries and theme toggle merged", "docs/branch-map-guide merged into main with diff summaries, GitHub compare links, dark/light toggle, and its child branches folded in as sub-branches."),
    ("74fe9d4", "Newcomer review fixes merged", "fix/newcomer-docs merged: sub-branch attribution fixed, declared_only base status, dictionary checks report only."),
    ("4da89e4", "Phase 1 architecture document merged", "docs/spec merged into feat/phase1-pipeline: docs/spec/phase1-pipeline.md describes the built C1 pipeline."),
    ("e09187c", "Merged-into edges on the branch map", "fix/branch-map-merged-into merged into main: the page draws a dashed arrow when a branch was merged into a branch other than its parent."),
    ("f6a821f", "Fix kind on the branch map", "fix/branch-map-fix-kind merged into main: fix/* branches get their own cyan kind, and the tree stays fully lit until a branch is picked."),
    ("ef1f91a", "Branch map rebuilt by CI", "feat/Github-CI merged into main: a workflow rebuilds the page after every push to main and commits it if it changed; AGENTS.md says to pull before committing on main."),
    ("9fc2287", "Masked rebuilds of the branch map", "fix/branch-map-mask merged into main: the CI rebuild commits only when something outside the volatile figures changed; a page built by hand fingerprints like the CI build."),
    ("b000677", "Merged branches folded on the branch map", "feat/branch-map-group-merged merged into main: branches already merged into main with nothing unmerged built on them fold into one collapsed \u201cMerged into main\u201d group, sorted by prefix then merge time."),
    ("74a21b6", "Fresh branches no longer shown as merged", "fix/branch-map-fresh-branch merged into main: a branch counts as merged only when a merge commit brought it in, so a branch just cut from main shows as open with nothing ahead."),
]

DECISIONS = [
    ("Config, not code", "Every dataflow ID, version, key and tolerance lives in <code>config/</code> with an evidence locator and a <code>verified_on</code> date.", "AGENTS.md invariants 1–2"),
    ("Never switch version automatically", "A new ABS dataflow version raises an alert; the request stays on the pinned version.", "AGENTS.md invariant 3"),
    ("Bounded, versioned fetches only", "No <code>updatedAfter</code>, no unversioned requests; every request has period bounds.", "AGENTS.md invariant 4"),
    ("Codes are the data, labels are derived", "Labels come from the pinned codelist version, never \"latest\".", "AGENTS.md invariant 5"),
    ("Append-only revisions", "A revision is a new row; earlier rows are never rewritten.", "AGENTS.md invariant 7"),
    ("Data dictionary seeded once, curated by hand", "Runs only check against the committed file; they never regenerate it.", "Decision 2026-12-09, prototype §0"),
    ("Dictionary checks and diffs report, never block", "Ingestion checks still quarantine the run; dictionary checks, snapshots and diffs only report and raise no alert.", "Decision 2026-12-09, prototype §0"),
    ("Separate typed Parquet view", "The string Parquet and its <code>content_hash</code> stay unchanged; typed values go in their own file.", "Decision 2026-12-09, prototype §0"),
]

GLOSSARY = [
    ("SDMX", "Statistical Data and Metadata eXchange: the international standard behind the ABS Data API. Data is requested by dataflow and series key."),
    ("Provenance", "The record of where each number came from: the exact request, fetch time, dataflow and codelist versions, and hashes. It is written to the manifest."),
    ("Parquet", "A compressed, column-based file format for tables, readable from Python, R and most data tools. The pipeline writes it next to the CSV."),
    ("TL", "Shorthand in the Phase 2 spec for the lead who decides its open questions and reviews milestone M6. AGENTS.md routes decisions to Tony."),
    ("Dataflow", "One ABS dataset in the API, such as <code>CPI</code> or <code>LF</code>, identified by agency, ID and exact version (e.g. <code>ABS,CPI,2.0.0</code>)."),
    ("DSD", "Data Structure Definition: the dimensions and attributes of a dataflow and which codelists they use."),
    ("Codelist", "The allowed codes for one dimension, with labels (e.g. <code>CL_TSEST</code>: 10 = Original, 20 = Seasonally adjusted). Always used at a pinned version."),
    ("Series key", "Dot-separated codes, one per dimension, that pick out one series. <code>1.10001.10.50.M</code> in CPI reads: "
     "MEASURE 1 (index numbers) · INDEX 10001 (All groups CPI) · TSEST 10 (original) · REGION 50 (Australia) · FREQ M (monthly)."),
    ("Pinned structure", "The versions and sha256 hashes of the DSD and codelists recorded in config. A change quarantines the run before fetch."),
    ("Raw snapshot", "The exact API response bodies of a run (<code>outputs/raw/RUN_ID/</code>), kept with URL, fetch time and sha256, so the run can be rebuilt offline."),
    ("Snapshot (data dictionary)", "A different thing: a copy of a published run and its data dictionary, kept by <code>run --snapshot</code> so the next run can be diffed against it."),
    ("Regenerate", "Rebuild a run from its raw snapshot with the network disabled, and check that the output hashes match."),
    ("Quarantine", "A run that fails an invariant is held back instead of published, with the reason recorded."),
    ("Revision store", "Append-only history of every observation value per series identity, used to detect revisions."),
    ("Manifest", "The provenance JSON published with each output: requests, hashes, versions, checks, code commit."),
    ("<code>content_hash</code>", "Hash over the published rows used to compare a regeneration with the live run."),
    ("Base period", "The reference period of an index (e.g. 2011–12 = 100). Rows carry <code>base_period_status</code>: verified, declared_only, quarantined or not_stated."),
    ("Lineage", "Hand-kept links between series across versions or dataflows (rebase, break, replacement) in <code>config/lineage.yaml</code>. Never spliced automatically."),
    ("Data dictionary", "<code>config/data-dict/&lt;dataflow&gt;.yaml</code>: column names, types, units and allowed codes, in the data-dict format. Seeded once, then curated."),
    ("Typed view", "<code>{stem}.typed.parquet</code>: the published rows with <code>obs_value</code> as decimal and empty strings as nulls."),
    ("Data diff", "A keyed comparison of two snapshots: rows added, dropped or edited, and dictionary changes."),
    ("Channels C1–C7", "Phase 2 sources: C1 ABS Data API (built), C2 ABS Excel, C3 Time Series Directory, C4 Indicator API, C5 RBA tables, C6 web scraping, C7 agent-assisted."),
    ("[V] [P] [Q]", "Tags in the spec: verified by evidence or code, a proposal, or an open question for the TL."),
    ("Critic R1 / R2", "Review rounds by the Critic Bot on a committed snapshot. At most two rounds per artifact (AGENTS.md)."),
    ("Bots", "Research, Coding, Design, Critic and Chief Bots: agent roles with owned paths, set in AGENTS.md."),
    ("Orca checkpoint", "Automatic commits made by the Orca agent workspace between turns. Not on any branch; safe to ignore."),
]

WATCH = [
    "<strong>Stray checkpoint commits.</strong> Some agent <code>orca checkpoint</code> commits are not on any branch and can be ignored.",
    "<strong>Prototype write-up location.</strong> <code>research/data-dictionary/prototype.md</code> sits in a top-level "
    "<code>research/</code> folder that README's layout does not list (prototype open question Q4).",
]

MERGE_ORDER = [
    "<code>docs/agents-md-v0.1</code> (done, 2026-12-09)",
    "<code>docs/branch-map-guide</code> (done, 2026-12-09; includes <code>docs/branch-map-diff-summary</code> as a merged sub-branch)",
    "<code>fix/newcomer-docs</code> (done, 2026-12-10; review fixes outside the chain)",
    "<code>fix/branch-map-merged-into</code> (done, 2026-12-10, <code>e09187c</code>; branch-map script, outside the chain)",
    "<code>fix/branch-map-fix-kind</code> (done, 2026-12-10, <code>f6a821f</code>; branch-map script, outside the chain)",
    "<code>feat/Github-CI</code> (done, 2026-12-10, <code>ef1f91a</code>; branch-map CI workflow and the pull rule in <code>AGENTS.md</code>, outside the chain)",
    "<code>fix/branch-map-mask</code> (done, 2026-12-11, <code>9fc2287</code>; branch-map script and CI workflow, outside the chain)",
    "<code>feat/branch-map-group-merged</code> (done, 2026-12-11, <code>b000677</code>; branch-map script, outside the chain)",
    "<code>fix/branch-map-fresh-branch</code> (done, 2026-12-11, <code>74a21b6</code>; branch-map script, outside the chain)",
    "<code>feat/phase1-pipeline</code>, which carries <code>docs/spec</code> (merged into it on 2026-12-10, "
    "<code>4da89e4</code>). <code>research/readrba-review</code> is also eligible now.",
    "<code>spec/multi-channel-ingestion</code>",
    "<code>research/data-dictionary-prototype</code>",
    "<code>feat/data-dictionary</code>",
    "<code>research/data-dictionary-research</code> and <code>research/data-dictionary-design</code> come in with "
    "<code>feat/data-dictionary</code>, which merged them on 2026-12-10.",
]

# ---------------------------------------------------------------------------------------------
# Git
# ---------------------------------------------------------------------------------------------


def git(*args: str, check: bool = True) -> str:
    res = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {res.stderr.strip()}")
    return res.stdout.strip() if res.returncode == 0 else ""


def exists(ref: str) -> bool:
    return subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref], cwd=REPO,
                          capture_output=True).returncode == 0


_REFS: dict[str, str | None] = {}


def ref(name: str) -> str | None:
    """The origin copy if it exists, else the local branch, else None.

    Origin first, so a page built by hand shows the same figures as the CI build of the same
    origin state, whatever the local branches are; a branch that exists only locally is read
    from the local ref."""
    if name not in _REFS:
        if exists(f"refs/remotes/origin/{name}"):
            _REFS[name] = f"origin/{name}"
        elif exists(f"refs/heads/{name}"):
            _REFS[name] = name
        else:
            _REFS[name] = None
    return _REFS[name]


def required_ref(name: str) -> str:
    r = ref(name)
    if r is None:
        raise SystemExit(f"error: {name} not found locally or on origin; run git fetch --all --prune "
                         "or change CONTENT_REF/SPEC_REF in this script")
    return r


def show(ref: str, path: str) -> str | None:
    res = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=REPO, capture_output=True, text=True)
    return res.stdout if res.returncode == 0 else None


def count(rng: str) -> int:
    return int(git("rev-list", "--count", rng))


def commits(rng: str) -> list[dict[str, str]]:
    out = git("log", "--format=%h%x1f%ad%x1f%p%x1f%s", "--date=short", rng)
    rows = []
    for line in out.splitlines():
        h, d, parents, s = line.split("\x1f", 3)
        rows.append({"hash": h, "date": d, "subject": s, "merge": len(parents.split()) > 1})
    return rows


def diff_summary(base: str, head: str) -> dict | None:
    """Three-dot diff summary (changes introduced on head since diverging from base)."""
    rng = f"{base}...{head}"
    raw_num = subprocess.run(["git", "diff", "--numstat", "-M", "-z", rng],
                             cwd=REPO, capture_output=True, text=True)
    raw_st = subprocess.run(["git", "diff", "--name-status", "-M", "-z", rng],
                            cwd=REPO, capture_output=True, text=True)
    if raw_num.returncode != 0 or raw_st.returncode != 0:
        err = (raw_num.stderr or raw_st.stderr).strip()
        print(f"warning: git diff failed for {rng}: {err}", file=sys.stderr)
        return None

    st_parts = raw_st.stdout.split("\0")
    statuses: list[str] = []
    i = 0
    while i < len(st_parts) and st_parts[i]:
        code = st_parts[i]
        statuses.append(code[0])
        i += 3 if code[0] in ("R", "C") else 2

    num_parts = raw_num.stdout.split("\0")
    files: list[dict] = []
    total_add = total_del = total_bin = 0
    i = idx = 0
    while i < len(num_parts) and num_parts[i]:
        a_s, d_s, p = num_parts[i].split("\t", 2)
        if p == "" and i + 2 < len(num_parts):
            path = f"{num_parts[i + 1]} → {num_parts[i + 2]}"
            i += 3
        else:
            path = p
            i += 1
        binary = a_s == "-" or d_s == "-"
        added = 0 if binary else int(a_s)
        deleted = 0 if binary else int(d_s)
        total_add += added
        total_del += deleted
        if binary:
            total_bin += 1
        st = statuses[idx] if idx < len(statuses) else "M"
        idx += 1
        files.append({"status": st, "path": path, "added": added, "deleted": deleted, "binary": binary})

    return {
        "files": files,
        "count": len(files),
        "added": total_add,
        "deleted": total_del,
        "binary": total_bin,
    }


def github_repo_url() -> str | None:
    """HTTPS base URL for the origin GitHub repository, or None if origin is not GitHub."""
    url = git("remote", "get-url", "origin", check=False)
    if not url:
        return None
    m = re.match(r"^(?:https?://github\.com/|git@github\.com:|ssh://git@github\.com/)([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return f"https://github.com/{m[1]}" if m else None


def github_compare_url(gh_url: str | None, base: str, head: str) -> str | None:
    """GitHub compare URL when both branches exist on origin."""
    if not gh_url:
        return None
    if not (exists(f"refs/remotes/origin/{base}") and exists(f"refs/remotes/origin/{head}")):
        return None
    return f"{gh_url}/compare/{quote(base, safe='/')}...{quote(head, safe='/')}"


def github_commit_url(gh_url: str | None, commit: str | None, remote_branch: str = "main") -> str | None:
    """GitHub commit URL when the commit is reachable on origin/<remote_branch>."""
    remote_ref = f"refs/remotes/origin/{remote_branch}"
    if not gh_url or not commit or not exists(remote_ref):
        return None
    if subprocess.run(["git", "merge-base", "--is-ancestor", commit, remote_ref],
                      cwd=REPO).returncode != 0:
        return None
    return f"{gh_url}/commit/{quote(commit, safe='')}"


def push_status(name: str) -> tuple[str, str]:
    remote = f"origin/{name}"
    has_local, has_remote = exists(f"refs/heads/{name}"), exists(f"refs/remotes/{remote}")
    if not has_remote:
        return "local only", "local"
    if not has_local:
        return "on GitHub only", "ok"
    ahead, behind = (int(x) for x in git("rev-list", "--left-right", "--count", f"{name}...{remote}").split())
    if ahead == 0 and behind == 0:
        return "pushed", "ok"
    parts = []
    if ahead:
        parts.append(f"{ahead} not pushed")
    if behind:
        parts.append(f"{behind} behind origin")
    return ", ".join(parts), "local"


# ---------------------------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------------------------


def branch_facts() -> list[dict]:
    main_ref = required_ref("main")
    gh_url = github_repo_url()
    by_id = {b.id: b for b in BRANCHES}
    avail = {b.id for b in BRANCHES if ref(b.name)}
    facts = []
    for b in BRANCHES:
        r = ref(b.name)
        if r is None:
            print(f"warning: branch {b.name} not found locally or on origin; skipped", file=sys.stderr)
            continue
        tip = git("rev-parse", "--short", r)
        date = git("log", "-1", "--format=%ad", "--date=short", r)
        f = {"b": b, "tip": tip, "date": date, "local": exists(f"refs/heads/{b.name}")}
        st, f["status_kind"] = push_status(b.name)
        f["status"] = vol(st)  # push status describes this machine's local branches, not origin
        # Merged means a merge commit on main's first-parent line brought the tip in. A tip that lies
        # on main's first-parent line itself (a branch just cut from main, or a fast-forward) has no
        # such merge: it is an open branch with nothing ahead, not a merged one.
        f["merge_commit"], f["merge_date"] = (None, None) if b.name == "main" else merge_into(r, main_ref)
        f["merged"] = f["merge_commit"] is not None
        if f["merged"]:
            f["status"] = "merged into main" + vol("" if f["status_kind"] == "ok" else f", {unvol(f['status'])}")
        # A missing parent is skipped: hang the branch on its nearest available ancestor.
        pid = b.parent
        while pid and pid not in avail:
            pid = by_id[pid].parent
        f["pid"], f["reparented"] = pid, pid != b.parent
        if pid:
            parent = by_id[pid].name
            pref = ref(parent)
            f["parent_name"] = parent
            f["parent_ok"] = subprocess.run(["git", "merge-base", "--is-ancestor", pref, r],
                                            cwd=REPO).returncode == 0
            # Same rule against the parent: only a merge commit on the parent's first-parent line counts.
            f["parent_merge_commit"], f["parent_merge_date"] = (
                (None, None) if f["merged"] or pid == "main" else merge_into(r, pref))
            f["merged_into_parent"] = f["parent_merge_commit"] is not None
            f["ahead_parent"] = count(f"{pref}..{r}")
            f["behind_parent"] = count(f"{r}..{pref}")
            f["ahead_main"] = count(f"{main_ref}..{r}")
            f["commits"] = commits(f"{pref}..{r}")
            f["ref"], f["parent_ref"], f["main_ref"] = r, pref, main_ref
            if f["merged_into_parent"]:
                f["status"] = f"merged into {parent}" + vol("" if f["status_kind"] == "ok" else f", {unvol(f['status'])}")
                f["diff_main"] = diff_summary(main_ref, r)
                f["gh_diff_main"] = github_compare_url(gh_url, "main", b.name)
                pmc = f["parent_merge_commit"]
                own = f"{pmc}^1..{r}"
                f["brought_parent"], f["commits"], f["behind_parent"] = count(own), commits(own), 0
                f["diff_parent"] = diff_summary(f"{pmc}^1", r)
                f["gh_diff_parent"] = github_commit_url(gh_url, pmc, parent)
            elif not f["merged"]:
                f["diff_main"] = diff_summary(main_ref, r)
                f["diff_parent"] = diff_summary(pref, r) if parent != "main" else None
                f["gh_diff_main"] = github_compare_url(gh_url, "main", b.name)
                f["gh_diff_parent"] = (github_compare_url(gh_url, parent, b.name)
                                       if parent != "main" else f["gh_diff_main"])
            else:
                f["diff_main"] = diff_summary(f"{f['merge_commit']}^1", r)
                f["diff_parent"] = None
                f["gh_diff_main"] = github_commit_url(gh_url, f["merge_commit"])
                f["gh_diff_parent"] = None
        else:
            f["merged_into_parent"] = False
            f["commits"] = commits(r)[:15]
            f["diff_main"] = f["diff_parent"] = None
            f["gh_diff_main"] = f["gh_diff_parent"] = None
        if f["merged"] and f["pid"]:
            # Once merged, parent..branch is empty: count what the branch brought into main instead.
            own = f"{f['merge_commit']}^1..{r}"
            f["brought"], f["commits"], f["behind_parent"] = count(own), commits(own), 0
        facts.append(f)
    add_merged_into(facts, by_id)
    add_merged_leaf(facts)
    check_merge_facts(facts)
    return facts


def check_merge_facts(facts: list[dict]) -> None:
    """Build-time self-check: a branch shown as merged into main (or into its parent) has the merge
    commit that brought it in, and a tip on main's first-parent line (a branch just cut from main, or
    a fast-forward) is never shown as merged into main. Raises AssertionError on a violation, so the
    page is not written."""
    main_line = set(git("rev-list", "--first-parent", required_ref("main")).splitlines())
    for f in facts:
        name = f["b"].name
        if f["merged"]:
            assert f["merge_commit"], f"{name}: shown as merged into main without a merge commit"
        if f.get("merged_into_parent"):
            assert f["parent_merge_commit"], f"{name}: shown as merged into its parent without a merge commit"
        if name != "main" and git("rev-parse", ref(name)) in main_line:
            assert not f["merged"] and not f.get("merged_leaf"), (
                f"{name}: tip is on main's first-parent line but shown as merged into main")


def add_merged_leaf(facts: list[dict]) -> None:
    """Set f["merged_leaf"]: the branch is merged into main and no branch on the page that is not
    merged into main hangs off it through parent links (f["pid"], the listed parent or its nearest
    available ancestor). Such a branch is finished work, folded into the tree's "Merged into main"
    group. main itself is never a merged leaf. For merged leaves, f["merge_time"] is the committer
    time of the merge commit that brought the branch into main; it orders the group."""
    pid = {f["b"].id: f["pid"] for f in facts}
    held: set[str] = set()  # branches with an unmerged descendant
    for f in facts:
        if f["b"].id == "main" or f["merged"]:
            continue
        p = f["pid"]
        while p and p not in held:
            held.add(p)
            p = pid.get(p)
    for f in facts:
        f["merged_leaf"] = f["merged"] and f["b"].id not in held
        if f["merged_leaf"]:
            f["merge_time"] = int(git("log", "-1", "--format=%ct", f["merge_commit"]))


def merged_group(facts: list[dict]) -> list[dict]:
    """The merged leaves in display order: by name prefix (the part before the first "/"), then by
    merge_time, oldest first, then by name."""
    return sorted((f for f in facts if f.get("merged_leaf")),
                  key=lambda f: (f["b"].name.split("/", 1)[0], f["merge_time"], f["b"].name))


def add_merged_into(facts: list[dict], by_id: dict[str, Branch]) -> None:
    """Set f["merged_into"] (target id), its name and the merge commit and date, when a branch was
    merged into another mapped branch that is neither main nor its own parent.

    An explicit Branch.merged_into wins. Without it the target is detected (detect_merged_into).
    Branches merged into main or into their parent already show that merge, so they are skipped. This
    also keeps detection from crediting a branch that reached a sibling only through main: for example
    docs/spec was cut from main after fix/newcomer-docs was merged there, so merging docs/spec into
    feat/phase1-pipeline carried fix/newcomer-docs along with it.
    """
    present = {f["b"].id: f for f in facts}
    for f in facts:
        b = f["b"]
        if b.id == "main" or f["merged"] or f.get("merged_into_parent"):
            continue
        tid = b.merged_into
        if tid is not None:
            if tid not in by_id:
                print(f"warning: {b.name}: merged_into {tid!r} is not a BRANCHES id; ignored", file=sys.stderr)
                continue
            if tid not in present:
                continue
        else:
            tid = detect_merged_into(f, facts)
            if tid is None:
                continue
        r, tref = ref(b.name), ref(by_id[tid].name)
        if subprocess.run(["git", "merge-base", "--is-ancestor", r, tref], cwd=REPO).returncode != 0:
            print(f"warning: {b.name}: listed as merged into {by_id[tid].name}, but its tip is not in that "
                  "branch; no merge edge drawn", file=sys.stderr)
            continue
        f["merged_into"], f["merged_into_name"] = tid, by_id[tid].name
        f["into_commit"], f["into_date"] = merge_into(r, tref)


def detect_merged_into(f: dict, facts: list[dict]) -> str | None:
    """The one other mapped branch this branch was merged into, or None.

    Rule: a candidate is any other BRANCHES entry, except main and this branch's own parent, whose
    first-parent line has a merge commit with a non-first parent that is this branch's tip or has it
    as an ancestor. Only the candidate's own part of that line is searched (the commits not reachable
    from the candidate's parent), so a merge is not also credited to every branch built on top of it.
    Exactly one candidate: return it. Zero or several: return None, and nothing is drawn.
    """
    r = ref(f["b"].name)
    found = []
    for c in facts:
        cid = c["b"].id
        if cid in ("main", f["b"].id, f["pid"]) or not c["pid"]:
            continue
        own = git("rev-list", "--first-parent", "--merges", "--parents", c["ref"], f"^{c['parent_ref']}")
        for line in own.splitlines():
            _h, p1, *others = line.split()
            if brings(r, p1, others):
                found.append(cid)
                break
    return found[0] if len(found) == 1 else None


def is_ancestor(a: str, b: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", a, b], cwd=REPO).returncode == 0


def brings(r: str, p1: str, others: list[str]) -> bool:
    """True when a merge with first parent p1 and other parents `others` brought r in: r is in one
    of the other parents and was not already in p1. A tip on the target's own first-parent line is
    already in p1 of every later merge, so no merge brings it."""
    return any(is_ancestor(r, p) for p in others) and not is_ancestor(r, p1)


def merge_into(r: str, target: str) -> tuple[str | None, str | None]:
    """The merge commit on target's first-parent line that brought r in, and its date. (None, None)
    when there is none: r is not in target, or reached it only along target's own first-parent line
    (a branch just cut from target, or a fast-forward)."""
    out = git("log", "--first-parent", "--merges", "--reverse", "--format=%h %ad %P", "--date=short", target)
    for line in out.splitlines():
        h, d, p1, *others = line.split()
        if brings(r, p1, others):
            return h, d
    return None, None


def sub_branches(facts: list[dict]) -> list[dict]:
    """Side lines merged into a mapped branch whose own branch no longer exists.

    Found from merge commits on each mapped branch's first-parent line. Merges of mapped branches
    are left out. Successive merges that continue the same side line are grouped as one sub-branch.
    """
    mapped = [f for f in facts if f["b"].id != "main"]
    names = {f["b"].name for f in facts}
    tips = {git("rev-parse", ref(f["b"].name)) for f in facts}
    first_parent = {f["b"].id: set(git("rev-list", "--first-parent", ref(f["b"].name)).splitlines()) for f in mapped}
    # A merge on main's own first-parent line was merged into main, even when a mapped branch was
    # later fast-forwarded through it; never attribute it to that branch.
    main_line = set(git("rev-list", "--first-parent", required_ref("main")).splitlines())
    refs = [ref(f["b"].name) for f in mapped]
    out = git("log", "--merges", "--reverse", "--format=%H%x1f%h%x1f%ad%x1f%P%x1f%s", "--date=short", *refs)
    groups: list[dict] = []
    seen: set[str] = set()
    for line in out.splitlines():
        full, h, d, parents, subj = line.split("\x1f", 4)
        if full in seen:
            continue
        seen.add(full)
        p1, p2 = parents.split()[:2]
        named = re.match(r"Merge (?:branch )?'?([\w.-]+/[\w./-]+?)'?(?:\s|$)", subj)
        name = named[1] if named else None
        src_word = re.match(r"Merge (?:branch )?'?([\w./-]+?)'?(?:\s|$)", subj)
        src_name = src_word[1] if src_word else None
        if p2 in tips or (src_name and src_name in names) or full in main_line:
            continue
        owner = next((f for f in mapped if full in first_parent[f["b"].id]), None)
        if owner is None:
            continue
        base = git("merge-base", p1, p2)
        side = commits(f"{p1}..{p2}")
        if not side:
            continue
        merge = {"hash": h, "date": d, "subject": subj}
        g = next((g for g in groups if g["owner"] == owner["b"].id and g["tip"] == base), None)
        if g:
            g["commits"] = side + g["commits"]
            g["merges"].append(merge)
            g["tip"] = p2
            g["name"] = g["name"] or name
        else:
            groups.append({"owner": owner["b"].id, "owner_name": owner["b"].name, "tip": p2,
                           "fork": git("rev-parse", "--short", base), "name": name,
                           "commits": side, "merges": [merge]})
    for g in groups:
        first = g["commits"][-1]["hash"]
        g["id"] = "sub-" + first
        g["name"] = g["name"] or SUB_NAMES.get(first) or f"unnamed side line from {first}"
        g["dates"] = (g["commits"][-1]["date"], g["merges"][-1]["date"])
    return groups


def unmapped_branches() -> list[str]:
    known = {b.name for b in BRANCHES}
    local = git("for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()
    remote = [r.removeprefix("origin/") for r in
              git("for-each-ref", "--format=%(refname:short)", "refs/remotes/origin").splitlines()
              if r != "origin/HEAD" and r != "origin"]
    return sorted((set(local) | set(remote)) - known)


def module_facts() -> dict[str, dict]:
    content = required_ref(CONTENT_REF)
    chain = [ref(b.name) for b in BRANCHES if b.name != "main" and ref(b.name)]
    out = {}
    for steps in (PIPELINE_STEPS, PIPELINE_SIDE, PIPELINE_SUPPORT):
        for key, mod, _, _ in steps:
            path = f"src/absdataapi/{mod}"
            src = show(content, path)
            doc = ""
            if src:
                try:
                    doc = ast.get_docstring(ast.parse(src)) or ""
                except SyntaxError:
                    doc = ""
            first = next((n for n in chain if show(n, path) is not None), None)
            first = first.removeprefix("origin/") if first else None
            out[key] = {"path": path, "doc": doc, "since": first, "lines": len(src.splitlines()) if src else 0}
    return out


def dataflow_facts() -> list[dict]:
    content = required_ref(CONTENT_REF)
    text = show(content, "config/dataflows.yaml") or ""
    dicts = set(git("ls-tree", "--name-only", f"{content}:config/data-dict", check=False).split())
    typed = show(content, "src/absdataapi/typedview.py") is not None
    q = "[\"']?"  # a YAML key may be bare, single- or double-quoted

    def unq(v: str) -> str:
        """A YAML scalar without its quotes and trailing comment."""
        v = v.strip()
        m = re.match(r"""^(?:"((?:[^"\\]|\\.)*)"|'((?:[^']|'')*)')\s*(?:#.*)?$""", v)
        if m:
            return m[1] if m[1] is not None else m[2].replace("''", "'")
        return re.sub(r"\s+#.*$", "", v).strip()

    if re.search(r"(?m)^  - \{", text):
        raise SystemExit("error: config/dataflows.yaml uses flow-style entries; this script reads block style only")
    flows = []
    blocks = re.split(rf"(?m)^  - {q}name{q}:[ \t]*", text)[1:]
    if not blocks:
        raise SystemExit("error: no dataflow entries parsed from config/dataflows.yaml; update dataflow_facts()")
    for block in blocks:
        name = unq(block.split("\n", 1)[0])

        def get(k: str, block: str = block, name: str = name) -> str:
            m = re.search(rf"(?m)^    {q}{k}{q}:[ \t]*(\S.*)$", block)
            if not m:
                raise SystemExit(f"error: dataflow {name} has no {k} in config/dataflows.yaml")
            return unq(m[1])

        def has(k: str, block: str = block) -> bool:
            return re.search(rf"(?m)^    {q}{k}{q}:", block) is not None

        flows.append({
            "name": name, "id": get("id"), "version": get("version"), "freq": get("frequency"),
            "series": len(re.findall(rf"(?m)^      - {q}key{q}:", block)),
            "series_list": [
                {"key": unq(m[1]),
                 "desc": unq((re.search(rf"(?m)^        {q}description{q}:[ \t]*(\S.*)$", m[2]) or [None, ""])[1]),
                 "start": unq((re.search(rf"(?m)^        {q}start_period{q}:[ \t]*(\S.*)$", m[2]) or [None, "?"])[1]),
                 "end": unq((re.search(rf"(?m)^        {q}end_period{q}:[ \t]*(\S.*)$", m[2]) or [None, "?"])[1])}
                for m in re.finditer(rf"(?m)^      - {q}key{q}:[ \t]*(\S.*)$((?:\n(?!      - |    \S).*)*)", block)
            ],
            "pinned": has("pinned_structure"), "base": has("base_invariant"),
            "revisions": has("revisions"), "cadence": has("release_cadence"),
            "typed": typed, "dict": f"{name}.yaml" in dicts,
        })
    return flows


def md_inline(s: str) -> str:
    """Escape, then render `code`, **bold** and *italic*. Drops Markdown links to their text."""
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = html.escape(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![*\w])\*([^*]+)\*(?!\w)", r"<em>\1</em>", s)
    return s


def open_questions() -> dict[str, list[tuple[str, str, str]]]:
    out: dict[str, list] = {"spec": [], "prototype": [], "spec_closed": []}
    spec = show(required_ref(SPEC_REF), SPEC_PATH) or ""
    sec = spec.split("## 12. Open questions", 1)
    if len(sec) == 2:
        for line in sec[1].splitlines():
            m = re.match(r"^\| (Q\d+) \| (.+?) \| (.+?) \|$", line)
            if m:
                default = SPEC_DEFAULTS.get(m[1])
                out["spec"].append(("Spec " + m[1], md_inline(m[2]), default or md_inline(m[3])))
        out["spec_closed"] = [md_inline(c) for c in re.findall(r"(?m)^(Q\d+ \(.*?\) is closed:.*)$", sec[1])]
    proto = show(required_ref(CONTENT_REF), PROTOTYPE_PATH) or ""
    sec = re.split(r"(?m)^## 6\. Open questions.*$", proto, maxsplit=1)
    if len(sec) == 2:
        body = re.split(r"(?m)^## ", sec[1], maxsplit=1)[0]
        for m in re.finditer(r"(?m)^(\d+)\. (.+)$", body):
            if "*Decided" in m[2]:
                continue
            title, _, rest = m[2].partition("** ")
            out["prototype"].append((f"Prototype Q{m[1]}", md_inline(title + "**" if rest else m[2]), md_inline(rest)))
    return out


# ---------------------------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------------------------

E = html.escape


GROUP_ID = "merged-group"
GROUP_LABEL = "Merged into main"
TREE_IDS = {(False, False): "tree", (True, False): "tree-full", (False, True): "tree-m", (True, True): "tree-full-m"}


def group_info(leaves: list[dict]) -> dict:
    """The "Merged into main" summary row: how many merged leaves, and how many of each kind
    (most first, then by kind name)."""
    kinds: dict[str, int] = {}
    for f in leaves:
        kinds[f["b"].kind] = kinds.get(f["b"].kind, 0) + 1
    kinds = dict(sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0])))
    return {"id": GROUP_ID, "label": GROUP_LABEL, "count": len(leaves), "kinds": kinds,
            "kind_text": " · ".join(f"{n} {k}" for k, n in kinds.items())}


def tree_rows(facts: list[dict], subs: list[dict], with_subs: bool, expanded: bool) -> list[tuple[str, dict, str, str | None]]:
    """The tree's rows in display order, as (row id, fact or sub or group, row kind, drawn parent).

    Active branches keep their BRANCHES order. Merged leaves (see add_merged_leaf) follow as one
    "Merged into main" row under main, and, when expanded, the leaves under that row in
    merged_group() order. Sub-branches follow their owner, so those of a merged leaf show only
    while the group is expanded."""
    leaves = merged_group(facts)
    leaf_ids = {f["b"].id for f in leaves}

    def own_subs(oid: str) -> list:
        return [(g["id"], g, "sub", oid) for g in subs if g["owner"] == oid] if with_subs else []

    rows: list[tuple[str, dict, str, str | None]] = []
    for f in facts:
        if f["b"].id in leaf_ids:
            continue
        rows.append((f["b"].id, f, "branch", f["pid"]))
        rows.extend(own_subs(f["b"].id))
    if leaves:
        rows.append((GROUP_ID, group_info(leaves), "grp", "main"))
        if expanded:
            for f in leaves:
                rows.append((f["b"].id, f, "branch", GROUP_ID))
                rows.extend(own_subs(f["b"].id))
    return rows


def render_tree(facts: list[dict], subs: list[dict], with_subs: bool, expanded: bool) -> str:
    rows = tree_rows(facts, subs, with_subs, expanded)
    pos, depth = {}, {}
    for i, (rid, x, rk, pid) in enumerate(rows):
        depth[rid] = 0 if not pid else depth.get(pid, 0) + 1
        pos[rid] = (20 + depth[rid] * 30, 30 + i * 54)
    height = 30 + len(rows) * 54
    sid = TREE_IDS[(with_subs, expanded)]
    label = ("Branch dependency tree" + (" with sub-branches" if with_subs else "")
             + (", merged branches shown" if expanded else ", merged branches folded"))
    parts = [f'<svg id="{sid}" class="tree-svg" viewBox="0 0 540 {height}" xmlns="http://www.w3.org/2000/svg" '
             f'role="group" aria-label="{label}">']
    if any(rk == "branch" and x.get("merged_into") and x["merged_into"] in pos for _, x, rk, _ in rows):
        parts.append(f'<defs><marker id="{sid}-arrow" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="6" '
                     'markerHeight="6" orient="auto"><path class="marrow" d="M0 0 L6 3 L0 6 z"/></marker></defs>')
    for rid, x, rk, pid in rows:
        if pid and pid in pos:
            (px, py), (cx, cy) = pos[pid], pos[rid]
            cls = ("edge sub" if rk == "sub" else
                   "edge merged" if rk == "grp" or x.get("merged") else "edge")
            parts.append(f'<path class="{cls}" data-to="{rid}" d="M{px} {py} V{cy} H{cx - 9}"/>')
    for rid, x, rk, _ in rows:
        tid = x.get("merged_into") if rk == "branch" else None
        if tid and tid in pos:
            # Dashed "merged into" edge: out of the branch's dot towards the target, along a lane just
            # left of both dots, then diagonally into the target's dot from above or below, so it never
            # runs along a solid parent edge (those enter a dot from the left). Parent edges are unchanged.
            (cx, cy), (tx, ty) = pos[rid], pos[tid]
            lane, s = min(cx, tx) - 12, (1 if ty > cy else -1)
            when = f" by {x['into_commit']} on {x['into_date']}" if x.get("into_commit") else ""
            parts.append(f'<path class="medge" data-from="{rid}" data-into="{tid}" marker-end="url(#{sid}-arrow)" '
                         f'd="M{cx - 6} {cy + 7 * s} L{lane} {cy + 14 * s} V{ty - 12 * s} L{tx - 7} {ty - 8 * s}"><title>{E(x["b"].name)} merged into '
                         f'{E(x["merged_into_name"])}{when}</title></path>')
    for rid, x, rk, _ in rows:
        cx, cy = pos[rid]
        if rk == "grp":
            parts.append(render_group_row(x, cx, cy, expanded))
            continue
        if rk == "sub":
            n = len(x["commits"])
            meta = f"merged into {x['owner_name']} · {n} commit{'s' if n != 1 else ''} · {x['dates'][1][5:]}"
            name, cls, mcls = x["name"], "node sub", "meta"
            dot = f'<circle class="subdot" cx="{cx}" cy="{cy}" r="7"/>'
        else:
            b = x["b"]
            name, mcls = b.name, "meta" + vol(" local" if x["status_kind"] == "local" else "")
            cls = "node merged" if x["merged"] else "node"
            if x["merged"]:
                when = f" on {x['merge_date'][5:]}" if x["merge_date"] else ""
                meta = f"✓ merged into main{when} · {x.get('brought', 0)} commits now in main"
                mcls = "meta ok"
                dot = (f'<circle cx="{cx}" cy="{cy}" r="9" fill="var(--{b.kind})"/>'
                       f'<path class="tick" d="M{cx - 4} {cy} l3 3 l5 -6"/>')
            else:
                if x["pid"]:
                    if x.get("merged_into_parent"):
                        when = f" on {x['parent_merge_date'][5:]}" if x.get("parent_merge_date") else ""
                        bp = x.get("brought_parent", 0)
                        meta = f"✓ merged into {x['parent_name']}{when}" + (f" · {bp} commits" if bp else "")
                    else:
                        meta = f"+{x['ahead_parent']} · {x['date'][5:]} · {x['status']}"
                else:
                    inc = [f["b"].name for f in facts if f.get("merged")]
                    meta = f"{vol(x['tip'])} · base" + (f" · includes {', '.join(inc)}" if inc else "")
                dot = f'<circle cx="{cx}" cy="{cy}" r="9" fill="var(--{b.kind})"/>'
        # Hit area hugs the label (monospace: ~0.6em per char) so blank space to the right of a
        # short branch name does not highlight that row.
        label_w = max(len(name) * 8.1, len(unvol(meta)) * 6.9)
        hit_w = min(540 - cx + 10, round(16 + 18 + label_w + 10))
        parts.append(
            f'<g class="{cls}" tabindex="0" role="button" data-id="{rid}" aria-label="{E(name)}">'
            f'<rect class="hit" x="{cx - 16}" y="{cy - 18}" width="{vol(hit_w)}" height="44" rx="6"/>'
            f'{dot}<text class="name" x="{cx + 18}" y="{cy + 4}">{E(name)}</text>'
            f'<text class="{mcls}" x="{cx + 18}" y="{cy + 20}">{E(meta)}</text></g>')
    parts.append("</svg>")
    return "".join(parts)


def render_group_row(g: dict, cx: int, cy: int, expanded: bool) -> str:
    """The "Merged into main (N)" row: a button that folds or unfolds the merged leaves."""
    name = f"{g['label']} ({g['count']})"
    meta = g["kind_text"] + (" · click to fold" if expanded else " · click to show")
    caret = (f'M{cx - 4} {cy - 2} l4 4 l4 -4' if expanded else f'M{cx - 2} {cy - 4} l4 4 l-4 4')
    label_w = max(len(name) * 8.1, len(meta) * 6.9)
    hit_w = min(540 - cx + 10, round(16 + 18 + label_w + 10))
    kinds = ", ".join(f"{n} {k}" for k, n in g["kinds"].items())
    return (f'<g class="grp{" open" if expanded else ""}" tabindex="0" role="button" data-id="{g["id"]}" '
            f'aria-expanded="{"true" if expanded else "false"}" aria-controls="tree-wrap" '
            f'aria-label="{E(name)}: {E(kinds)}. {"Fold" if expanded else "Show"} them.">'
            f'<rect class="hit" x="{cx - 16}" y="{cy - 18}" width="{hit_w}" height="44" rx="6"/>'
            f'<circle class="gdot" cx="{cx}" cy="{cy}" r="9"/><path class="caret" d="{caret}"/>'
            f'<text class="name" x="{cx + 18}" y="{cy + 4}">{E(name)}</text>'
            f'<text class="meta" x="{cx + 18}" y="{cy + 20}">{E(meta)}</text></g>')


def render_sub_card(g: dict, facts_by_id: dict[str, dict]) -> str:
    merges = "".join(f'<li><code>{m["hash"]}</code> <span class="d">{m["date"]}</span> {E(m["subject"])}</li>'
                     for m in g["merges"])
    rows = "".join(f'<li><code>{c["hash"]}</code> <span class="d">{c["date"]}</span> {E(c["subject"])}</li>'
                   for c in g["commits"])
    owner = f'<a href="#{g["owner"]}" data-go="{g["owner"]}">{E(g["owner_name"])}</a>'
    n = len(g["commits"])
    return (
        f'<article class="card subcard" id="b-{g["id"]}" data-id="{g["id"]}" style="--c: var(--muted)">'
        f'<div class="head"><span class="name">{E(g["name"])}</span><span class="tag">{g["dates"][1]}</span>'
        '<span class="tag">sub-branch</span><span class="tag">merged, branch deleted</span></div>'
        f'<p class="purpose">A side line used while building {owner}. Its work was merged in and the branch '
        'itself no longer exists; only its commits remain, inside the parent branch.</p>'
        f'<h4>Merged by</h4><ul>{merges}</ul>'
        f'<dl class="facts"><dt>Merged into</dt><dd>{owner}</dd>'
        f'<dt>Forked from</dt><dd><code>{g["fork"]}</code></dd>'
        f'<dt>Commits</dt><dd>{n}, {g["dates"][0]} to {g["dates"][1]}</dd>'
        f'<dt>Look at it</dt><dd><code>git log --oneline {g["fork"]}..{g["commits"][0]["hash"]}</code></dd></dl>'
        f'<details><summary>Commits ({n})</summary><ol class="commits">{rows}</ol></details>'
        "</article>")


STATUS_LABEL = {
    "A": "Added",
    "M": "Modified",
    "D": "Deleted",
    "R": "Renamed",
    "C": "Copied",
    "T": "Type changed",
}


def fmt_diff_stat(d: dict | None, *, compact: bool = False, html_spans: bool = True) -> str:
    if d is None:
        return '<span class="d">—</span>' if html_spans else "—"
    if d["count"] == 0:
        return '<span class="d">no file changes</span>' if html_spans else "no file changes"
    n = d["count"]
    head = f"{n}f" if compact else f"{n} file{'s' if n != 1 else ''}"
    line_parts: list[str] = []
    if d["added"]:
        line_parts.append(f'<span class="diff-add">+{d["added"]:,}</span>' if html_spans else f'+{d["added"]:,}')
    if d["deleted"]:
        line_parts.append(f'<span class="diff-del">-{d["deleted"]:,}</span>' if html_spans else f'-{d["deleted"]:,}')
    groups: list[str] = [head]
    if line_parts:
        groups.append(" ".join(line_parts))
    if d["binary"]:
        btxt = f"{d['binary']} bin" if compact else f"{d['binary']} binary"
        groups.append(f'<span class="d">{btxt}</span>' if html_spans else btxt)
    if len(groups) == 1:
        groups.append('<span class="d">±0</span>' if html_spans else "±0")
    return (" " if compact else ", ").join(groups)


def gh_link(url: str | None, label: str, title: str, *, sep: str = " ") -> str:
    if not url:
        return ""
    return (f'{sep}<a class="gh-link" href="{E(url)}" target="_blank" rel="noopener" '
            f'title="{E(title)}" aria-label="{E(title)}">{E(label)}</a>')


def render_diff_details(title: str, d: dict | None, cmd: str) -> str:
    if not d or d["count"] == 0:
        return ""
    summary = fmt_diff_stat(d, html_spans=False)
    rows = []
    for item in d["files"]:
        st = item["status"]
        st_cls = {"A": "st-a", "D": "st-d", "R": "st-r", "C": "st-r"}.get(st, "st-m")
        if item["binary"]:
            stat = '<span class="d">binary</span>'
        else:
            parts = []
            if item["added"]:
                parts.append(f'<span class="diff-add">+{item["added"]:,}</span>')
            if item["deleted"]:
                parts.append(f'<span class="diff-del">-{item["deleted"]:,}</span>')
            stat = " ".join(parts) or '<span class="d">±0</span>'
        rows.append(
            f'<li><span class="st {st_cls}" title="{E(STATUS_LABEL.get(st, st))}">{E(st)}</span>'
            f'<code class="fpath">{E(item["path"])}</code>'
            f'<span class="fstat">{stat}</span></li>'
        )
    return (
        f'<details><summary>{E(title)} ({E(summary)})</summary>'
        f'<p class="diff-cmd"><code>{E(cmd)}</code></p>'
        f'<ul class="diff-files">{"".join(rows)}</ul></details>'
    )


def render_card(f: dict, facts_by_id: dict[str, dict]) -> str:
    b = f["b"]
    kids = [x["b"] for x in facts_by_id.values() if x["pid"] == b.id]
    link = lambda bid: f'<a href="#{bid}" data-go="{bid}">{E(facts_by_id[bid]["b"].name)}</a>'  # noqa: E731
    date = f["date"] if f["pid"] else vol(f["date"])
    tags = f'<span class="tag">{date}</span><span class="tag">{KIND_LABEL[b.kind]}</span>'
    if b.id != "main":
        tags += f'<span class="tag {vol("warn" if f["status_kind"] == "local" else "")}">{E(f["status"])}</span>'
    done = "".join(f"<li>{x}</li>" for x in b.done)
    nxt = "".join(f"<li>{x}</li>" for x in b.next)
    moved = ' <span class="tag warn">listed parent not found</span>' if f["reparented"] else ""
    dl = [f"<dt>Parent</dt><dd>{link(f['pid']) if f['pid'] else '—'}{moved}</dd>",
          f"<dt>Built on by</dt><dd>{', '.join(link(k.id) for k in kids) or 'nothing'}</dd>"]
    if f["pid"]:
        warn = ""
        behind = f", {vol(f['behind_parent'])} behind parent" if f["behind_parent"] else ""
        if f.get("merged"):
            dl.append(f"<dt>Commits</dt><dd>{f.get('brought', 0)} brought into main; "
                      f"{f['ahead_parent']} not yet in main</dd>")
            if f.get("diff_main"):
                gh = gh_link(f.get("gh_diff_main"), "GitHub commit ↗",
                             f"View merge commit {f['merge_commit']} on GitHub", sep=" · ")
                dl.append(f"<dt>Diff brought in</dt><dd>{fmt_diff_stat(f['diff_main'])}{gh}</dd>")
        elif f.get("merged_into_parent"):
            dl.append(f"<dt>Commits</dt><dd>{f.get('brought_parent', 0)} brought into {E(f['parent_name'])}; "
                      f"{f['ahead_main']} ahead of main</dd>")
            same_as_main = f.get("diff_parent") is not None and f["diff_parent"] == f.get("diff_main")
            if f.get("diff_parent") is not None and not same_as_main:
                gh_p = (gh_link(f.get("gh_diff_parent"), "GitHub commit ↗",
                                f"View merge commit {f['parent_merge_commit']} on GitHub", sep=" · ")
                        if f["diff_parent"]["count"] else "")
                dl.append(f"<dt>Diff brought into parent</dt><dd>{fmt_diff_stat(f['diff_parent'])}{gh_p}</dd>")
            if f.get("diff_main") is not None:
                note = f' <span class="d">(same as brought into {E(f["parent_name"])})</span>' if same_as_main else ""
                gh_m = (gh_link(f.get("gh_diff_main"), "GitHub diff ↗",
                                f"Compare main...{b.name} on GitHub", sep=" · ")
                        if f["diff_main"]["count"] else "")
                dl.append(f"<dt>Diff vs main</dt><dd>{fmt_diff_stat(f['diff_main'])}{note}{gh_m}</dd>")
        else:
            dl.append(f"<dt>Commits</dt><dd>{f['ahead_parent']} on top of parent{behind}, "
                      f"{f['ahead_main']} ahead of main{warn}</dd>")
            same_as_main = f.get("diff_parent") is not None and f["diff_parent"] == f.get("diff_main")
            if f.get("diff_parent") is not None and not same_as_main:
                gh_p = (gh_link(f.get("gh_diff_parent"), "GitHub diff ↗",
                                f"Compare {f['parent_name']}...{b.name} on GitHub", sep=" · ")
                        if f["diff_parent"]["count"] else "")
                dl.append(f"<dt>Diff vs parent</dt><dd>{fmt_diff_stat(f['diff_parent'])}{gh_p}</dd>")
            if f.get("diff_main") is not None:
                note = f' <span class="d">(same as vs {E(f["parent_name"])})</span>' if same_as_main else ""
                gh_m = (gh_link(f.get("gh_diff_main"), "GitHub diff ↗",
                                f"Compare main...{b.name} on GitHub", sep=" · ")
                        if f["diff_main"]["count"] else "")
                dl.append(f"<dt>Diff vs main</dt><dd>{fmt_diff_stat(f['diff_main'])}{note}{gh_m}</dd>")
    if f.get("merged"):
        mc = f" by <code>{f['merge_commit']}</code> on {f['merge_date']}" if f["merge_commit"] else ""
        dl.insert(0, f'<dt>Status</dt><dd class="okline">✓ Merged into main{mc}</dd>')
    elif f.get("merged_into_parent"):
        pmc = f" by <code>{f['parent_merge_commit']}</code> on {f['parent_merge_date']}" if f.get("parent_merge_commit") else ""
        dl.insert(0, f'<dt>Status</dt><dd class="okline">✓ Merged into <code>{E(f["parent_name"])}</code>{pmc}</dd>')
    elif f.get("merged_into"):
        imc = f" by <code>{f['into_commit']}</code> on {f['into_date']}" if f.get("into_commit") else ""
        dl.insert(0, f'<dt>Status</dt><dd class="okline">✓ Merged into {link(f["merged_into"])}{imc} '
                     '<span class="d">(dashed arrow in the tree)</span></dd>')
    tip = f"<code>{f['tip']}</code> · {f['date']}"
    dl.append(f"<dt>Tip</dt><dd>{tip if f['pid'] else vol(tip)}</dd>")
    if f["pid"]:
        dl.append(f"<dt>Check out</dt><dd><code>git switch {E(b.name)}</code><br>"
                  "<span class=\"d\">If git says it is already used by another worktree, open that folder "
                  "instead: <code>git worktree list</code>.</span></dd>")
    merge_tag = '<span class="tag">merge</span> '
    rows = "".join(
        f'<li><code>{c["hash"]}</code> <span class="d">{c["date"]}</span> '
        f'{merge_tag if c["merge"] else ""}{E(c["subject"])}</li>'
        for c in f["commits"])
    if not f["pid"]:
        rows = vol(rows)  # main's latest commits roll forward on every push
    label = "Commits on this branch" if f["pid"] else "Latest commits"
    diff_blocks = ""
    if f["pid"]:
        if f.get("merged") and f.get("merge_commit"):
            diff_blocks += render_diff_details(
                "Files brought into main",
                f.get("diff_main"),
                f"git diff --stat {f['merge_commit']}^1...{b.name}",
            )
        elif f.get("merged_into_parent"):
            if f.get("parent_merge_commit") and f.get("diff_parent") is not None and f["diff_parent"] != f.get("diff_main"):
                diff_blocks += render_diff_details(
                    f"Files brought into {f['parent_name']}",
                    f["diff_parent"],
                    f"git diff --stat {f['parent_merge_commit']}^1...{b.name}",
                )
            diff_blocks += render_diff_details(
                "Changed files vs main",
                f.get("diff_main"),
                f"git diff --stat main...{b.name}",
            )
        elif not f.get("merged"):
            if f.get("diff_parent") is not None and f["diff_parent"] != f.get("diff_main"):
                diff_blocks += render_diff_details(
                    f"Changed files vs {f['parent_name']}",
                    f["diff_parent"],
                    f"git diff --stat {f['parent_name']}...{b.name}",
                )
            diff_blocks += render_diff_details(
                "Changed files vs main",
                f.get("diff_main"),
                f"git diff --stat main...{b.name}",
            )
    return (
        f'<article class="card" id="b-{b.id}" data-id="{b.id}" style="--c: var(--{b.kind})">'
        f'<div class="head"><span class="name">{E(b.name)}</span>{tags}</div>'
        f'<p class="purpose">{b.purpose}</p>'
        f'<h4>Done</h4><ul>{done}</ul>'
        + (f'<h4>Next and open</h4><ul class="next">{nxt}</ul>' if nxt else "")
        + f'<dl class="facts">{"".join(dl)}</dl>'
        + diff_blocks
        + f'<details><summary>{label} ({len(f["commits"]) if f["pid"] else vol(len(f["commits"]))})</summary>'
        f'<ol class="commits">{rows}</ol></details>'
        "</article>")


def render_summary_rows(facts: list[dict]) -> str:
    out = []
    for f in facts:
        b = f["b"]
        if not f["pid"]:
            continue
        cls = vol(' class="warn"' if f["status_kind"] == "local" else "")
        status = f["status"] + (
            f" ({f['brought']} commits)" if f.get("brought")
            else f" ({f['brought_parent']} commits)" if f.get("brought_parent")
            else ""
        )
        if f.get("merged"):
            dp_cell = '<span class="d">—</span>'
            dm = f.get("diff_main")
            if dm and dm["count"]:
                gh_m = gh_link(f.get("gh_diff_main"), "↗",
                               f"View merge commit {f['merge_commit']} on GitHub", sep="")
                dm_cell = (f'<span class="d" title="Brought into main">brought: '
                           f'{E(fmt_diff_stat(dm, compact=True, html_spans=False))}</span>{gh_m}')
            else:
                dm_cell = '<span class="d">—</span>'
        elif f.get("merged_into_parent"):
            dp = f.get("diff_parent")
            if dp and dp["count"]:
                gh_p = gh_link(f.get("gh_diff_parent"), "↗",
                               f"View merge commit {f['parent_merge_commit']} on GitHub", sep="")
                dp_cell = (f'<span class="d" title="Brought into {E(f["parent_name"])}">brought: '
                           f'{E(fmt_diff_stat(dp, compact=True, html_spans=False))}</span>{gh_p}')
            else:
                dp_cell = '<span class="d">—</span>'
            dm = f.get("diff_main")
            gh_m = gh_link(f.get("gh_diff_main"), "↗",
                           f"Compare main...{b.name} on GitHub", sep="") if dm and dm["count"] else ""
            dm_cell = fmt_diff_stat(dm, compact=True) + gh_m
        else:
            dp = f["diff_parent"] if f.get("diff_parent") is not None else f.get("diff_main")
            gh_p = gh_link(f.get("gh_diff_parent"), "↗",
                           f"Compare {f['parent_name']}...{b.name} on GitHub", sep="") if dp and dp["count"] else ""
            dm = f.get("diff_main")
            gh_m = gh_link(f.get("gh_diff_main"), "↗",
                           f"Compare main...{b.name} on GitHub", sep="") if dm and dm["count"] else ""
            dp_cell = fmt_diff_stat(dp, compact=True) + gh_p
            dm_cell = fmt_diff_stat(dm, compact=True) + gh_m
        out.append(
            f'<tr data-id="{b.id}"><td><code>{E(b.name)}</code></td><td>{E(f["parent_name"])}</td>'
            f'<td class="num">{f["ahead_parent"]}</td><td class="num">{f["ahead_main"]}</td>'
            f'<td class="num diffcell">{dp_cell}</td><td class="num diffcell">{dm_cell}</td>'
            f'<td><code>{f["tip"]}</code></td><td>{f["date"]}</td><td{cls}>{E(status)}</td></tr>')
    return "".join(out)


def render_pipeline(mods: dict[str, dict]) -> str:
    # Main flow: two rows of boxes. Side flow: under the store step.
    bw, bh, gx = 150, 64, 22
    pos: dict[str, tuple[int, int]] = {}
    row1, row2 = PIPELINE_STEPS[:5], PIPELINE_STEPS[5:]
    for i, s in enumerate(row1):
        pos[s[0]] = (10 + i * (bw + gx), 20)
    for i, s in enumerate(row2):
        pos[s[0]] = (10 + (4 - i) * (bw + gx), 130)
    for i, s in enumerate(PIPELINE_SIDE):
        pos[s[0]] = (10 + (1 + i) * (bw + gx), 250)
    width = 10 + 5 * (bw + gx)
    parts = [f'<svg id="flow" viewBox="0 0 {width} 330" xmlns="http://www.w3.org/2000/svg" role="group" '
             'aria-label="Pipeline steps"><defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" '
             'markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" '
             'class="arrowhead"/></marker></defs>']

    def arrow(a: str, b: str, cls: str = "") -> None:
        (ax, ay), (bx, by) = pos[a], pos[b]
        if ay == by:
            x1, x2 = (ax + bw, bx) if bx > ax else (ax, bx + bw)
            parts.append(f'<path class="flow-edge {cls}" d="M{x1} {ay + bh / 2} H{x2}" marker-end="url(#arr)"/>')
        else:
            parts.append(f'<path class="flow-edge {cls}" d="M{ax + bw / 2} {ay + bh} V{by}" marker-end="url(#arr)"/>')

    keys = [s[0] for s in PIPELINE_STEPS]
    for a, b in zip(keys, keys[1:]):
        arrow(a, b)
    arrow("manifest", "snapshots", "side")
    side = [s[0] for s in PIPELINE_SIDE]
    for a, b in zip(side, side[1:]):
        arrow(a, b, "side")
    parts.append('<text class="lane" x="14" y="274">optional, after a</text>'
                 '<text class="lane" x="14" y="290">published run:</text>'
                 '<text class="lane" x="14" y="306">run --snapshot</text>'
                 '<text class="lane" x="14" y="322">(report only)</text>')
    for group, cls in ((PIPELINE_STEPS, "step"), (PIPELINE_SIDE, "step side")):
        for i, (key, mod, label, _) in enumerate(group):
            x, y = pos[key]
            num = f"{i + 1}. " if cls == "step" else ""
            missing = "" if mods[key]["doc"] else " missing"
            parts.append(
                f'<g class="{cls}{missing}" tabindex="0" role="button" data-mod="{key}" aria-controls="mods" '
                f'aria-pressed="false" aria-label="{E(label)}">'
                f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="8"/>'
                f'<text class="t1" x="{x + 12}" y="{y + 26}">{E(num + label)}</text>'
                f'<text class="t2" x="{x + 12}" y="{y + 46}">{E(mod)}</text></g>')
    parts.append("</svg>")
    return "".join(parts)


def render_module_cards(mods: dict[str, dict]) -> str:
    out = []
    for key, mod, label, summary in PIPELINE_STEPS + PIPELINE_SIDE + PIPELINE_SUPPORT:
        m = mods[key]
        since = f'first appears on <code>{E(m["since"])}</code>' if m["since"] else "not found on any branch"
        doc = "".join(f"<p>{md_inline(p)}</p>" for p in m["doc"].split("\n\n") if p.strip()) \
            or "<p><em>No module docstring.</em></p>"
        out.append(
            f'<article class="mod" id="m-{key}" data-mod="{key}">'
            f'<div class="head"><span class="name">{E(label)}</span><code>{E(m["path"])}</code></div>'
            f'<p class="purpose">{summary}</p>'
            f'<details><summary>Developer notes (module docstring, <code>{E(CONTENT_REF)}</code>)</summary>{doc}</details>'
            f'<p class="meta">{since}</p></article>')
    return "".join(out)


def yes(v: bool, text: str = "yes") -> str:
    return f'<td class="y">✓ {text}</td>' if v else '<td class="n">—</td>'


def render_coverage(flows: list[dict]) -> str:
    rows = []
    for f in flows:
        rows.append(
            f'<tr><td><code>{E(f["name"])}</code></td><td><code>{E(f["id"])}</code> {E(f["version"])}</td>'
            f'<td>{"Monthly" if f["freq"] == "M" else "Quarterly" if f["freq"] == "Q" else E(f["freq"])}</td>'
            f'<td class="num">{f["series"]}</td>'
            + yes(f["pinned"]) + yes(f["base"]) + yes(f["revisions"]) + yes(f["typed"]) + yes(f["dict"], "exists")
            + "</tr>")
    return "".join(rows)


def render_series(flows: list[dict]) -> str:
    rows = []
    for f in flows:
        for i, x in enumerate(f["series_list"]):
            first = f'<td rowspan="{len(f["series_list"])}"><code>{E(f["name"])}</code></td>' if i == 0 else ""
            rows.append(f'<tr>{first}<td>{E(x["desc"])}</td><td><code>{E(x["key"])}</code></td>'
                        f'<td>{E(x["start"])}</td><td>{E(x["end"])}</td></tr>')
    return "".join(rows)


def render_timeline() -> str:
    out = []
    for h, title, text in TIMELINE:
        if not exists(h):
            continue
        d = git("log", "-1", "--format=%ad", "--date=short", h)
        refs = [x.removeprefix("origin/") for x in
                git("branch", "-a", "--contains", h, "--format=%(refname:short)").splitlines()]
        where = "main" if "main" in refs else next((b.name for b in BRANCHES if b.name in refs), refs[0] if refs else "?")
        out.append(f'<li><span class="when">{d}</span><div><strong>{E(title)}</strong> '
                   f'<code>{h}</code> <span class="d">on {E(where)}</span><br>{E(text)}</div></li>')
    return "".join(out)


def render_questions(q: dict) -> str:
    spec = "".join(f"<tr><td>{n}</td><td>{t}</td><td>{d}</td></tr>" for n, t, d in q["spec"]) \
        or '<tr><td colspan="3"><em>Not found in the spec.</em></td></tr>'
    proto = "".join(f"<tr><td>{n}</td><td>{t}</td><td>{d}</td></tr>" for n, t, d in q["prototype"]) \
        or '<tr><td colspan="3"><em>None open.</em></td></tr>'
    return (f'<h3>Phase 2 spec, §12 <span class="src">{SPEC_PATH} on {SPEC_REF}</span></h3>'
            f'<table class="q"><thead><tr><th>#</th><th>Question</th><th>Default if unanswered</th></tr></thead><tbody>{spec}</tbody></table>'
            + "".join(f'<p class="hint">Closed: Spec {c}</p>' for c in q["spec_closed"])
            + '<p class="hint">Defaults are the proposal the work follows until someone decides. "§" references point into the spec.</p>'
            f'<h3>Data-dictionary prototype, §6 (still open) <span class="src">{PROTOTYPE_PATH} on {CONTENT_REF}</span></h3>'
            f'<table class="q"><thead><tr><th>#</th><th>Question</th><th>Detail</th></tr></thead><tbody>{proto}</tbody></table>')


def slug(term: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"<[^>]+>", "", term).lower()).strip("-")


def build() -> str:
    facts = branch_facts()
    by_id = {f["b"].id: f for f in facts}
    subs = sub_branches(facts)
    mods = module_facts()
    flows = dataflow_facts()
    qs = open_questions()
    extra = unmapped_branches()
    main_tip = git("rev-parse", "--short", required_ref("main"))
    today = dt.date.today().isoformat()
    # main is left out: the page is always built before its own commit is pushed.
    local = [f["b"].name for f in facts if f["status_kind"] == "local" and f["b"].id != "main"]

    watch = list(WATCH)
    # Local-only material is wrapped whole in vol() (<li> included), so it never moves the fingerprint.
    if local:
        watch.insert(0, vol("<li><strong>Not fully pushed:</strong> "
                            + ", ".join(f"<code>{E(n)}</code>" for n in local) + ".</li>"))
    on_origin = [n for n in extra if exists(f"refs/remotes/origin/{n}")]
    only_local = [n for n in extra if n not in on_origin]
    if extra:
        # Branches on origin first, then local-only ones inside vol(), so the masked text is the
        # same as CI's, which sees only origin.
        codes = lambda ns: ", ".join(f"<code>{E(n)}</code>" for n in ns)
        tail = ". Add them to <code>BRANCHES</code> in <code>scripts/build_branch_map.py</code>."
        if on_origin:
            watch.insert(0, "<li><strong>Branches not described on this page:</strong> " + codes(on_origin)
                         + vol(", " + codes(only_local) if only_local else "") + tail + "</li>")
        else:
            watch.insert(0, vol("<li><strong>Branches not described on this page:</strong> "
                                + codes(only_local) + tail + "</li>"))
    for f in facts:
        b = f["b"]
        if f["reparented"]:
            watch.insert(0, f"<strong><code>{E(b.name)}</code>: its listed parent was not found</strong>, so it is "
                         f"shown under <code>{E(f.get('parent_name', 'main'))}</code>. Update <code>BRANCHES</code>.")
        if f["pid"] and not f["parent_ok"] and f["pid"] != "main" and not f["merged"] and not f.get("merged_into_parent"):
            watch.insert(0, f"<strong><code>{E(b.name)}</code> is {vol(f['behind_parent'])} commit(s) behind its "
                         f"parent <code>{E(f['parent_name'])}</code>.</strong> Merge or rebase it before "
                         "merging it into main.")
    main_ref = required_ref("main")
    open_refs = [ref(f["b"].name) for f in facts if f["pid"] and not f["merged"]]
    new_on_main = max((count(f"{r}..{main_ref}") for r in open_refs), default=0)
    if new_on_main:
        watch.append(f"<strong><code>main</code> has {vol(new_on_main)} commit(s) the unmerged branches do not have</strong> "
                     "(merges and documentation added after the branches were made, such as this page). Check <code>README.md</code> "
                     "for conflicts when merging, because both sides edit it.")

    merged = [f["b"].name for f in facts if f.get("merged")]
    lede_state = ("<strong>The pipeline code and specs live on branches that build on each other in a chain, "
                  "and are not merged into <code>main</code> yet.</strong> ")
    if merged:
        lede_state += ("Merged so far: " + ", ".join(f"<code>{E(n)}</code>" for n in merged)
                       + ", shown with a green tick in the tree.")
    else:
        lede_state += "No branch has been merged into <code>main</code> yet."
    gs = "".join(
        f'<li><h4>{t}</h4><p>{p}</p>' + (f'<pre><code>{E(c)}</code></pre>' if c else "") + "</li>"
        for t, p, c in GETTING_STARTED)
    decisions = "".join(f"<li><strong>{t}.</strong> {d} <span class=\"d\">{s}</span></li>" for t, d, s in DECISIONS)
    glossary = "".join(f'<div class="term" id="g-{slug(t)}"><dt>{t}</dt><dd>{d}</dd></div>' for t, d in GLOSSARY)
    tree = {f["b"].id: f["pid"] for f in facts} | {g["id"]: g["owner"] for g in subs}
    # order and full list the tree's rows top to bottom with the merged group unfolded, without and
    # with sub-branches; the page drops groupHidden from them while the group is folded.
    leaves = [f["b"].id for f in merged_group(facts)]
    order = [rid for rid, _, rk, _ in tree_rows(facts, subs, False, True) if rk != "grp"]
    full = [rid for rid, _, rk, _ in tree_rows(facts, subs, True, True) if rk != "grp"]
    hidden = leaves + [g["id"] for g in subs if g["owner"] in leaves]
    group = group_info(merged_group(facts))
    data = {"tree": tree, "order": order, "full": full, "subs": [g["id"] for g in subs],
            "mergedLeaves": leaves, "groupHidden": hidden,
            "group": {k: group[k] for k in ("id", "label", "count", "kinds")}}

    body = TEMPLATE
    for k, v in {
        "LEDE_STATE": lede_state,
        "NFLOWS": str(len(flows)), "NSERIES": str(sum(f["series"] for f in flows)),
        "SERIES": render_series(flows),
        "SNAPSHOT": vol(today), "MAIN_TIP": vol(main_tip), "CONTENT_REF": E(CONTENT_REF),
        "TREE": "".join(render_tree(facts, subs, ws, ex) for ws, ex in TREE_IDS),
        "NSUBS": str(len(subs)),
        "MERGED_SWITCH": (
            '<label class="switch" title="Branches merged into main that no open branch builds on, folded into '
            'one row of the tree"><input type="checkbox" id="showmerged" aria-expanded="false" '
            f'aria-controls="tree-wrap"> Show merged branches ({len(leaves)})</label>' if leaves else ""),
        "CARDS": "".join(render_card(f, by_id) for f in facts) + "".join(render_sub_card(g, by_id) for g in subs),
        "SUMMARY": render_summary_rows(facts), "FLOW": render_pipeline(mods),
        "MODULES": render_module_cards(mods), "COVERAGE": render_coverage(flows),
        "GETTING_STARTED": gs, "TIMELINE": render_timeline(), "DECISIONS": decisions,
        "QUESTIONS": render_questions(qs), "GLOSSARY": glossary,
        "WATCH": "".join(w if w.startswith(("<li>", _V0)) else f"<li>{w}</li>" for w in watch),
        "MERGE": "".join(f"<li>{m}</li>" for m in MERGE_ORDER),
        "DATA": json.dumps(data).replace("</", "<\\/"),
    }.items():
        body = body.replace("{{" + k + "}}", v)
    return body


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="branch-map-stable" content="{{STABLE}}">
<title>ABSdataAPI branch map and newcomer guide ({{SNAPSHOT}})</title>
<script>
  document.documentElement.classList.add('js');
  try {
    const t = localStorage.getItem('absdataapi-branch-map-theme');
    if (t === 'dark' || t === 'light') document.documentElement.dataset.theme = t;
  } catch (e) {}
</script>
<style>
  :root {
    color-scheme: light;
    --bg: #fbfaf7; --fg: #1f2328; --muted: #5f6670; --line: #d8d4cc; --card: #ffffff; --hover: #f3f1ec;
    --accent: #3b5bdb; --main: #e03131; --docs: #3b5bdb; --feat: #2f9e44; --spec: #9c36b5; --res: #e8590c; --fix: #0c8599;
    --warn-bg: #fff4e5; --warn-line: #f0b25a; --code-bg: #f1efe9; --ok: #2f9e44; --del: #cf222e;
  }
  :root[data-theme="dark"] {
    color-scheme: dark;
    --bg: #16181c; --fg: #e6e6e6; --muted: #9aa1aa; --line: #33373e; --card: #1e2126; --hover: #262a30;
    --accent: #748ffc; --main: #ff6b6b; --docs: #748ffc; --feat: #69db7c; --spec: #da77f2; --res: #ffa94d; --fix: #3bc9db;
    --warn-bg: #2b2418; --warn-line: #8a6a2f; --code-bg: #262a30; --ok: #69db7c; --del: #ff6b6b;
  }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      color-scheme: dark;
      --bg: #16181c; --fg: #e6e6e6; --muted: #9aa1aa; --line: #33373e; --card: #1e2126; --hover: #262a30;
      --accent: #748ffc; --main: #ff6b6b; --docs: #748ffc; --feat: #69db7c; --spec: #da77f2; --res: #ffa94d; --fix: #3bc9db;
      --warn-bg: #2b2418; --warn-line: #8a6a2f; --code-bg: #262a30; --ok: #69db7c; --del: #ff6b6b;
    }
  }
  * { box-sizing: border-box; }
  html { scroll-padding-top: 64px; }
  body { margin: 0; background: var(--bg); color: var(--fg);
         font: 16px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  nav.top { position: sticky; top: 0; z-index: 5; background: color-mix(in srgb, var(--bg) 92%, transparent);
            backdrop-filter: blur(6px); border-bottom: 1px solid var(--line); }
  nav.top div { max-width: 1160px; margin: 0 auto; padding: 8px 24px; display: flex; gap: 4px 16px; flex-wrap: wrap; align-items: center; font-size: 0.88rem; }
  nav.top a { color: var(--muted); text-decoration: none; }
  nav.top a:hover, nav.top a.on { color: var(--fg); }
  nav.top a.on { font-weight: 600; }
  .theme-btn { margin-left: auto; font-size: 0.8rem; padding: 2px 9px; line-height: 1.4; }
  html:not(.js) .theme-btn { display: none; }
  main { max-width: 1160px; margin: 0 auto; padding: 36px 24px 80px; }
  h1 { font-size: 2rem; margin: 0 0 4px; letter-spacing: -0.01em; }
  h2 { font-size: 1.3rem; margin: 52px 0 12px; padding-bottom: 6px; border-bottom: 1px solid var(--line); }
  h3 { font-size: 1rem; margin: 20px 0 8px; }
  h3 .src { font-weight: 400; color: var(--muted); font-size: 0.8rem; margin-left: 6px; }
  h4 { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); margin: 12px 0 2px; }
  p { margin: 8px 0; }
  a { color: var(--accent); }
  .sub { color: var(--muted); margin: 0 0 24px; }
  code { font: 0.86em/1.4 ui-monospace, SFMono-Regular, Menlo, monospace; background: var(--code-bg);
         padding: 1px 5px; border-radius: 4px; }
  pre { background: var(--code-bg); border-radius: 6px; padding: 10px 12px; overflow-x: auto; margin: 6px 0 0; }
  pre code { background: none; padding: 0; font-size: 0.84rem; }
  .lede { font-size: 1.05rem; max-width: 840px; }
  .callout { background: var(--warn-bg); border-left: 4px solid var(--warn-line); padding: 12px 16px; border-radius: 6px; margin: 16px 0; }
  .callout ul { margin: 0; padding-left: 20px; }
  .start { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); gap: 12px; margin: 20px 0; }
  .start a { display: block; text-decoration: none; color: var(--fg); background: var(--card); border: 1px solid var(--line);
             border-radius: 8px; padding: 12px 14px; }
  .start a:hover { background: var(--hover); }
  .start strong { display: block; }
  .start span { color: var(--muted); font-size: 0.88rem; }
  .glance { display: grid; gap: 6px; margin: 16px 0 4px; padding: 12px 16px; background: var(--card);
            border: 1px solid var(--line); border-radius: 8px; font-size: 0.93rem; }
  .glance .k { display: inline-block; min-width: 112px; font-weight: 700; color: var(--muted); }
  .glance .k.ok { color: var(--ok); } .glance .k.warn { color: var(--res); }
  .legend { display: flex; flex-wrap: wrap; gap: 16px; font-size: 0.9rem; color: var(--muted); margin: 8px 0 12px; }
  .legend span::before { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 50%;
                         margin-right: 6px; background: var(--c); }
  .hint { color: var(--muted); font-size: 0.9rem; margin: 0 0 12px; }
  .hint kbd { font: 0.8rem ui-monospace, Menlo, monospace; border: 1px solid var(--line); border-bottom-width: 2px;
              border-radius: 4px; padding: 0 5px; background: var(--card); }
  .d { color: var(--muted); font-size: 0.85em; }

  .explorer { display: grid; grid-template-columns: minmax(0, 540px) minmax(0, 1fr); gap: 20px; align-items: start; }
  @media (max-width: 900px) { .explorer { grid-template-columns: 1fr; } }
  .diagram { background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 12px; overflow-x: auto; }
  .diagram svg { display: block; width: 100%; height: auto; }
  .tree-svg { min-width: 460px; }
  /* Four static layouts: sub-branches off/on by merged group folded/unfolded. Without JS the
     unfolded tree without sub-branches shows, since the toggles need JS. */
  #tree-wrap .tree-svg { display: none; }
  html:not(.js) #tree-m,
  .js #tree-wrap:not(.subs-on):not(.merged-on) #tree, .js #tree-wrap.subs-on:not(.merged-on) #tree-full,
  .js #tree-wrap.merged-on:not(.subs-on) #tree-m, .js #tree-wrap.subs-on.merged-on #tree-full-m { display: block; }
  .tree-svg text { fill: var(--fg); font: 13.5px ui-monospace, SFMono-Regular, Menlo, monospace; pointer-events: none; }
  .tree-svg text.meta { fill: var(--muted); font-size: 11.5px; }
  .tree-svg text.meta.local { fill: var(--res); }
  .edge { stroke: var(--line); stroke-width: 2; fill: none; transition: stroke .15s; }
  .edge.on { stroke: var(--fg); stroke-width: 2.5; }
  .edge.merged { stroke: var(--ok); stroke-width: 3; }
  .edge.sub { stroke-dasharray: 4 4; }
  .medge { stroke: var(--fg); stroke-width: 1.5; stroke-dasharray: 5 3; fill: none; }
  .marrow { fill: var(--fg); }
  .tree-svg text.meta.ok { fill: var(--ok); font-weight: 700; }
  .node.merged .hit { fill: color-mix(in srgb, var(--ok) 10%, transparent); }
  .node .tick { fill: none; stroke: var(--card); stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; }
  .node .subdot { fill: var(--card); stroke: var(--muted); stroke-width: 2; stroke-dasharray: 3 2; }
  .node.sub text.name { fill: var(--muted); font-style: italic; }
  .okline { color: var(--ok) !important; font-weight: 600; }
  .lg-merged::before { content: "✓"; display: inline-flex; align-items: center; justify-content: center; width: 13px; height: 13px;
                       background: var(--ok) !important; color: var(--card); font-size: 9px; font-weight: 700; vertical-align: 1px; }
  .lg-sub::before { background: transparent !important; border: 2px dashed var(--muted); box-sizing: border-box; }
  .lg-into::before { width: 18px !important; height: 0 !important; border-radius: 0 !important; background: transparent !important;
                     border-top: 2px dashed var(--fg); vertical-align: 3px; }
  .switch { cursor: pointer; color: var(--fg); font-weight: 600; }
  .switch input { vertical-align: -1px; margin-right: 4px; }
  .js #cards:not(.subs-visible) .card.subcard { display: none !important; }
  .node { cursor: pointer; outline: none; transition: opacity .15s; }
  .node .hit { fill: transparent; }
  .node:hover .hit, .node:focus-visible .hit { fill: var(--hover); }
  .node:focus-visible .hit { stroke: var(--accent); stroke-width: 1.5; }
  .node circle { stroke: var(--card); stroke-width: 3; }
  .node.sel circle { r: 11; stroke: var(--fg); stroke-width: 2; }
  .node.sel text.name { font-weight: 700; }
  .dim .node:not(.lit), .dim .grp:not(.lit) { opacity: .45; }
  .grp { cursor: pointer; outline: none; transition: opacity .15s; }
  .grp .hit { fill: color-mix(in srgb, var(--ok) 10%, transparent); }
  .grp:hover .hit, .grp:focus-visible .hit { fill: var(--hover); }
  .grp:focus-visible .hit { stroke: var(--accent); stroke-width: 1.5; }
  .grp .gdot { fill: var(--ok); stroke: var(--card); stroke-width: 3; }
  .grp .caret { fill: none; stroke: var(--card); stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; }
  .tree-svg .grp text.name { font-weight: 700; }
  .tree-nav .switches { display: flex; flex-wrap: wrap; gap: 4px 18px; }

  .panel { position: sticky; top: 56px; max-height: calc(100vh - 72px); overflow-y: auto; }
  .tree-nav, .panel-nav { display: flex; justify-content: space-between; align-items: center; min-height: 30px; margin-bottom: 8px; font-size: 0.88rem; }
  button { font: inherit; font-size: 0.85rem; color: var(--fg); background: var(--card);
           border: 1px solid var(--line); border-radius: 6px; padding: 3px 10px; cursor: pointer; }
  button:hover { background: var(--hover); }
  .cards { display: grid; gap: 14px; }
  .card, .mod { background: var(--card); border: 1px solid var(--line); border-left: 5px solid var(--c, var(--accent));
                border-radius: 8px; padding: 14px 18px; }
  .js .cards:not(.all) .card:not(.active), .js .mods .mod:not(.active) { display: none; }
  .js .cards:not(.all) .card.active, .js .mods .mod.active { animation: pop .18s ease-out; box-shadow: 0 6px 24px rgba(0,0,0,.08); }
  @keyframes pop { from { opacity: 0; transform: translateX(-8px); } to { opacity: 1; transform: none; } }
  .head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 10px; }
  .head .name { font: 600 1rem ui-monospace, SFMono-Regular, Menlo, monospace; }
  .tag { font-size: 0.74rem; padding: 1px 8px; border-radius: 999px; border: 1px solid var(--line); color: var(--muted); }
  .tag.warn { border-color: var(--warn-line); background: var(--warn-bg); color: var(--fg); }
  .purpose { color: var(--muted); margin: 4px 0 4px; }
  .card ul { margin: 2px 0 0; padding-left: 20px; }
  .card li { margin: 3px 0; }
  .facts { display: grid; grid-template-columns: auto 1fr; gap: 2px 12px; font-size: 0.85rem; margin: 12px 0 0;
           padding-top: 10px; border-top: 1px dashed var(--line); color: var(--muted); }
  .facts dd { margin: 0; color: var(--fg); }
  details { margin-top: 10px; font-size: 0.88rem; }
  summary { cursor: pointer; color: var(--muted); }
  ol.commits { margin: 6px 0 0; padding-left: 22px; max-height: 260px; overflow-y: auto; }
  ol.commits li { margin: 2px 0; }
  .diff-add { color: var(--ok); font-variant-numeric: tabular-nums; }
  .diff-del { color: var(--del); font-variant-numeric: tabular-nums; }
  .diff-cmd { margin: 6px 0 4px; font-size: 0.8rem; color: var(--muted); }
  .card ul.diff-files { list-style: none; margin: 4px 0 0; padding: 0; max-height: 260px; overflow-y: auto;
                        font-size: 0.82rem; border-top: 1px solid var(--line); }
  .card ul.diff-files li { display: grid; grid-template-columns: 18px minmax(0, 1fr) auto; gap: 6px 8px;
                           align-items: baseline; margin: 0; padding: 3px 2px; border-bottom: 1px solid color-mix(in srgb, var(--line) 55%, transparent); }
  .card ul.diff-files .st { font: 700 0.76rem ui-monospace, SFMono-Regular, Menlo, monospace; text-align: center; }
  .st-a { color: var(--ok); } .st-m { color: var(--accent); } .st-d { color: var(--del); } .st-r { color: var(--spec); }
  .card ul.diff-files .fpath { background: none; padding: 0; overflow-wrap: anywhere; }
  .card ul.diff-files .fstat { white-space: nowrap; font: 0.8rem ui-monospace, SFMono-Regular, Menlo, monospace; }
  td.diffcell { white-space: nowrap; font-size: 0.84rem; }
  a.gh-link { font-size: 0.85em; text-decoration: none; white-space: nowrap; }
  a.gh-link:hover { text-decoration: underline; }
  td.diffcell a.gh-link { margin-left: 5px; font-size: 0.92em; }

  #flow { min-width: 760px; }
  .step rect { fill: var(--card); stroke: var(--line); stroke-width: 1.5; transition: fill .15s, stroke .15s; }
  .step.side rect { stroke-dasharray: 5 4; }
  .step { cursor: pointer; outline: none; }
  .step:hover rect, .step:focus-visible rect { fill: var(--hover); }
  .step.sel rect { stroke: var(--accent); stroke-width: 2.5; fill: var(--hover); }
  .step.missing { opacity: .5; }
  .step text { pointer-events: none; }
  .step .t1 { fill: var(--fg); font: 600 13.5px -apple-system, "Segoe UI", sans-serif; }
  .step .t2 { fill: var(--muted); font: 12px ui-monospace, Menlo, monospace; }
  .flow-edge { stroke: var(--muted); stroke-width: 1.6; fill: none; }
  .flow-edge.side { stroke-dasharray: 5 4; }
  .arrowhead { fill: var(--muted); }
  .lane { fill: var(--muted); font: italic 12px -apple-system, "Segoe UI", sans-serif; }
  .mods { margin-top: 14px; display: grid; gap: 12px; }
  .mod .meta { color: var(--muted); font-size: 0.85rem; margin-bottom: 0; }
  .mod details p { margin: 6px 0; }
  .support { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; font-size: 0.88rem; color: var(--muted); align-items: center; }

  table { width: 100%; border-collapse: collapse; font-size: 0.9rem; background: var(--card); }
  th, td { text-align: left; padding: 7px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }
  th { font-weight: 600; color: var(--muted); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; }
  td.num { font-variant-numeric: tabular-nums; }
  td.y { color: var(--ok); white-space: nowrap; }
  td.n { color: var(--muted); }
  td.warn { color: var(--res); font-weight: 600; }
  .scroll { overflow-x: auto; }
  .js #summary tbody tr { cursor: pointer; }
  .js #summary tbody tr:hover { background: var(--hover); }
  #summary tbody tr.sel { background: var(--hover); box-shadow: inset 4px 0 0 var(--accent); }
  table.q td:first-child { font-weight: 600; white-space: nowrap; }

  ol.steps { list-style: none; padding: 0; margin: 0; display: grid; gap: 12px; counter-reset: s;
             grid-template-columns: repeat(auto-fit, minmax(min(440px, 100%), 1fr)); }
  ol.steps li { counter-increment: s; background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; }
  ol.steps h4 { color: var(--fg); text-transform: none; letter-spacing: 0; font-size: 0.98rem; margin: 0; }
  ol.steps h4::before { content: counter(s) ". "; color: var(--muted); }
  ol.steps p { margin: 4px 0; font-size: 0.9rem; color: var(--muted); }
  ol.steps pre { position: relative; padding-top: 30px; }
  .copy { position: absolute; top: 4px; right: 6px; font-size: 0.75rem; padding: 0 8px; }

  ol.timeline { list-style: none; margin: 0; padding: 0 0 0 4px; border-left: 2px solid var(--line); }
  ol.timeline li { display: grid; grid-template-columns: 110px 1fr; gap: 12px; padding: 6px 0 10px 16px; position: relative; }
  ol.timeline li::before { content: ""; position: absolute; left: -7px; top: 13px; width: 12px; height: 12px;
                           border-radius: 50%; background: var(--accent); border: 2px solid var(--bg); }
  .when { color: var(--muted); font-variant-numeric: tabular-nums; }
  ul.decisions li { margin: 6px 0; }

  .gl-tools { margin-bottom: 10px; }
  .gl-tools input { font: inherit; padding: 6px 10px; border: 1px solid var(--line); border-radius: 6px;
                    background: var(--card); color: var(--fg); width: min(360px, 100%); }
  dl.glossary { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(320px, 100%), 1fr)); gap: 10px; margin: 0; }
  .term { background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; }
  .term dt { font-weight: 600; }
  .term dd { margin: 2px 0 0; font-size: 0.9rem; color: var(--muted); }
  .term.hide { display: none; }
  footer { margin-top: 56px; color: var(--muted); font-size: 0.85rem; border-top: 1px solid var(--line); padding-top: 12px; }
  @media print {
    nav.top, .tree-nav, .panel-nav, .hint, .gl-tools, .copy { display: none; }
    .panel { position: static; max-height: none; }
    .js .cards .card, .js .mods .mod { display: block !important; }
    .explorer { grid-template-columns: 1fr; }
    ol.commits, .card ul.diff-files { max-height: none; overflow: visible; }
    .term.hide { display: block; }
    /* The merged group always prints unfolded. */
    .js #tree-wrap .tree-svg { display: none !important; }
    .js #tree-wrap:not(.subs-on) #tree-m, .js #tree-wrap.subs-on #tree-full-m { display: block !important; }
  }
</style>
</head>
<body>
<nav class="top" aria-label="Sections"><div>
  <a href="#start">Start</a><a href="#branches">Branches</a><a href="#pipeline">Pipeline</a>
  <a href="#coverage">Coverage</a><a href="#setup">Getting started</a><a href="#history">History</a>
  <a href="#questions">Open questions</a><a href="#glossary">Glossary</a><a href="#merge">Merging</a>
  <a href="#regen">Regenerate</a>
  <button type="button" id="theme-toggle" class="theme-btn" aria-label="Toggle dark or light theme">☾ Dark</button>
</div></nav>
<main>

<h1 id="start">ABSdataAPI: branch map and newcomer guide</h1>
<p class="sub">Generated {{SNAPSHOT}} from <code>main</code> at <code>{{MAIN_TIP}}</code> by <code>scripts/build_branch_map.py</code>. A record of that day: <a href="#regen">regenerate</a> it to see the current state.</p>

<p class="lede">ABSdataAPI is a proof of concept for economists at the Reserve Bank of Australia (RBA). It tests whether Australian Bureau of Statistics (ABS) data can be pulled from the ABS Data API, an <a href="#g-sdmx">SDMX</a> web service, instead of from the ABS Excel workbooks the existing system uses. Each run downloads a fixed set of series, turns <a href="#g-codelist">codes</a> into readable labels, and writes CSV and <a href="#g-parquet">Parquet</a> files with a <a href="#g-provenance">provenance</a> record of exactly what was fetched. {{LEDE_STATE}}</p>

<div class="glance" aria-label="Status at a glance">
  <div><span class="k ok">Built</span>ABS Data API pipeline for {{NFLOWS}} dataflows and {{NSERIES}} series, with checks, revisions and provenance (on branches, not yet in <code>main</code>).</div>
  <div><span class="k">Planned</span>Phase 2: ABS Excel workbooks as the baseline to compare against, RBA tables as a cross-check, a release calendar and agent-assisted series mapping. Draft spec only.</div>
  <div><span class="k warn">Not yet seen</span>Behaviour on a real ABS release day. The next CPI or Labour Force release is the first real test.</div>
  <div><span class="k">Next decision</span>Which series the existing system uses (<a href="#questions">Spec Q2</a>); everything in Phase 2 is sized by it.</div>
</div>

<div class="start">
  <a href="#setup"><strong>Run it</strong><span>Install, test and run one dataflow on <code>feat/data-dictionary</code>.</span></a>
  <a href="#pipeline"><strong>Understand the code</strong><span>Each pipeline step and the module that does it.</span></a>
  <a href="#phase1" data-go="phase1"><strong>The core pipeline</strong><span><code>feat/phase1-pipeline</code>: five dataflows, revisions, provenance.</span></a>
  <a href="#spec" data-go="spec"><strong>What comes next</strong><span>The Phase 2 spec on <code>spec/multi-channel-ingestion</code>.</span></a>
</div>

<h2 id="branches">1. Branches and what each one does</h2>
<div class="legend">
  <span style="--c: var(--main)">main</span><span style="--c: var(--docs)">docs</span>
  <span style="--c: var(--feat)">feature (code)</span><span style="--c: var(--spec)">spec (design)</span>
  <span style="--c: var(--res)">research</span><span style="--c: var(--fix)">fix</span>
  <span class="lg-merged">merged into main</span><span class="lg-sub">sub-branch (merged, then deleted)</span>
  <span class="lg-into">dashed arrow: merged into another branch, not its parent</span>
</div>
<p class="hint">Click a branch to see its details on the right; its path back to <code>main</code> is highlighted. <kbd>↑</kbd> <kbd>↓</kbd> move between the branches shown. Finished branches, merged into <code>main</code> with no open branch built on them, are folded into one <em>Merged into main</em> row: click it, or tick <em>Show merged branches</em>, to unfold them. Each card lists its changed files (vs parent and vs <code>main</code>) and its commits.</p>
<div class="explorer">
  <div class="tree-col">
    <div class="tree-nav"><span class="switches">
      <label class="switch" title="Side lines that were merged into a branch and then deleted, such as probe branches merged into Phase 1 or follow-up branches merged into docs/branch-map-guide"><input type="checkbox" id="showsubs"> Show sub-branches ({{NSUBS}})</label>
      {{MERGED_SWITCH}}
    </span></div>
    <div class="diagram" id="tree-wrap">{{TREE}}</div>
  </div>
  <div class="panel" aria-live="polite">
    <div class="panel-nav">
      <span><button type="button" id="prev" aria-label="Previous branch">↑ Prev</button> <button type="button" id="next" aria-label="Next branch">↓ Next</button></span>
      <button type="button" id="showall">Show all branches</button>
    </div>
    <div class="cards" id="cards">{{CARDS}}</div>
  </div>
</div>

<h3>Summary</h3>
<p class="hint">Click a row to open that branch above. Diff columns show changes introduced on each branch since diverging from its parent or <code>main</code> (<code>git diff base...branch</code>); click ↗ to open the comparison on GitHub.</p>
<div class="scroll"><table id="summary">
  <thead><tr><th>Branch</th><th>Parent</th><th>Ahead of parent</th><th>Ahead of main</th><th>Diff vs parent</th><th>Diff vs main</th><th>Tip</th><th>Last commit</th><th>On GitHub</th></tr></thead>
  <tbody>{{SUMMARY}}</tbody>
</table></div>

<h2 id="pipeline">2. How the pipeline works</h2>
<p>One live run of <code>python -m absdataapi run --dataflow NAME</code>, as built on <code>{{CONTENT_REF}}</code>. Each box is a module in <code>src/absdataapi/</code>. If an ingestion check fails (structure check, completeness, base period or the reconciliation gate), the run is quarantined instead of published. The typed view and the optional snapshot, dictionary check and diff never block publication: they record or report their outcome. Click a step to read what its module does. Where developer notes say "prototype (proposed design)", the feature is built and tested on that branch, but its design may still change.</p>
<div class="diagram">{{FLOW}}</div>
<div class="support">Also: <button type="button" data-mod="pipeline" aria-controls="mods" aria-pressed="false">pipeline.py</button><button type="button" data-mod="periods" aria-controls="mods" aria-pressed="false">periods.py</button><button type="button" data-mod="main" aria-controls="mods" aria-pressed="false">__main__.py</button></div>
<div class="mods" id="mods">{{MODULES}}</div>

<h2 id="coverage">3. Dataflow coverage</h2>
<p><strong>The pipeline pulls {{NSERIES}} selected series from {{NFLOWS}} ABS dataflows, not whole datasets</strong>, each for a fixed period range. This is a proof-of-concept sample chosen from the research; the full list the existing system needs is still an open question (Spec Q2). Read from <code>config/dataflows.yaml</code> on <code>{{CONTENT_REF}}</code>.</p>
<div class="scroll"><table>
  <thead><tr><th>Dataflow</th><th>Series</th><th>Series key</th><th>From</th><th>To</th></tr></thead>
  <tbody>{{SERIES}}</tbody>
</table></div>
<h3>What is configured for each dataflow</h3>
<p class="hint">A tick means the capability is configured for that dataflow, not that it has been proven on a release day. "Dictionary file" means a curated <code>config/data-dict/</code> file exists.</p>
<div class="scroll"><table>
  <thead><tr><th>Name</th><th>ABS dataflow</th><th>Frequency</th><th>Series</th><th>Pinned structure</th><th>Base-period check</th><th>Revision store</th><th>Typed view</th><th>Dictionary file</th></tr></thead>
  <tbody>{{COVERAGE}}</tbody>
</table></div>
<p class="hint">Phase 2 adds more channels for the same series (ABS Excel, RBA tables and others); none of those are built yet.</p>

<h2 id="setup">4. Getting started</h2>
<ol class="steps">{{GETTING_STARTED}}</ol>

<h2 id="history">5. History and decisions</h2>
<h3>Timeline</h3>
<ol class="timeline">{{TIMELINE}}</ol>
<h3>Decisions that shape the code</h3>
<ul class="decisions">{{DECISIONS}}</ul>

<h2 id="questions">6. Open questions</h2>
<p>Read from the documents on their branches. These need a decision before the related work can be finished.</p>
{{QUESTIONS}}

<h2 id="glossary">7. Glossary</h2>
<div class="gl-tools"><input type="search" id="gl-filter" placeholder="Filter terms…" aria-label="Filter glossary"></div>
<dl class="glossary" id="glossary-list">{{GLOSSARY}}</dl>

<h2 id="merge">8. Things to watch and merging into main</h2>
<div class="callout"><ul>{{WATCH}}</ul></div>
<p><strong>Eligible is not approved.</strong> A merge into <code>main</code>, a pull request, a tag or a release needs Tony's yes (<a href="../AGENTS.md#repo-conventions">AGENTS.md, Repo conventions</a>). "Pushed" on this page only means the branch is stored on GitHub; it says nothing about review.</p>
<p>Because each branch sits on top of the one before, merge them in chain order:</p>
<ol>{{MERGE}}</ol>

<h2 id="regen">9. Regenerating this page</h2>
<p>Facts from git (tips, counts, diff summaries, dates, commits, push status, module docstrings, dataflows, open questions) are read when the page is built. The descriptions, glossary and decisions are written in the script: edit <code>BRANCHES</code> and the other lists there when the work changes.</p>
<pre><code>git fetch --all --prune
python3 scripts/build_branch_map.py      # writes docs/branch-map.html</code></pre>
<p>To look at the live state directly: <code>git log --all --graph --oneline --decorate</code>, <code>git branch -a -vv</code>, <code>git worktree list</code>.</p>

<footer>ABSdataAPI branch map, generated {{SNAPSHOT}}. Shows the state on that date.</footer>
</main>

<script id="data" type="application/json">{{DATA}}</script>
<script>
(() => {
  const D = JSON.parse(document.getElementById('data').textContent);
  const ancestors = id => { const out = []; for (let p = D.tree[id]; p; p = D.tree[p]) out.push(p); return out; };
  const svg = document.getElementById('tree-wrap'), cards = document.getElementById('cards');
  const subsBox = document.getElementById('showsubs');
  const mergedBox = document.getElementById('showmerged');  // absent when nothing is merged
  const folded = new Set(D.groupHidden);  // rows hidden while the merged group is folded
  const mergedOn = () => !mergedBox || mergedBox.checked;
  const visible = () => (subsBox.checked ? D.full : D.order).filter(id => mergedOn() || !folded.has(id));
  function setSubs(on) {
    subsBox.checked = on;
    svg.classList.toggle('subs-on', on);
    cards.classList.toggle('subs-visible', on);
  }
  function setMerged(on) {
    if (!mergedBox) return;
    mergedBox.checked = on;
    mergedBox.setAttribute('aria-expanded', String(on));
    svg.classList.toggle('merged-on', on);
  }
  const rows = document.querySelector('#summary tbody');
  let current = null, picked = false;  // picked: the tree is highlighting `current`

  // Undo the highlight: every dot back to full strength. The details card for `current` stays
  // open, and Prev/Next carry on from it.
  function clear() {
    picked = false;
    svg.classList.remove('dim');
    svg.querySelectorAll('.node').forEach(n => { n.classList.remove('sel', 'lit'); n.setAttribute('aria-pressed', false); });
    svg.querySelectorAll('.grp').forEach(g => g.classList.remove('lit'));
    svg.querySelectorAll('.edge').forEach(e => e.classList.remove('on'));
    rows.querySelectorAll('tr').forEach(r => r.classList.remove('sel'));
    history.replaceState(null, '', location.pathname + location.search);
  }

  function select(id, { scroll = false, push = true } = {}) {
    if (!D.full.includes(id)) return;
    if (D.subs.includes(id) && !subsBox.checked) setSubs(true);
    if (folded.has(id) && !mergedOn()) setMerged(true);
    current = id; picked = true;
    const lit = new Set([id, ...ancestors(id)]);
    if (folded.has(id)) lit.add(D.group.id);
    svg.classList.add('dim');
    svg.querySelectorAll('.node').forEach(n => {
      n.classList.toggle('sel', n.dataset.id === id);
      n.classList.toggle('lit', lit.has(n.dataset.id));
      n.setAttribute('aria-pressed', n.dataset.id === id);
    });
    svg.querySelectorAll('.grp').forEach(g => g.classList.toggle('lit', lit.has(g.dataset.id)));
    svg.querySelectorAll('.edge').forEach(e => e.classList.toggle('on', lit.has(e.dataset.to)));
    cards.querySelectorAll('.card').forEach(c => c.classList.toggle('active', c.dataset.id === id));
    rows.querySelectorAll('tr').forEach(r => r.classList.toggle('sel', r.dataset.id === id));
    if (push) history.replaceState(null, '', '#' + id);
    if (scroll) document.getElementById('branches').scrollIntoView({ behavior: 'smooth' });
  }
  const from = (id, d) => {
    const o = visible(), i = o.indexOf(id);
    return i < 0 ? o[d > 0 ? 0 : o.length - 1] : o[(i + d + o.length) % o.length];
  };
  const step = d => select(from(current, d));

  const toggle = id => (picked && id === current ? clear() : select(id));
  // Fold or unfold the merged group. A selection that the fold hides falls back to main; with
  // nothing selected, the open card moves to main too.
  function foldMerged(on) {
    setMerged(on);
    if (!on && folded.has(current)) {
      const was = picked;
      select('main', { push: was });
      if (!was) clear();
    }
  }
  const focusGroup = () => [...svg.querySelectorAll('.grp')].find(x => x.getBoundingClientRect().height > 0)?.focus();
  svg.addEventListener('click', e => {
    if (e.target.closest('.grp')) { foldMerged(!mergedOn()); return; }
    const n = e.target.closest('.node'); n && toggle(n.dataset.id);
  });
  // A click anywhere outside the tree's dots, the details panel and the controls clears the highlight.
  document.addEventListener('click', e => {
    if (!picked || e.target.closest('.node, .grp, .panel, #summary, [data-go], a, button, input, label, summary')) return;
    clear();
  });
  svg.addEventListener('keydown', e => {
    if (e.target.closest('.grp') && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault(); foldMerged(!mergedOn()); focusGroup(); return;
    }
    const n = e.target.closest('.node'); if (!n) return;
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(n.dataset.id); }
    if (e.key === 'Escape') clear();
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault(); select(from(n.dataset.id, e.key === 'ArrowDown' ? 1 : -1));
      [...svg.querySelectorAll(`.node[data-id="${current}"]`)].find(x => x.getBoundingClientRect().height > 0)?.focus();
    }
  });
  rows.addEventListener('click', e => { if (e.target.closest('a')) return; const r = e.target.closest('tr'); r && select(r.dataset.id, { scroll: true }); });
  document.addEventListener('click', e => {
    const a = e.target.closest('[data-go]'); if (!a) return;
    e.preventDefault(); select(a.dataset.go, { scroll: !a.closest('.card') });
  });
  document.getElementById('prev').onclick = () => step(-1);
  document.getElementById('next').onclick = () => step(1);
  subsBox.addEventListener('change', () => {
    setSubs(subsBox.checked);
    if (!subsBox.checked && D.subs.includes(current)) select(D.tree[current]); else if (picked) select(current);
  });
  if (mergedBox) mergedBox.addEventListener('change', () => foldMerged(mergedBox.checked));
  const all = document.getElementById('showall');
  all.onclick = () => { const on = cards.classList.toggle('all'); all.textContent = on ? 'Show one branch' : 'Show all branches'; };

  // Pipeline: select a module.
  const flow = document.getElementById('flow'), mods = document.getElementById('mods');
  function pick(key) {
    flow.querySelectorAll('.step').forEach(s => s.classList.toggle('sel', s.dataset.mod === key));
    document.querySelectorAll('[data-mod][aria-pressed]').forEach(s => s.setAttribute('aria-pressed', s.dataset.mod === key));
    mods.querySelectorAll('.mod').forEach(m => m.classList.toggle('active', m.dataset.mod === key));
  }
  document.querySelectorAll('[data-mod]').forEach(el => {
    if (el.classList.contains('mod')) return;
    el.addEventListener('click', () => pick(el.dataset.mod));
    el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(el.dataset.mod); } });
  });
  pick('fetch');

  // Copy buttons on code blocks.
  document.querySelectorAll('ol.steps pre').forEach(pre => {
    const b = document.createElement('button'); b.className = 'copy'; b.type = 'button'; b.textContent = 'Copy';
    b.onclick = () => navigator.clipboard.writeText(pre.querySelector('code').innerText).then(() => { b.textContent = 'Copied'; setTimeout(() => b.textContent = 'Copy', 1200); });
    pre.prepend(b);
  });

  // Glossary filter.
  const terms = [...document.querySelectorAll('#glossary-list .term')];
  document.getElementById('gl-filter').addEventListener('input', e => {
    const q = e.target.value.trim().toLowerCase();
    terms.forEach(t => t.classList.toggle('hide', q && !t.textContent.toLowerCase().includes(q)));
  });

  // Highlight the section in view.
  const links = [...document.querySelectorAll('nav.top a')];
  const io = new IntersectionObserver(es => es.forEach(en => {
    if (en.isIntersecting) links.forEach(l => l.classList.toggle('on', l.getAttribute('href') === '#' + en.target.id));
  }), { rootMargin: '-20% 0px -70% 0px' });
  links.forEach(l => { const t = document.querySelector(l.getAttribute('href')); t && io.observe(t); });

  // Print everything: open collapsed commit lists and clear the glossary filter, then restore.
  let wasOpen = [];
  window.addEventListener('beforeprint', () => {
    wasOpen = [...document.querySelectorAll('details')].map(d => [d, d.open]);
    wasOpen.forEach(([d]) => { d.open = true; });
  });
  window.addEventListener('afterprint', () => wasOpen.forEach(([d, o]) => { d.open = o; }));

  // Dark / light theme toggle.
  const themeBtn = document.getElementById('theme-toggle');
  const mqDark = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  const effectiveTheme = () => document.documentElement.dataset.theme || (mqDark && mqDark.matches ? 'dark' : 'light');
  function syncThemeBtn() {
    const dark = effectiveTheme() === 'dark';
    themeBtn.textContent = dark ? '☀ Light' : '☾ Dark';
    themeBtn.setAttribute('aria-pressed', String(dark));
    themeBtn.title = dark ? 'Switch to light theme' : 'Switch to dark theme';
  }
  themeBtn.addEventListener('click', () => {
    const next = effectiveTheme() === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('absdataapi-branch-map-theme', next); } catch (e) {}
    syncThemeBtn();
  });
  if (mqDark && mqDark.addEventListener) {
    mqDark.addEventListener('change', () => { if (!document.documentElement.dataset.theme) syncThemeBtn(); });
  }
  syncThemeBtn();

  // Follow #branch in the address bar, on load and on later changes (back/forward, edited URL).
  function fromHash(initial) {
    let h = '';
    try { h = decodeURIComponent(location.hash.slice(1)); } catch (e) { h = ''; }
    if (D.full.includes(h)) { select(h, { push: false }); document.getElementById('branches').scrollIntoView(); }
    else if (initial) { const v = visible(); select(v[v.length - 1], { push: false }); clear(); }  // card open, tree fully lit
  }
  window.addEventListener('hashchange', () => fromHash(false));
  fromHash(true);
})();
</script>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=REPO / "docs" / "branch-map.html")
    args = ap.parse_args(argv)
    raw = build()
    masked = _VOL.sub("", raw)
    if _V0 in masked or _V1 in masked:
        raise RuntimeError("nested or unbalanced volatile markers")
    stable = hashlib.sha256(masked.encode("utf-8")).hexdigest()
    page = unvol(raw).replace("{{STABLE}}", stable)
    if _V0 in page or _V1 in page or "{{STABLE}}" in page:
        raise RuntimeError("volatile markers left in the page")
    args.out.write_text(page, encoding="utf-8")
    print(f"wrote {args.out} ({len(page):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# JavaScript SDMX ingestion study

Authoring metadata: JavaScript research lane; checked 2026-12-11 Australia/Adelaide (2026-12-10 UTC). Research artifact, not production implementation or independent review acceptance.

## Scope and result

**Verified, scoped local test:** npm `sdmx-rest@2.20.0`, the published package for **sdmx-rest4js**, built and executed a version-pinned ABS CPI metadata query and a three-month data query under Node `v22.23.1`. An offline replay reconstructed the same normalized rows and hash. Twelve original synthetic checks passed; the relocation correction below adds eight regression checks, with all twenty passing. The library provides query construction and HTTP transport, while the study adapter supplies observation decoding, codelist resolution and evidence capture. This is not economic reconciliation or proof of flow-wide completeness.

Branch: `research/SDMX-ingestion-js`. Initial HEAD: `9cf75cfd5a9960397a664d493c526f265d3dc522`, matching the dispatch's frozen base. Orca initially named the branch `33Vito/research/SDMX-ingestion-js`; `git branch -m research/SDMX-ingestion-js` corrected it before study edits. Processing commit for the final live evidence: `9f7054a1c8d5b1ab2991479a19027c515df539ca`; the original lane delivery was `958d2867efc0b48a0c325cc8ecf006fa83d617f9`. The subsequent correction below changes replay and its checks without another live pull. No main, branch-map, production or sibling-lane files were changed; no push or PR was made.

The selected flow/version/key follows the frozen [API evidence](../../abs-api-research.md) §§4–5 and [continuity evidence](../../abs-series-continuity.md) F1–F6. Existing specialist notes are unchanged. Research Bot owns synthesis and any subsequent evidence reconciliation.

## Package identity, maintenance and runtime

| Finding | Evidence and qualification |
| :--- | :--- |
| **Verified:** the current repository is `bis-med-it/sdmx-rest4js`; the old `sosna/sdmx-rest4js` locator resolves to it. | GitHub repository API `full_name`/`html_url`, [S1]. This establishes repository ownership, not a guarantee of support. |
| **Verified:** install `sdmx-rest`, not `sdmx-rest4js`. | `npm view sdmx-rest version repository license engines --json` returned `2.20.0`; `npm view sdmx-rest4js version repository --json` returned `E404`, [S2]. npm lists maintainer `sosna`. |
| **Verified:** latest published npm version and GitHub release observed were `2.20.0`, published 2022-08-05 at `06:33:20.296Z` and `06:32:50Z`, respectively. | [S2], [S3]. Release tag points to `f2807f934f6e17c630c5eb8c346ccd7d811c1aa4`. This does not make the current repository abandoned. |
| **Verified:** current main was `73d0f400ff47994e581c94a0e44a2f6a19e2992d`, dated 2026-09-16 `07:29:05Z`, message `fix vulnerabilities`. | GitHub commit API and retained checkout, [S1], [S4]. |
| **Verified:** published npm package declares Node `>=10`, ISC licence, CommonJS and dependencies `es6-promise@4.2.8`, `isomorphic-fetch@3.0.0`. | Installed package metadata/LICENSE, registry metadata and [release source S3]. This is a declared minimum, not a recommendation to use an old Node runtime. |
| **Verified:** current repository source declares Node `>=22`, Apache-2.0 and TypeScript; it uses global Fetch and compiles to CommonJS. | Current package.json, LICENSE, tsconfig.json and src/index.ts at [S4]. **Not tested as a built package here.** Its unchanged package version string does not make it byte-equivalent to the npm tarball. |
| **Inferred from published dependencies/source:** Node and browser bundler use are intended; the published transport imports isomorphic-fetch, whose browser entry uses whatwg-fetch and Node entry uses node-fetch. | Installed dependency metadata and release source [S3]. This study tested **Node only**. It did not verify browser bundles, browser CORS, forbidden-header handling or live browser ABS requests. A CommonJS package is not automatically a direct browser script. |

**Decision implication (proposed design):** select and review an exact distribution before implementation. Use the npm tarball's ISC terms for the npm version tested here; do not silently apply current main's Apache licence or Node minimum to it. A source-pinned build of current main would require a separate build and interoperability evaluation. No Tony decision is needed to finish this study; production package adoption remains with the coordinator/Tony.

## Protocols, formats and capability boundaries

**Verified from release source/documentation [S3], not an all-format interoperability test:** the query API covers data, structural metadata, availability and schema queries. It supports the older REST v1 URL family associated with SDMX 2.1 and REST v2.0.0 associated with SDMX 3.0. These are different numbering axes from message versions and dataflow versions. The enumerated media types include SDMX-ML 2.1 generic/structure-specific/time-series, SDMX-ML 3.0 data, SDMX-JSON data 1.0 draft/CTS/final and 2.0, SDMX-CSV 1.0/2.0, and XML/JSON structural metadata. Enumerating or requesting a format does **not** establish a parser for it.

**Verified from executed path and source [S3]:** `request` returns response text after its HTTP status check; `request2` exposes the Fetch response, including headers/status. Neither constructs an ingestion table, discovers economic series equivalence or resolves a DSD-pinned codelist for the caller. `checkMediaType` is an optional exported helper and is **not automatically invoked by `request`** in the installed release. The prototype uses `request2`, explicitly checks status and content type, and decodes SDMX-JSON 2.0 with its own narrow adapter.

**Verified, scoped local test:** `getService('ABS')` throws `ABS is not in the list of predefined services`. A custom ABS service works. The study config specifies generator dialect `api: "v1.4.0"` to produce the ABS-compatible v1 route; this is not a claim that ABS implements every REST 1.4 feature. Omitting `api` chooses the library's REST v2.0.0 default and the bounded old-style query throws `start not allowed in v2.0.0`. Current main still enumerates only through REST v2.0.0, and [issue 200](https://github.com/bis-med-it/sdmx-rest4js/issues/200), created 2026-07-02, remained open for REST v2.1.0 support when checked. Official SDMX REST had a newer release [v2.2.2, 2025-08-21](https://github.com/sdmx-twg/sdmx-rest/releases/tag/v2.2.2); this library is not verified against that specification.

**Verified provider documentation [S5]:** ABS describes its Beta API as SDMX 2.1 and offers XML, JSON and CSV. It warns that data may lag website releases and availability is not guaranteed. **Verified SIS-CC documentation [S6]:** the .Stat API cheat sheet derives from REST 1.5 but explicitly warns that not every standard feature is implemented. Neither source substitutes for an ABS probe. Only SDMX-JSON 2.0 data/structure were exercised against ABS by the final library prototype.

| Ingestion concern | Library contribution and observed limits |
| :--- | :--- |
| Dataflows, DSDs, codelists | **Verified:** query builders express agency/ID/exact version and `references=all`. The final probe returned exact DSD `ABS:CPI(2.0.0)` and the referenced codelists. **Adapter responsibility:** parse references, enforce key arity, select exact agency/ID/version and resolve labels. No automatic structural drift monitoring. |
| Multidimensional observations | **Verified locally:** the query builder accepts multi-coordinate keys; the adapter decoded real series/time indices and a synthetic flat layout with multiple observation dimensions. **Unverified:** real ABS cross-sectional/AllDimensions responses. Dataset dimensions and dimension-group attributes are explicitly rejected by this small adapter. |
| Missing values, status, unit, multiplier, adjustment | **Verified locally:** raw messages are available to the caller; synthetic null versus zero, `OBS_STATUS=m`, unit and multiplier are preserved by the adapter. Live CPI had no explicit-missing row, no OBS_STATUS and no delivered UNIT_MULT; none was invented. TSEST/FREQ codes and pinned labels are retained. No library economic interpretation was found in the inspected request/query modules. |
| Bounded retrieval | **Verified:** final requests explicitly pin the flow version and include both bounds; metadata validates five key coordinates first. The underlying library accepts unbounded/unversioned queries, so the adapter's config guard is essential. |
| HTTP failures, retries, rate handling | **Verified synthetic tests:** `request2` resolves a 429 response and exposes `Retry-After`; `checkStatus` rejects it. Adapter rejects recorded 404, 429 and interrupted transport. **Source inference [S3]:** inspected request path has no automatic retry/backoff/splitting/rate scheduler. The study retries nothing automatically. Real ABS throttling/limit responses were not provoked. |
| Provenance, coverage, revisions, reconciliation | **Proposed production work:** durable immutable raw/metadata storage, complete failure manifests, coverage basis by series, structural comparison/quarantine, revision ledger, release cadence monitoring, source-vintage alignment, licence records, canaries and published-table reconciliation remain pipeline responsibilities. The study's count check proves only its configured Cartesian series/period scope. |

## Final ABS library probe and retained evidence

**Verified scoped probe:** run `12a9cc8a-efa2-4bbf-ab83-afc1b5caf330`, processing commit `9f7054a1c8d5b1ab2991479a19027c515df539ca`, Node `v22.23.1`, npm `12.0.2`, `sdmx-rest@2.20.0`. Exact requests generated and executed by the library:

```text
GET https://data.api.abs.gov.au/rest/dataflow/ABS/CPI/2.0.0?detail=full&references=all
Accept: application/vnd.sdmx.structure+json;version=2.0.0
UTC: 2026-12-10T23:10:02.605Z to 2026-12-10T23:10:04.531Z
HTTP 200; completed transport; decoded entity bytes: 387558

GET https://data.api.abs.gov.au/rest/data/ABS,CPI,2.0.0/1.10001.10.50.M/all?detail=full&includeHistory=false&startPeriod=2025-09&endPeriod=2025-11
Accept: application/vnd.sdmx.data+json;version=2.0.0
UTC: 2026-12-10T23:10:04.536Z to 2026-12-10T23:10:04.674Z
HTTP 200; completed transport; decoded entity bytes: 12491
expected=3 actual=3 populated=3 explicit_missing=0
```

The configured expected coverage is **inferred** from one selected monthly key and the three named historical months; all three were directly observed. This is neither a current-release check nor evidence for full-history completeness. Key order was **verified from the returned pinned DSD**: `MEASURE.INDEX.TSEST.REGION.FREQ`, five coordinates. Pinned codelists verified in this metadata response:

| Component | Codelist version |
| :--- | :--- |
| MEASURE | ABS:CL_CPI_MEASURES(1.1.0) |
| INDEX | ABS:CL_CPI_INDEX(1.0.0) |
| TSEST | ABS:CL_TSEST(1.0.0) |
| REGION | ABS:CL_CPI_REGION(1.1.0) |
| FREQ | ABS:CL_FREQ(1.0.0) |
| UNIT_MEASURE | ABS:CL_UNIT_MEASURE(1.0.0) |
| OBS_STATUS | ABS:CL_OBS_STATUS(1.0.0) |
| DECIMALS | ABS:CL_DECIMALS(1.0.0) |
| BASE_PERIOD | ABS:CL_BASE_PERIOD(1.1.0) |

**Verified interoperability wrinkle:** final response Content-Type values included `; version=2.0.0; charset=utf-8`. The optional library checker reported `Not an SDMX format` because its exact known-format match does not tolerate charset. Earlier `live-01` also returned structure parameters in order `; charset=utf-8; version=2.0.0`, exposing an initial bug in the study's own parameter stripping; that failed run is retained. The corrected adapter removes only charset regardless of its position and requires the requested media type and version. This does not modify the installed library or weaken observation checks.

All following original paths are outside Git. A retained copy now exists at `/Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/javascript-958d286/`; its 470 regular files were independently hash-inventoried during the relocation correction below. The original `/private/tmp/abs-sdmx-javascript-20261211/` remains intact but is not required by corrected replay. The Fetch stack transparently decoded gzip; hashes identify retained **decompressed entity bytes**, not compressed wire bytes. Response headers remain in the manifest; compressed Content-Length therefore differs from the retained byte count.

| File under `/private/tmp/abs-sdmx-javascript-20261211/live-03/` | SHA-256 |
| :--- | :--- |
| metadata.bin | `5d63b0973e32bfbd9f8884933d6f5de0155c25455bdb37ac5f3c2cdeadac1158` |
| data.bin | `f3447f554783d026f86a0e3d5fce07025b47c51b337f0482efaad021552e4ca8` |
| normalized.json | `9b1802f9d681fa3e65bd66558c55b8fa72954d856a605bc8a4cfde240f14b4da` |
| manifest.json | `c8d8395020d4b3f0789e0d6026e93ae88c9e4960c5b75a34ead12182ad583341` |

Full commands/output are in `live-03.log`, `replay-03.log`, `self-check.log` in the parent evidence directory. Earlier `live-01/` preserves the failed adapter MIME check; `live-02/` preserves the successful precursor. Exploratory `inspect-metadata.json` was a **raw-curl baseline only**, not a library test; `inspect-data.json` came from an earlier `sdmx-rest.request2` experiment. Final evidence uses only the committed prototype. Registry snapshots, repository metadata, release/tag/issue JSON and the source checkout `upstream/` are also retained there.

Sample normalized row from the final run (**verified delivery, economic acceptance unverified**):

```json
{
  "agency_id": "ABS", "dataflow_id": "CPI", "dataflow_version": "2.0.0",
  "series_key": "1.10001.10.50.M", "time_period": "2025-09", "obs_value": 100,
  "obs_status": null, "base_period_status": "quarantined",
  "base_period_check": "Not implemented; delivered base retained without semantic acceptance",
  "run_id": "12a9cc8a-efa2-4bbf-ab83-afc1b5caf330",
  "source_release": "unknown", "source_vintage": "unknown", "unit_mult": null,
  "MEASURE": "1", "INDEX": "10001", "TSEST": "10", "REGION": "50", "FREQ": "M",
  "TIME_PERIOD": "2025-09", "BASE_PERIOD": "25", "UNIT_MEASURE": "IN",
  "MEASURE_label": "Index numbers", "INDEX_label": "All groups CPI",
  "TSEST_label": "Original", "REGION_label": "Australia", "FREQ_label": "Monthly",
  "BASE_PERIOD_label": "Sep 2025 = 100.0", "UNIT_MEASURE_label": "Index Numbers"
}
```

The adapter conservatively marks a delivered base `quarantined` because it implements no semantic contradiction check; this is **not evidence of an ABS base defect** in this row. No publication gate or delivered dataset is claimed. JSON parsing retains numeric value but not lexical precision (`100.0` becomes numeric `100`); original lexical delivery is retained in raw bytes. Fetch time, message preparation time and Last-Modified are not treated as source release/vintage. Rights text points to the frozen [licence evidence](../../abs-data-licence.md); product-specific distribution clearance and complete attribution remain unverified, and no dataset is distributed.

## Reproduction and checks

Study files: [prototype](../prototypes/javascript/study.cjs), [synthetic checks](../prototypes/javascript/self-check.cjs), [request config](../prototypes/javascript/study-config.json), [package pins](../prototypes/javascript/package.json), [lockfile](../prototypes/javascript/package-lock.json). Commands run from this lane's repository root:

```sh
study_runtime=$(mktemp -d /private/tmp/abs-sdmx-javascript-runtime-XXXXXX)
cp docs/research/sdmx-ingestion/prototypes/javascript/package*.json "$study_runtime/"
(cd "$study_runtime" && npm ci --ignore-scripts)
export STUDY_RUNTIME="$study_runtime"
node docs/research/sdmx-ingestion/prototypes/javascript/self-check.cjs

# Explicit opt-in live mode: always choose a fresh external directory.
node docs/research/sdmx-ingestion/prototypes/javascript/study.cjs --live /private/tmp/abs-sdmx-javascript-new-run

# No ABS or other network call occurs on this replay path.
node docs/research/sdmx-ingestion/prototypes/javascript/study.cjs --replay /Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/javascript-958d286/live-03
```

**Verified commands actually run:** `npm ci --ignore-scripts` in `/private/tmp/abs-sdmx-javascript-20261211/runtime-reproduction` printed `added 8 packages, and audited 9 packages` and `found 0 vulnerabilities`. This is an install-time report, not a security review. `npm ls --depth=1` showed `sdmx-rest@2.20.0`, `es6-promise@4.2.8`, `isomorphic-fetch@3.0.0`; the lock also pins node-fetch `2.7.0`, whatwg-fetch `3.6.20`, whatwg-url `5.0.0`, tr46 `0.0.3` and webidl-conversions `3.0.1`, with registry integrities. `node --check` succeeded for both `.cjs` files. An initial npm `--prefix` install produced a nonportable lock on this machine; generating it from the isolated directory and testing a fresh `npm ci` corrected that artifact.

With `STUDY_RUNTIME=/private/tmp/abs-sdmx-javascript-20261211/runtime-reproduction`, these exact commands ran successfully:

```text
node docs/research/sdmx-ingestion/prototypes/javascript/self-check.cjs
12 passed; 0 failed

node docs/research/sdmx-ingestion/prototypes/javascript/study.cjs --live /private/tmp/abs-sdmx-javascript-20261211/live-03
counts: expected=3 actual=3 populated=3 explicit_missing=0
normalized_sha256: 9b1802f9d681fa3e65bd66558c55b8fa72954d856a605bc8a4cfde240f14b4da

node docs/research/sdmx-ingestion/prototypes/javascript/study.cjs --replay /private/tmp/abs-sdmx-javascript-20261211/live-03
normalized_sha256: 9b1802f9d681fa3e65bd66558c55b8fa72954d856a605bc8a4cfde240f14b4da
```

Replay retains the same run_id and checks raw hashes/config/request URLs before decoding, so the two normalized hashes match without exclusions. Synthetic checks exercise the **actual library transport/query path over a loopback HTTP server**, not live ABS: null versus zero, status/unit/multiplier preservation, multidimensional indexing, unexplained missing row rejection, exact codelist lookup, DSD arity/bound guards, exact generated URLs, two charset parameter orders, 429/Retry-After, 404 and truncated transport. Temporary synthetic evidence is identified in `self-check.log`. No offline test calls ABS. The final small coverage check does not replace reconciliation canaries; none were run because this study has no production pipeline or published-table comparator.

## Relocatable replay correction

**Verified regression and correction, checked 2026-12-11 local:** the original replay in `958d286` read absolute `requests.*.raw_path` strings from the manifest, so copying the complete evidence directory did not make it self-contained. Before changing the implementation, replay of the retained `live-03` snapshot with Node filesystem permissions excluding the old temporary directory failed at `fs.readFileSync(r.raw_path)` with `Access to this API has been restricted`. The new CLI regression also failed against the original implementation with `ENOENT` for a synthetic `original/metadata.bin` after its directory was renamed. These are replay failures, not new ABS observations.

Corrected replay reads only `manifest.json`, `metadata.bin` and `data.bin` directly within the caller-supplied directory. Historical `raw_path` strings stay untouched as provenance and never select a replay input; there is no fallback to their old locations. The manifest and snapshots must be regular files, with symbolic links rejected using both a type check and `O_NOFOLLOW` on open. Snapshot bytes and lengths must match their original manifest records; request URL, Accept, recorded config hash, embedded config and reconstructed normalized hash are also checked. Replay reports the exact original manifest SHA-256 and actual local snapshot paths separately from the unchanged request records. It writes no evidence files. The checks establish integrity against the supplied manifest and study config, not authenticity of an independently rewritten manifest; retain the known manifest hash below as the external reference.

The existing retained snapshot replays without changing its manifest or raw files. A permission-restricted run allowed reads only of the study directory, retained runtime and retained `live-03` directory, so the original temporary paths could not be read. Exact validation commands, from the lane repository root:

```sh
export STUDY_RUNTIME=/Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/javascript-958d286/runtime-reproduction
node --experimental-permission \
  --allow-fs-read="$PWD/docs/research/sdmx-ingestion/prototypes/javascript" \
  --allow-fs-read="$STUDY_RUNTIME" \
  --allow-fs-read=/Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/javascript-958d286/live-03 \
  docs/research/sdmx-ingestion/prototypes/javascript/study.cjs \
  --replay /Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/javascript-958d286/live-03
node docs/research/sdmx-ingestion/prototypes/javascript/self-check.cjs
node --check docs/research/sdmx-ingestion/prototypes/javascript/study.cjs
node --check docs/research/sdmx-ingestion/prototypes/javascript/self-check.cjs
git diff --check
```

Quoted results: `normalized_sha256: 9b1802f9d681fa3e65bd66558c55b8fa72954d856a605bc8a4cfde240f14b4da`; `manifest_sha256: c8d8395020d4b3f0789e0d6026e93ae88c9e4960c5b75a34ead12182ad583341`; `expected=3 actual=3 populated=3 explicit_missing=0`; `20 passed; 0 failed`. Both syntax checks and `git diff --check` exited zero. The eight added CLI checks cover relocation after the synthetic original directory becomes absent, unchanged manifest bytes, no fallback even when an old data path exists, wrong bytes, swapped files, snapshot/manifest symlinks, malicious path redirection and altered embedded config. The original twelve checks remain in place. No live ABS pull was issued for this correction.

New validation logs are retained separately at `/Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/javascript-relocation-fix/`: `permission-replay.log`, `self-check.log`, `retained-before.json` and `retained-after.json`. The inventories cover the complete original retained directory, not the new log directory; `470 regular files hash-matched; changed=0 missing=0 added=0`. The original temporary and retained `live-03` files also still match the four hashes in the earlier evidence table. No original manifest, request, raw response or normalized output was edited, renamed or removed. Integration remains subject to Research Bot's review process.

## Alternatives and remaining work

**Verified package metadata/documentation [S7]:** SIS-CC's `@sis-cc/dotstatsuite-sdmxjs@10.7.0`, published 2026-01-26 `14:21:11.868Z`, is a relevant modern parser candidate: MIT, declared Node `>=18.*`, CJS/ESM distribution and package gitHead `b56867245a78a8647b762d5367eba520573a864f`. Its documentation describes SDMX parsers used by Data Explorer and Data Lifecycle Manager. **Unverified here:** exact SDMX-JSON 2.0/ABS payload coverage, missing-value treatment, retry behavior and suitability as an unattended ingestion engine. It was surveyed, not installed or substituted for sdmx-rest. A source-pinned current sdmx-rest4js build is another candidate, with the runtime/licence differences above. A raw Fetch implementation is a baseline transport option only; it still requires protocol parsing and every ingestion invariant.

**Proposed design:** JavaScript can perform this bounded ABS pull, but the named library should be treated as a query/transport helper rather than an ingestion engine. Adoption should be conditional on deciding npm release versus reviewed source build, supplying a tested parser and durable provenance, and validating the repo's coverage/revision/reconciliation requirements. No material unresolved choice blocks completion of this research lane. Browser interoperability, other media formats, actual ABS failure/rate responses, current-source build tests, release-day availability, full DSD semantics, decimal-preserving output and economic reconciliation remain explicitly unverified; the reproduction commands cover the tested Node path, and further scoped tests are needed for those claims.

## Source register

All checked 2026-12-11 local / 2026-12-10 UTC. Source dates are reported separately from check dates. Online acquisition used agent-reach's GitHub CLI and Jina web paths plus the npm registry; web search was discovery only.

- **S1:** [GitHub current repository API](https://api.github.com/repos/bis-med-it/sdmx-rest4js), fields full_name/default_branch/archived and [old repository locator](https://api.github.com/repos/sosna/sdmx-rest4js); metadata undated. `gh api repos/sosna/sdmx-rest4js --jq '{full_name,html_url,archived,default_branch}'` returned BIS ownership and `archived:false`. Retained `repository.json`.
- **S2:** [npm registry package metadata](https://registry.npmjs.org/sdmx-rest), dist-tags/time/versions. Published release date 2022-08-05; retained `npm-sdmx-rest-metadata.json`. npm install integrity is in the committed lockfile.
- **S3:** [release v2.20.0](https://github.com/bis-med-it/sdmx-rest4js/releases/tag/v2.20.0), dated 2022-08-05; exact [release package.json](https://github.com/bis-med-it/sdmx-rest4js/blob/f2807f934f6e17c630c5eb8c346ccd7d811c1aa4/package.json), [request implementation](https://github.com/bis-med-it/sdmx-rest4js/blob/f2807f934f6e17c630c5eb8c346ccd7d811c1aa4/src/index.coffee), [API version enum](https://github.com/bis-med-it/sdmx-rest4js/blob/f2807f934f6e17c630c5eb8c346ccd7d811c1aa4/src/utils/api-version.coffee) and [media types](https://github.com/bis-med-it/sdmx-rest4js/blob/f2807f934f6e17c630c5eb8c346ccd7d811c1aa4/src/data/data-format.coffee). Installed tarball/lib files and LICENSE retained in runtime-reproduction/node_modules; `releases.json`, `tag-2.20.0.json` retained.
- **S4:** [current pinned source](https://github.com/bis-med-it/sdmx-rest4js/tree/73d0f400ff47994e581c94a0e44a2f6a19e2992d), commit dated 2026-09-16. Sections/files: README, package.json, LICENSE, tsconfig.json, src/index.ts, src/service/service.ts, src/utils/api-version.ts. Retained `upstream/`, `current-commit.json`, `issue-200.json`. Current package.json SHA-256 `0ff5640f260693b4c4bc7c5c005cf3ada24132a3d7c2cf1c1a8339a381283317`.
- **S5:** [ABS Data API user guide](https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide), sections About the Beta, System Updates, Base URL, Data Formats; page publication date unstated in retrieved text, System Updates explicitly refers to 2024-11-29. Retained `abs-user-guide.txt`. `curl -fsSL 'https://r.jina.ai/https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide'` supplied the text. API behavior claims above use the final live requests, not this documentation alone.
- **S6:** [SIS-CC Querying structures and data](https://sis-cc.gitlab.io/dotstatsuite-documentation/docs/apis/querying-data/), sections Introduction, Data queries; source text undated, Jina reported published-time/header 2026-12-04 `13:03:45 GMT` (not assumed to be the authored date). Retained `sis-cc-querying.txt` using the corresponding `r.jina.ai` URL.
- **S7:** [SIS-CC npm metadata](https://registry.npmjs.org/@sis-cc%2Fdotstatsuite-sdmxjs) and [source repository](https://gitlab.com/sis-cc/.stat-suite/dotstatsuite-sdmxjs), README/package metadata; release date 2026-01-26. Retained `npm-sdmxjs-metadata.json`, `sdmxjs-readme.json`, acquired with `npm view '@sis-cc/dotstatsuite-sdmxjs' version repository license engines time --json` and `npm view '@sis-cc/dotstatsuite-sdmxjs' readme --json`.

Tool note: the installed `agent-reach check-update` command returned `BAD_INPUT: unknown command or channel: check-update`; no tool update was attempted. This did not block the GitHub/web acquisition paths.

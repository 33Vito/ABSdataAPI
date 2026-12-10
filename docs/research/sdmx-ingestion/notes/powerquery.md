# Power Query SDMX ingestion: lane evidence and minimal prototype

Checked: 2026-12-11 Australia/Adelaide (live requests occurred 2026-12-10 UTC). This is a research lane contribution for the coordinating Research Bot, not the final synthesis or a production implementation.

## Result and scope

**Verified:** the named distribution is **SIS-CC SDMX**, provided by SIS-CC, exposed as `SDMX.Contents(url, Option, optional Language)` in Power Query. Microsoft documents Power BI semantic models and Power Query Online, with anonymous access and CSV-only import. ABS itself documents using this connector. The provider's public source and downloadable `SDMX.mez` are pinned below. [S1, S2, S3, S5]

**Initial discovery at study commit `7203703`:** no usable M evaluation engine, Power BI Desktop, Excel application, PQTest, or installed SIS-CC connector was established in the inspected local paths. The three proposed M queries **parse**, but **neither M evaluation nor SIS-CC execution ran**. The separate curl/Python request and replay tests succeeded; they are not an M runtime or connector test. See the commands and scope below.

**Free-runtime follow-up, 2026-12-11 — setup attempted, M results still unverified:** the follow-up authorization superseded the initial installation restriction. Downloaded Microsoft SDK Tools `2.160.2` and comparison `2.150.3`, installed an isolated native .NET `10.0.16` runtime, and, after explicit coordinator approval, installed Apple's free Rosetta prerequisite without `sudo`, credentials or an administrator prompt. Portable Wine `11.0`/Mono `10.4.1` and Wine `11.23`/Mono `11.3.0` were unpacked outside the checkout with separate prefixes. The genuine Microsoft executable reports `Application=2.160.2`, `MashupEngine=2.160.29.0`, but both synthetic connector tests and plain `1 + 1` evaluation fail with `Couldn't impersonate token.` and no result rows; exit code zero does not mean success. Native attempts fail on Windows binary/runtime/architecture requirements. No security or impersonation bypass was attempted. The nine prepared M semantic checks did not pass, and no live SIS-CC query was attempted after offline failure. Full licence/platform evidence, pinned downloads, exact commands/errors, timestamps, footprint and remaining prerequisites are in [runtime setup and attempts](../prototypes/powerquery/runtime-setup.md) and [runtime pins](../prototypes/powerquery/runtime-pins.json). New evidence is under `/tmp/absdataapi-powerquery-runtime-20261211/`; the coordinator's retained `powerquery-7203703` snapshot was not changed.

Initial HEAD: `9cf75cfd5a9960397a664d493c526f265d3dc522`, matching the dispatched frozen base. Initial clean branch was `33Vito/research/SDMX-ingestion-powerquery`; this workspace switched to the required `research/SDMX-ingestion-powerquery` before file edits. Prototype processing commit: `835d2f9d753064048f82b98b4fd0323ba68632dd`. The final note commit is reported through the worker handoff. No main/other worktree edits, push, PR, GUI install, login, remote-machine access, or production-path changes were performed.

## Primary sources and pins

All sources were checked 2026-12-11 local / 2026-12-10 UTC. Source dates below are the sources' own dates, not inferred release dates. Retained documentation was acquired through agent-reach's Jina web route; GitLab source/API and GitHub source were read directly. Full third-party sources and downloaded packages remain outside Git.

| ID | Exact source and section | Source date / pin | Evidence classification |
| --- | --- | --- | --- |
| S1 | [Microsoft SIS-CC SDMX reference](https://learn.microsoft.com/en-us/power-query/connectors/sis-cc-sdmx), Summary, Supported capabilities, Parameters, Connect from Power Query Desktop, Limitations | Page last updated 2026-12-02 | Verified documentation: Preview/Beta, products, anonymous, function parameters, CSV-only |
| S2 | [Microsoft connector index](https://learn.microsoft.com/en-us/power-query/connectors/), SIS-CC SDMX row | Undated in retained content | Verified documentation: Excel **No**, Power BI **Yes**, Power Query Online **Yes**; host support is not universal |
| S3 | [SIS-CC source](https://gitlab.com/sis-cc/sdmx-tools/sdmx-power-bi/-/blob/bb35f4a437f0f5bcf5424c139dffa12d47832197/SDMX.pq), lines 1–90; [README](https://gitlab.com/sis-cc/sdmx-tools/sdmx-power-bi/-/blob/bb35f4a437f0f5bcf5424c139dffa12d47832197/README.md); [LICENSE](https://gitlab.com/sis-cc/sdmx-tools/sdmx-power-bi/-/blob/bb35f4a437f0f5bcf5424c139dffa12d47832197/LICENSE) | Repository HEAD `bb35f4a437f0f5bcf5424c139dffa12d47832197`, 2026-01-15T08:47:13+01:00; source attribute version `1.0.0` | Verified source contents; behavioral conclusions from code are **inferred**, not executed |
| S4 | [SIS-CC manual installation](https://sis-cc.gitlab.io/sdmx-tools/documentation/using-sdmx-powerbi-connector/installation-instructions/), Step by step; [usage](https://sis-cc.gitlab.io/sdmx-tools/documentation/using-sdmx-powerbi-connector/how-to-use/), Step by step | Undated | Verified documentation of manual `.mez` distribution and parameters |
| S5 | [ABS Tutorials & links](https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide/tutorials-links), Power BI | Undated in retained content | Verified provider documentation: Power BI includes SIS-CC SDMX and can pull ABS data; not an ABS maintenance guarantee for the connector |
| S6 | [Power BI Desktop requirements](https://learn.microsoft.com/en-us/power-bi/fundamentals/desktop-get-the-desktop), Minimum requirements | Undated in retained content | Verified documentation: Windows requirement, .NET and WebView2 prerequisites; no native macOS Desktop path documented here |
| S7 | [PQTest overview](https://learn.microsoft.com/en-us/power-query/sdk-tools/pqtest-overview); [SDK source package manifest](https://github.com/microsoft/vscode-powerquery-sdk/blob/c8c4978c582bd676f3d348c693e6eb28b68f4893/package.json) | PQTest page 2026-07-13; SDK source `c8c4978c582bd676f3d348c693e6eb28b68f4893`, 2026-11-30 | Verified documentation/source: SDK supplies `PQTest.exe`; this is separate from language syntax support and was not installed |
| S8 | [Web.Contents status handling](https://learn.microsoft.com/en-us/power-query/handling-status-codes), Automatic retry, Authentication exceptions | 2026-07-13 | Verified engine documentation, not locally exercised behavior |
| S9 | [ABS troubleshooting](https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide/troubleshooting), API limits | Undated in retained content | Verified provider documentation: response time/size limits; no stress test performed |
| S10 | [GitLab tags API](https://gitlab.com/api/v4/projects/25384106/repository/tags), [releases API](https://gitlab.com/api/v4/projects/25384106/releases), [source history](https://gitlab.com/api/v4/projects/25384106/repository/commits?path=SDMX.pq&per_page=3), [binary history](https://gitlab.com/api/v4/projects/25384106/repository/commits?path=SDMX.mez&per_page=3) | Live checked; tags and releases both `[]`; `.pq` last change 2021-03-24, `.mez` last change 2021-03-25 | Verified narrow maintenance snapshot; not proof of abandonment or of the bundled Power BI build's age |
| S11 | [Microsoft M parser](https://github.com/microsoft/powerquery-language-services/tree/master/packages/powerquery-parser), README; [npm package 6.1.0 metadata](https://registry.npmjs.org/@microsoft/powerquery-parser/6.1.0) | Package `6.1.0`, MIT, Node >=22; README undated | Verified package metadata and successful local syntax parsing; not an evaluator |

The source license is **MIT**, copyright OECD 2021–2026. Its permission/copyright notice must accompany redistributed copies or substantial portions. This study invokes the API and does not vendor upstream source/binaries. The `.mez` ZIP has no LICENSE entry, so anyone redistributing it should retain the separately pinned upstream LICENSE. Power BI and its hosted service are proprietary Microsoft products; the connector's MIT license does not grant a runtime/service entitlement. No service access or entitlement was tested. ABS data rights remain distinct: follow the existing [ABS licence evidence](../../abs-data-licence.md) before distribution; this study makes no dataset-distribution clearance claim. [S3; existing licence note at frozen base]

Distribution details verified by inspection:

- Downloadable [SDMX.mez at the pinned commit](https://gitlab.com/sis-cc/sdmx-tools/sdmx-power-bi/-/raw/bb35f4a437f0f5bcf5424c139dffa12d47832197/SDMX.mez): SHA-256 `12eda53f1c734dd9bd04d154cbd1e1b501ad516777246cce3ba4c79dfd5c3c04`.
- The ZIP's `SDMX.m` equals checked-in `SDMX.pq` after decoding UTF-8 BOMs. That source declares version `1.0.0`. No versioned release/tag was returned by S10. A commit and artifact hash are therefore stronger pins than the source version attribute alone.
- The **built-in Microsoft-distributed connector was not extracted or inspected**. Its equivalence to this public `.mez` is unverified; do not assign the `.mez` hash to a Power BI installation. [S3, S10; local ZIP/source comparison]

## Supported hosts, installation and exact query import

**Verified documentation:** normal Power BI Desktop usage is **Get Data → All → SIS-CC SDMX → Connect**, then data query URL, display option, optional language, anonymous connection, and Load/Transform Data. This is the documented built-in distribution; no custom extension installation is required by these steps. The current Microsoft index also lists Power Query Online; its deployment, authentication and entitlements were not tested here. Excel is not listed as supporting this connector. A general ability to run M in an Excel version does not make `SDMX.Contents` available there. [S1, S2, S5]

**Verified provider manual path:** the older SIS-CC instructions copy `SDMX.mez` to `[Documents folder]\Power BI Desktop\Custom connectors`, then change Desktop's Data Extensions setting to allow unvalidated extensions and restart. These are recorded installation instructions, **not actions performed or permission to weaken local settings**. Prefer the documented built-in entry when available; manually loading an artifact requires reviewing its exact bytes and host compatibility. [S4]

**Proposed design / execution unverified:** to run the delivered study in a supported M host which exposes `SDMX.Contents`:

1. Use an approved Power BI Desktop installation on supported Windows. Record **Help → About** build, OS, connector distribution and, for a custom distribution, its SHA-256 and LICENSE. No exact installed host version is available from this Mac; do not invent one. Microsoft's documented prerequisites include Windows 10/Server 2016 or later, .NET >=4.7.2, Microsoft Edge and WebView2 >=95.0.1020.30; see S6 for current full requirements.
2. Copy the entire [prototype directory](../prototypes/powerquery/) to a readable local directory. Keep `study-config.json` and `synthetic.csv` beside the three `.pq` files. For Windows paths in the query, use forward slashes, for example `C:/Studies/powerquery`.
3. In Power Query Editor, create a **Blank Query**, open **Advanced Editor**, replace its contents with [study-config.pq](../prototypes/powerquery/study-config.pq), change `StudyDirectory` to that directory and name the query **PowerQueryStudy**. It reads the local JSON record; it does not contact ABS.
4. Create another Blank Query named **fxNormalize**, and paste [normalize.pq](../prototypes/powerquery/normalize.pq). Create a third named **AbsCpi**, and paste [abs-cpi.pq](../prototypes/powerquery/abs-cpi.pq). These files are expression text for Advanced Editor, not a `.mez`, `.pbix` or an executable launched by opening the file.
5. Leave `EnableLive = false` for the first refresh. This is intended to read the hand-authored fixture through the same normalizer: two rows, one populated value `123.45`, one null observation with `OBS_STATUS=M`. It asserts those counts. This **actual M path remains unverified**; the synthetic numbers are not ABS data. A host may resolve `SDMX.Contents` while binding the expression even in offline mode, so use a host exposing that connector.
6. For an explicit live run, change only `EnableLive = true`, keep **Show codes only**, verify the fully pinned URL below, choose Anonymous for the ABS source, and refresh/preview. The connector call is `SDMX.Contents(Bounded, Config[display_format], Config[language])`. Reject a prompt/contact to an unexpected provider and inspect the host's actual connector: public-source `TestConnection` is discussed below. Local-file/web privacy-combination behavior also needs host verification; do not disable privacy checks to force a refresh.
7. Inspect `obs_value`, `obs_status`, unit, adjustment code, full identity, expected quarters, and missing count before any use. Keep automatic numeric type conversion out of the query: source observation text is preserved. This M example does not produce an immutable raw-response manifest, pin metadata snapshots, establish a release vintage or clear quarantines. Do not publish its table as a compliant pipeline output.

At the initial study commit, no install step above was executed. Runtime dependencies/pins are recorded in [dependency-pins.json](../prototypes/powerquery/dependency-pins.json). The follow-up authorization then allowed free local setup, with the compatibility attempts documented above; it did not establish a working supported M host. Power BI's bundled connector remains untested. No remote machine, cloud login, Windows installation or paid service was used.

## Connector behavior and ingestion gaps

| Topic | Verified documentation or source fact | Inference / unverified / remaining pipeline responsibility |
| --- | --- | --- |
| Formats / versions | S1 calls the supported input “SDMX-CSV 2.1”; SDMX-ML and SDMX-JSON import are explicitly unsupported. Source `DisplayFormatList` uses CSV media types. | This wording does not establish general SDMX REST 3.0 or SDMX-CSV 2.0 support. URL acceptance alone cannot prove protocol support. ABS REST 2.1 interoperability is documented by ABS and this HTTP slice worked; M interoperability remains unverified. |
| Parameterization | Two required text parameters (URL and display option), optional BCP 47 language. Source restricts URL scheme to HTTPS. Options: codes+labels, codes only, labels only. | There is no separate agency/version/key/date argument or pin validator in the connector. The caller must build and validate exact URL bounds. |
| Media types | Codes only: `application/vnd.sdmx.data+csv;labels=id`; other options: `application/vnd.sdmx.data+csv;file=true;labels=both`. Optional `Accept-Language`. | Only codes-only was replayed here. Labels-only rewrites headers/cells and discards code prefixes in source; avoid it for identity/join keys. Codes+labels is not already the required paired code/label schema. |
| Parsing and multiple dimensions | Source reads `Web.Contents`, chooses delimiter from character index 8 of the first line, then `Csv.Document` and `Table.PromoteHeaders`. | Inferred: long CSV dimension columns are retained; there is no multidimensional SDMX structure model. The delimiter heuristic assumes a suitable first header such as `DATAFLOW`; it is not proof of arbitrary CSV dialect support. This one-series sample does not test multi-series scale. |
| Discovery / structures | Public function takes a prepared data URL; the checked implementation has no dataflow/DSD/codelist request code. | Caller must discover dataflows, pin DSD and referenced codelist versions, validate key arity and semantics. The Python evidence harness does this scoped metadata check separately; the M example does not. |
| Missing / status / units | The checked source has no observation filtering, zero fill or numeric conversion; it returns the CSV table. | Inferred preservation of provider columns, not verified M semantics. Synthetic M handling is proposed and syntax checked. Separate Python checks preserve null/missing status and original text. The live CSV did not deliver UNIT_MULT; it is unknown, not assumed zero. |
| Limits / retries | No pagination, splitting, explicit timeout, rate budget or retry policy appears in checked connector source. S8 documents engine retries for 408/429/503/504/509, up to three retries with backoff and supported delta-seconds Retry-After. S9 states ABS 30-second maximum response time and 10MB response size. | Engine retries were not exercised. Unmodified retry of an oversized/timed-out slice does not implement the required split-on-limit policy. No 1M-row or 100K-row rule is established. The Python client uses a 40-second client deadline and byte guard, which are study settings, not newly measured gateway limits. |
| Connection preflight | Public source line 70 returns a hard-coded ILO URL from `TestConnection`, with a different dataflow and no exact version. It was not requested here. | Inferred risk: a host invoking that callback can contact an unrelated provider. Host invocation and built-in connector equivalence are unverified. Inspect/remediate the selected distribution before claiming every HTTP request follows repository pinning/bounds policy. |
| Provenance / revisions / reconciliation | No raw retention, hashing, version inventory, immutable revisions, completeness basis, release alignment or reconciliation implementation is present in checked source. | These remain pipeline work. Successful import is not complete ingestion, currentness, economic equivalence or a licence clearance. Tiny-study expected quarters do not prove provider-wide completeness. |

S3 source lines 7–10, 39–50, 54–66, 69–80 support this table; source behavior is explicitly inferred unless a separate test below establishes it. The connector remains in Microsoft's current catalog (Preview), so sparse public commit activity is insufficient to call it abandoned. There is no evidence of a rename requiring substitution. A modern supported route is the built-in connector rather than assuming an old manually loaded binary. An alternative custom M query using `Web.Contents` plus `Csv.Document` can make transport policy explicit, but would be a different implementation and was not silently substituted or engine-tested here. Power Query Online is a documented alternative host, not a local Mac runtime. [S1–S4, S7–S10]

## Local discovery, syntax check and separate Python checks

Commands were run from this workspace; stdout is retained under `/tmp/absdataapi-powerquery-20261211/evidence/`.

```sh
python3 docs/research/sdmx-ingestion/prototypes/powerquery/http_replay.py --discover
```

Quoted key output: `"platform": "macOS-27.2.1-arm64-arm-64bit-Mach-O"`; `PQTest`, `pqtest`, `dotnet`, `mono`, `wine`, `pwsh`, `code`: all `null`; `"host_apps": []`; `"cache_matches": []`; `"m_execution": "unverified: no available engine established"`. Timestamp: `2026-12-10T23:08:54.092200+00:00`. Scope: executable PATH, `/Applications`, `~/Applications`, and named Cursor/VS Code/NuGet caches in `runtime-discovery.json`; this is not a whole-disk proof that no engine binary exists anywhere. Read-only application-file discovery also found Orca's `powerquery-*.js` highlighting assets, which are not an evaluator. No GUI, Windows App remote connection or cloud account was opened.

The isolated syntax dependency install (no GUI, no global install) and command were:

```sh
npm install --prefix /tmp/absdataapi-powerquery-20261211/parser --ignore-scripts --no-audit --no-fund --save-exact @microsoft/powerquery-parser@6.1.0
node docs/research/sdmx-ingestion/prototypes/powerquery/check-syntax.js /tmp/absdataapi-powerquery-20261211/parser
```

Quoted output:

```text
abs-cpi.pq: Parse Ok (syntax only; M execution unverified)
normalize.pq: Parse Ok (syntax only; M execution unverified)
study-config.pq: Parse Ok (syntax only; M execution unverified)
```

Node `22.23.1`, npm `12.0.2`; parser `6.1.0`, `grapheme-splitter 1.0.4`, `performance-now 2.1.0`. The retained external npm lockfile and distribution integrity record locate the downloaded packages. This establishes syntax, not type checking, name resolution, host privacy behavior, connector availability, query folding or evaluation. No M runtime/package version was tested.

```sh
python3 docs/research/sdmx-ingestion/prototypes/powerquery/http_replay.py --synthetic
```

Quoted key output: `"test": "Python-only synthetic checks; no M engine"`, `"checks_passed": 8`, `"rows": 2`, `"populated": 1`, `"explicit_missing": 1`. Checks cover missing/status preservation, original numeric text and raw hash, wrong key, wrong period, duplicate, missing quarter and unpinned-version rejection. This Python normalizer is independent code; it does **not** validate M normalization. Standard-library CPython `3.13.0` and curl `8.7.1` are the HTTP dependencies, with no Python package install. A preliminary `urllib` source download failed due to its local CA configuration; platform curl succeeded with TLS verification enabled. No certificate bypass was used. Agent-reach's optional `check-update` command was unsupported by the installed CLI (`BAD_INPUT`); no update was attempted.

## Bounded HTTP request evidence and offline replay

The exact request configuration is [study-config.json](../prototypes/powerquery/study-config.json). Its agency/dataflow/version and headline quarterly key were selected from the frozen [ABS API notes](../../abs-api-research.md#4-cpi-dataflows--corrected-status-verified-live-2026-11-23) and [reconciliation reproduction](../../published-table-reconciliation.md). Fresh metadata and this bounded observation probe validate this sample's structure and availability, without superseding the specialist notes.

Live command, explicitly opted in:

```sh
python3 docs/research/sdmx-ingestion/prototypes/powerquery/http_replay.py --live --evidence-dir /tmp/absdataapi-powerquery-20261211/run-20261210t2311z
```

| Request | Exact URL and headers | UTC interval | Result |
| --- | --- | --- | --- |
| Data | `https://data.api.abs.gov.au/rest/data/ABS,CPI,2.0.0/1.10001.10.50.Q?startPeriod=2025-Q1&endPeriod=2025-Q2`; `Accept: application/vnd.sdmx.data+csv;labels=id`; `Accept-Language: en` | 2026-12-10T23:11:00.783393+00:00 to 23:11:01.969048+00:00 | curl exit 0, completed transport, HTTP 200, 230 bytes; response `application/vnd.sdmx.data+csv; charset=utf-8; labels=id` |
| Metadata | `https://data.api.abs.gov.au/rest/dataflow/ABS/CPI/2.0.0?references=all&detail=full&format=json-structure-2.0.0`; `Accept: application/vnd.sdmx.structure+json;version=2.0.0`; `Accept-Language: en` | 2026-12-10T23:11:01.971536+00:00 to 23:11:02.491560+00:00 | curl exit 0, completed transport, HTTP 200, 387558 bytes; response `application/vnd.sdmx.structure+json; version=2.0.0; charset=utf-8` |

Quoted key output: `"test": "curl/Python HTTP only; M execution unverified"`, `"rows": 2`, `"populated": 2`, `"explicit_missing": 0`, `"reconciliation": "not performed; base remains quarantined"`. Expected sample coverage: one row for each of the two configured quarters, no duplicate or unexpected key/period. This basis is a study assertion and was met; it is not economic reconciliation or broad dataflow completeness. There was no live missing observation in this slice.

Verified structure: DSD `ABS:CPI(2.0.0)`, ordered dimensions `MEASURE, INDEX, TSEST, REGION, FREQ`; full key `1.10001.10.50.Q`. All configured dimension codes were found in the exact DSD-referenced codelists, and actual observations were returned. Referenced lists (all agency ABS): `CL_CPI_MEASURES(1.1.0)`, `CL_CPI_INDEX(1.0.0)`, `CL_TSEST(1.0.0)`, `CL_CPI_REGION(1.1.0)`, `CL_FREQ(1.0.0)`; attribute lists `CL_UNIT_MEASURE(1.0.0)`, `CL_OBS_STATUS(1.0.0)`, `CL_DECIMALS(1.0.0)`, `CL_BASE_PERIOD(1.1.0)`. The single metadata response retaining all these records is saved below. The connector itself did not fetch this metadata.

Sample Python-normalized row (full original CSV columns and paired source labels are in retained `normalized-http.json`):

```json
{"agency_id":"ABS","dataflow_id":"CPI","dataflow_version":"2.0.0","series_key":"1.10001.10.50.Q","time_period":"2025-Q1","obs_value_raw":"97.7","obs_value":"97.7","obs_status":"","unit_measure":"IN","unit_multiplier":null,"adjustment":"10","base_period":"25","base_period_status":"quarantined","run_id":"run-20261210t2311z","source_release":"unknown","source_vintage":"unknown","fetch_time_utc":"2026-12-10T23:11:01.969048+00:00","raw_response_sha256":"af58953572ac6d1cc7f58c850dcc45949b754517568071dca0ca1729aea37829","request_url":"https://data.api.abs.gov.au/rest/data/ABS,CPI,2.0.0/1.10001.10.50.Q?startPeriod=2025-Q1&endPeriod=2025-Q2"}
```

Second quarter observation text: `98.43`. Metadata labels include `All groups CPI`, `Original`, `Australia`, `Quarterly`, `Index Numbers`, and base label `Sep 2025 = 100.0`; labels come from those pinned lists, not invented mappings. The base is deliberately **quarantined** because this study did not perform the required contradiction/reconciliation checks; delivered base code/label remain visible. Fetch time is not a release vintage.

Offline command (this branch of the script performs no network calls):

```sh
python3 docs/research/sdmx-ingestion/prototypes/powerquery/http_replay.py --replay /tmp/absdataapi-powerquery-20261211/run-20261210t2311z
```

Quoted output: `"replay_matches_previous": true`. Live normalized content SHA-256 and offline replay SHA-256 both equal `a9e7cded0cf65db74c3a13f429e0b864d8fc0b5adf8715cad4b19321a792902b`; fetch provenance is reused from the retained request record, so no nondeterministic field exclusion was needed. The script verifies both raw hashes and request/config consistency before parsing. This is **HTTP evidence replay only**; no offline M execution or connector replay is claimed.

Retain this entire external evidence root: `/tmp/absdataapi-powerquery-20261211/`. It was left in place; temporary storage can be purged by the OS, so the coordinator must copy it to durable evidence storage before relying on future reproduction.

| Retained path relative to that root | Role / SHA-256 where relevant |
| --- | --- |
| `run-20261210t2311z/data.raw` | Exact CSV body; `af58953572ac6d1cc7f58c850dcc45949b754517568071dca0ca1729aea37829` |
| `run-20261210t2311z/metadata.raw` | Exact structural JSON including DSD and version-pinned codelists; `7d0ec3f7efefa164b124da87c75d1b1b86d24ceaaec33c77a4b61aa745782eab` |
| `run-20261210t2311z/data.request.json`, `metadata.request.json`, `data.headers`, `metadata.headers` | Exact curl argv, Accept/language, UTC timestamps, HTTP/transport outcomes, curl diagnostics, effective URL and headers |
| `run-20261210t2311z/normalized-http.json` | Python-generated observations only; `a9e7cded0cf65db74c3a13f429e0b864d8fc0b5adf8715cad4b19321a792902b` |
| `run-20261210t2311z/runtime.json`, `study-config.json`, `http-result.json` | Runtime versions, processing commit `835d2f9d753064048f82b98b4fd0323ba68632dd`, script hash, request inputs, count/metadata/replay results |
| `evidence/final-live-stdout.json`, `final-replay-stdout.json`, `synthetic-result.json`, `runtime-discovery.json`, `m-syntax.txt` | Quoted command results above |
| `evidence/*.txt`, `acquisition-curl.json`, `source-history.json`, `mez-history.json`, `sdk-package.json`, `parser-dependencies.json`, `parser-distribution.json` | Retained source pages, source acquisition outcomes and dependency evidence |
| `upstream/` | Shallow GitLab source checkout at pinned commit, original LICENSE and `.mez`; downloaded material outside Git |
| `parser/` | Isolated parser installation plus exact external npm lockfile; not an M engine |

## Remaining work and handoff

**Unverified:** evaluation of all three M expressions, missing/status handling in an actual M engine, built-in connector binary equivalence, privacy combination behavior, gateway refresh/TestConnection behavior, additional display options, transport truncation/retry handling in M, multi-series scale, and economic reconciliation. Syntax parsing and HTTP success cannot close any of these. No conflicted ABS fact was discovered requiring specialist-note replacement from this tiny scope.

**Proposed design:** a real ingestion implementation must still implement structural-change quarantine, exact-version label storage, immutable raw+metadata manifests with rights records and processing commits, explicit coverage/cadence checks, splitting on documented gateway limits, append-only within-identity revisions, rebase/lineage warnings and reconciliation against compatible published series. The M study cannot be called fully compliant. No source release is inferred from fetch time, and no RBA parity is claimed.

Initial-study validation recorded before handoff: `git diff --check` returned exit 0 with no output; a local relative-link/heading check reported `Relative links: 9; anchors: 1; unresolved: 0`; all three original M files parsed; Python synthetic checks reported 8 passed; live HTTP sample met its configured two-quarter basis; offline replay returned identical content hash. Follow-up: all five M files parse, deterministic packaging produces the recorded synthetic `.mez`, but actual SDK query attempts fail as documented in the runtime follow-up. These are implementation checks, **not a self-review PASS**. Only this lane's note and prototype files are eligible for coordinator integration. The coordinator will decide any further host prerequisite after considering the failed local compatibility experiments; this study does not claim M/connector success.

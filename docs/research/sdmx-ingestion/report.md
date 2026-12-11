# SDMX ingestion options for ABSdataAPI

Authoring metadata: synthesis by Research Bot, 2026-12-11 Australia/Adelaide. Primary-source checks and the first live captures occurred on 2026-12-10 UTC. Frozen project baseline: `main@9cf75cfd5a9960397a664d493c526f265d3dc522`. Research artifacts only; no production dependency or dataset publication is approved by this report.

**Recommendation — inferred from the scoped evidence:** evaluate `sdmx1` first for the project's planned Python ingestion adapter. Keep JavaScript as a viable query/transport alternative that needs an explicit parser and a decision about the exact distribution. Treat SIS-CC Power Query as a possible analyst import route whose real M/connector execution still needs verification; its successful HTTP baseline is not that verification.

The central finding is that an SDMX client is a building block, not the whole ingestion pipeline. A successful download does not supply immutable evidence, expected coverage, revision history, economic reconciliation or permission to publish the resulting dataset. The project's existing [invariants and output contract](../../../AGENTS.md) remain the acceptance criteria.

## 1. What was compared

The study used three independent research lanes and minimal prototypes, then integrated their committed artifacts without changing production paths. The baseline [README](../../../README.md#planned-python-layout-not-created-yet) describes a planned Python package; this study does not review or replace implementation on other feature branches. Research file placement follows its [multi-file study convention](../../../README.md#naming-and-placement).

| Route | Observed contribution | Scoped result | Main gap before adoption |
| --- | --- | --- | --- |
| Python `pandaSDMX` | SDMX clients, models and readers | Actual pinned CPI metadata request reached HTTP 200 but failed in the reader; a separate retained data message did parse | Old ABS profile, reproduced metadata parse failure and older Python constraint |
| Python `sdmx1`, imported as `sdmx` | Clients, structural/data models and readers | Pinned XML metadata, labels and three monthly observations parsed; offline replay agreed | Validate more flows/formats and build the application-level ingestion safeguards |
| JavaScript `sdmx-rest`, repository `sdmx-rest4js` | Query construction and HTTP transport | Actual npm library fetched metadata and three monthly observations; study adapter decoded JSON; relocated replay agreed | Distribution/licence choice, parser coverage and lossless observation representation |
| Power Query SIS-CC SDMX | Documented CSV import function in supported hosts | Five M files passed syntax parsing; a separate HTTP/Python baseline fetched two quarterly rows; under Wine/Rosetta, SDK Tools `2.160.2` launched and reported `MashupEngine 2.160.29.0`, then failed query evaluation with `Couldn't impersonate token.` | Genuine M/connector execution and its host/distribution behavior remain unverified |

Evidence: [Python lane](notes/python.md#findings-and-evidence-status), [JavaScript lane](notes/javascript.md#scope-and-result), [Power Query lane](notes/powerquery.md#result-and-scope). Each note records exact commands, source locators, dates and exclusions. **Verified** below means a specified source or experiment, **inferred** means a conclusion drawn from it, and **proposed design** means work not implemented here.

## 2. Names, versions and licences are part of the decision

**Verified package metadata, checked 2026-12-10 UTC:** installing `sdmx1` provides the Python module `sdmx`; the separate PyPI distribution named `sdmx` is not the package tested here. `sdmx1` documents a fork/rename in 2020, so it is not a simple new name for current pandaSDMX. The tested packages were `pandaSDMX==1.10.0` (uploaded 2023-02-25; Python `>=3.9.6,<3.12`) and `sdmx1==2.28.0` (2026-10-18; Python `>=3.11`), both declaring Apache-2.0. The execution environment was Python `3.11.15`; all resolved prototype dependencies are [pinned](prototypes/python/requirements.txt). [checked: [pandaSDMX PyPI metadata](https://pypi.org/pypi/pandaSDMX/json), info/releases, 2023-02-25; [sdmx1 PyPI metadata](https://pypi.org/pypi/sdmx1/json), info/releases, 2026-10-18; [sdmx1 changelog](https://sdmx1.readthedocs.io/en/stable/whatsnew.html#v1-0-0-2020-05-01), fork/rename entry dated 2020-05-01; checked 2026-12-10. Retained source records are indexed in the Python note.]

**Verified distribution difference:** `sdmx-rest4js` is the repository name; the published npm package is `sdmx-rest`. Its `2.20.0` npm release is dated 2022-08-05 and declares ISC, CommonJS and Node `>=10`. Current BIS repository source inspected at `73d0f400ff47994e581c94a0e44a2f6a19e2992d` (2026-09-16) instead declares Apache-2.0, TypeScript and Node `>=22`. The prototype ran the published npm package under Node `22.23.1`, not a build of that current source. Neither the shared version string nor repository ownership makes these distributions equivalent. [checked: [npm metadata](https://registry.npmjs.org/sdmx-rest), version 2.20.0/time/licence, 2022-08-05; [pinned source package](https://github.com/bis-med-it/sdmx-rest4js/blob/73d0f400ff47994e581c94a0e44a2f6a19e2992d/package.json) and LICENSE at the same commit, 2026-09-16; checked 2026-12-10.]

**Verified connector documentation/source, not a local connector run:** Microsoft's SIS-CC SDMX reference lists the connector as Preview/Beta and documents `SDMX.Contents(url, Option, optional Language)`, anonymous access and CSV import. Its connector index lists Power BI and Power Query Online, not Excel. Public SIS-CC source at `bb35f4a437f0f5bcf5424c139dffa12d47832197` (2026-01-15) declares version `1.0.0` and MIT. The downloadable `.mez` has a recorded content hash, but the built-in Microsoft-distributed connector was not inspected; do not assign the public binary's version/hash to it. [checked: [Microsoft reference](https://learn.microsoft.com/en-us/power-query/connectors/sis-cc-sdmx), Summary/Parameters/Limitations, updated 2026-12-02; [connector index](https://learn.microsoft.com/en-us/power-query/connectors/), SIS-CC row, undated in retained content; [pinned SIS-CC source and licence](https://gitlab.com/sis-cc/sdmx-tools/sdmx-power-bi/-/tree/bb35f4a437f0f5bcf5424c139dffa12d47832197), 2026-01-15; checked 2026-12-10.]

Relevant alternatives were surveyed rather than substituted: Python `pysdmx@1.23.0` (2026-11-20), `sdmxthon@2.6.11` (2026-06-03), and JavaScript `@sis-cc/dotstatsuite-sdmxjs@10.7.0` (2026-01-26). Their metadata/source observations are in the [Python alternatives](notes/python.md#documented-support-versus-demonstrated-support) and [JavaScript alternatives](notes/javascript.md#alternatives-and-remaining-work) sections. **Unverified:** their end-to-end compatibility with these ABS messages. Recent releases or a provider-specific connector name are not substitutes for the same pinned-data experiment.

## 3. Keep the different version axes separate

The provider API, REST URL dialect, message format, dataflow and client package have separate versions. **Verified:** the historical data used here is `ABS:CPI(2.0.0)`, while the Python experiment requested SDMX-ML 2.1 messages and the JavaScript experiment requested SDMX-JSON 2.0 messages. None of those numbers is the client package version. ABS's own guide describes its service as SDMX 2.1. [checked: [ABS guide](https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide), About the Beta/Data formats, undated in retained content; the exact recorded requests in [Python evidence](notes/python.md#final-sdmx1-run) and [JavaScript evidence](notes/javascript.md#final-abs-library-probe-and-retained-evidence), 2026-12-10 UTC; checked 2026-12-11 local.]

This distinction changes implementation choices:

- **Verified in the prototype:** the published JavaScript library needs a custom ABS service and its older URL dialect; its default REST-v2 query generation rejected the supplied older-style bounds. That does not prove ABS supports every feature of the selected dialect. Its optional MIME checker rejected charset-bearing ABS responses; the study adapter checks the requested media/version while tolerating charset position. The library is not automatically a JSON-to-observations parser. See [protocol and transport boundaries](notes/javascript.md#protocols-formats-and-capability-boundaries).
- **Verified documentation, narrower execution:** sdmx1 documents SDMX 2.1 and partial 3.0 support, but not a JSON 2.0 reader. The successful experiment therefore used its XML path. Merely seeing a media-type enum is not evidence that a reader exists. See [documented versus demonstrated support](notes/python.md#documented-support-versus-demonstrated-support), with implementation/source dates and the checked documentation.
- **Verified provider wording:** Microsoft's connector page calls its input “SDMX-CSV 2.1” and excludes XML/JSON import. Preserve that as the provider's wording; do not convert it into a claim of general REST-v2/SDMX-3 support. The HTTP baseline requested the specific CSV media type recorded in the [Power Query evidence](notes/powerquery.md#bounded-http-request-evidence-and-offline-replay); the M connector did not make that request in the captured run.

## 4. What actually ran

Both monthly experiments selected `ABS,CPI,2.0.0 / 1.10001.10.50.M`, September–November 2025. The quarterly HTTP baseline selected the same flow/version with key `1.10001.10.50.Q`, 2025-Q1–2025-Q2. These are deliberately small historical selections, not release-day or whole-dataflow tests. The quarterly key under CPI 2.0.0 is not a claim of equivalence to a separate CPI_Q dataflow.

| Execution | Actual path | Observed outcome | Boundary |
| --- | --- | --- | --- |
| pandaSDMX first attempt | Actual configured library client and XML reader | Pinned metadata HTTP 200, then `XMLParseError` on an empty content-constraint time range; no subsequent data request | One reader/message failure, not invalid ABS XML or a universal pandaSDMX failure |
| sdmx1 | Actual client/reader with a recording session; XML structures and generic data | Metadata/data HTTP 200; 3 expected selected-period rows, 3 populated, 0 explicit missing; replay hash equal | Tiny slice, not economic parity or complete ingestion |
| sdmx-rest | Actual query builder and `request2`; study JSON/metadata adapter | Metadata/data HTTP 200; 3 expected selected-period rows, 3 populated, 0 explicit missing; relocated replay hash equal | Node/npm path only; browser and current-source-build paths unverified |
| Power Query artifacts | Microsoft M syntax parser; deterministic `.mez` packager; Wine/Rosetta SDK attempt; separate curl/Python CSV/metadata harness | Five M syntax parses, HTTP 200, two selected quarterly rows, equal HTTP-replay hash; SDK Tools `2.160.2` reported `MashupEngine 2.160.29.0`, then synthetic and `1 + 1` evaluations failed with `Couldn't impersonate token.` | Zero M rows or hashes produced; neither M evaluation nor SIS-CC connector execution established |

The Python lane recorded seven offline test methods with library/status subtests; JavaScript recorded twenty checks after the relocation correction; the Power Query baseline recorded eight **Python-only** synthetic checks. These are different suites and must not be combined into a claimed shared test count. They exercise meaningful missing/zero/status, identity, bounds and failure behavior within their stated scopes. See each note's reproduction section for commands and quoted results.

**Coordinator check:** all 27 integrated study files matched their source snapshots byte for byte. From the integrated workspace, the Python and corrected JavaScript prototypes independently replayed the retained evidence with exit 0. Comparing just the full identities and numeric observations of their three monthly rows found agreement for all three. This is a cross-format sample check, not lexical equivalence, reconciliation or evidence for other observations. [checked: coordinator commands/results in [synthesis validation](notes/synthesis-validation.md), 2026-12-10 UTC / 2026-12-11 local.]

The Python normalizer preserves observation text; the JavaScript JSON normalizer uses numeric values, so lexical forms/decimal representation are not the same contract. Original decoded response bytes are retained in both cases. A production JavaScript adapter would need an explicitly chosen lossless representation before writing the project's canonical values.

All prototypes distinguish absent metadata from zero and leave source release/vintage unknown. Their conservative `base_period_status = quarantined` means semantic/base validation was **not performed**; it is not evidence of a defect in these ABS rows. No published-table canaries or economic comparisons were run.

## 5. The ingestion contract that remains

**Proposed design:** put a library-specific adapter behind a common evidence/observation contract. The project baseline's [invariants](../../../AGENTS.md#ingestion-invariants) specify the required behavior; this diagram summarizes their role, rather than claiming this pipeline is implemented.

```mermaid
flowchart LR
    A[Configured identity and bounded slice] --> B[Pinned structures and immutable raw capture]
    B --> C[Client parser and exact-version labels]
    C --> D[Transport identity coverage and semantic checks]
    D --> E[Within-identity revisions and lineage warnings]
    E --> F[Aligned published-table reconciliation]
    F --> G[Curated outputs and reproducible manifest]
```

1. Pin agency, dataflow, exact opaque version, full ordered series key and both period bounds. Discover and compare the selected DSD and referenced codelists; a newly available version is an alert, not permission to switch. A codelist code alone is not proof that a series has observations.
2. Capture exact requests, requested/returned media types, HTTP and transport outcomes, UTC times, raw/metadata bytes and hashes, and the processing commit before parsing can fail. The retained bytes in this study are decoded entity bytes, not the original compressed wire stream; headers alone do not change that fact.
3. Store codes as identity and labels as derivations from exact referenced codelist versions. Preserve status, missing observations, frequency, adjustment, unit, multiplier and base metadata, including their attachment levels. Never turn an explicit missing value into zero or infer a multiplier when absent.
4. Validate completed transport, parsing, keys, bounds, duplicates and a recorded expected-coverage basis. The prototype's configured periods are a small study assertion; production coverage needs a justified basis for each series. Implement bounded error/backoff/splitting policy rather than equating library defaults with ABS limits. Do not use `updatedAfter` as a reliable revision feed; follow the baseline [evidence rules](../../../README.md#evidence-rules).
5. Compare revisions within `(agency, dataflow, exact version, full series key)` and append evidence rather than overwriting observations. Keep source vintage separate from fetch time. Flag bulk in-place shifts and lineage changes; do not splice across identities.
6. Before publication, align periods, vintage, adjustment, units and bases, then apply the documented precision, transformations and comparison taxonomy. Unclassified comparability problems remain blocking. A parser's successful three-row replay does not satisfy this stage.

The baseline output contract requires canonical observation fields and an unambiguous run manifest. The three research normalizers intentionally have different schemas and are not a drop-in shared output implementation. Select one canonical schema in the actual implementation; do not concatenate their JSON as if it already met that contract.

## 6. Reproduce and inspect the evidence

Start with the lane instructions: [Python](notes/python.md#prototype-and-reproduction), [JavaScript](notes/javascript.md#reproduction-and-checks), [Power Query](notes/powerquery.md#supported-hosts-installation-and-exact-query-import). They specify isolated dependencies and explicit opt-in live commands. Do not run the live modes merely to read the report. The synthetic fixtures are hand-authored; raw ABS responses and generated tables are not committed.

Original temporary evidence was copied to this retained **local, outside-Git** root:

```text
/Users/yanjunliu/orca/research-evidence/ABSdataAPI/sdmx-ingestion/2026-12-11/
  python-316989f/          Raw XML, requests, source snapshots, logs; venv excluded
  javascript-958d286/      Raw JSON, manifest, source snapshots, runtime pins and logs
  powerquery-7203703/      Raw CSV/metadata, source binary and licence, parser evidence
  powerquery-runtime-4b87849/  Command JSONs, NuGet/Wine/.NET/Rosetta evidence, synthetic .mez; ~3.8 GiB disposable trees excluded
  javascript-relocation-fix/  Permission-restricted replay and integrity checks
  coordinator/            Integrated file inventory and coordinator replay records
```

The retention inventories matched 392 Python, 470 JavaScript, 506 initial Power Query and 61 Power Query runtime-evidence regular files to their originals. Python's disposable virtual environment and the ~3.8 GiB disposable Power Query runtime download/SDK/Wine/dotnet trees (pinned by SHA-256 in [runtime pins](prototypes/powerquery/runtime-pins.json) and retained `download-hashes.json`) were excluded from durable copy. This is retained local evidence, not a production archive/backup service or a dataset cleared for redistribution. Retention manifests and full raw hashes are listed in [synthesis validation](notes/synthesis-validation.md).

| Replay content | SHA-256 | Meaning |
| --- | --- | --- |
| Python three-row normalization | `9995caece182122472b2f85daf068f862f94461976c1e33324d9f9b3de76501d` | Equal within that live/replay pair |
| JavaScript three-row normalization | `9b1802f9d681fa3e65bd66558c55b8fa72954d856a605bc8a4cfde240f14b4da` | Equal within that live/replay pair, including relocated replay |
| Quarterly HTTP/Python normalization | `a9e7cded0cf65db74c3a13f429e0b864d8fc0b5adf8715cad4b19321a792902b` | Equal HTTP replay; not a Power Query execution hash |

Different hashes across languages are expected because the schemas, serializers, representations and run identities differ. Only each experiment's own equality is asserted. For all media, the exact request/Accept, UTC interval, transport/HTTP outcome, count basis and sample are in the lane note and retained request/manifest records.

## 7. Power Query execution and remaining decisions

**Verified boundary of the first experiment:** no usable local M evaluator or SIS-CC host was established in the read-only discovery. Microsoft's syntax parser is not an evaluator. The public connector source also contains a hard-coded ILO `TestConnection` URL; this is a source-level risk, not observed behavior of the uninspected built-in connector. A real host test must identify the distribution and inspect which requests it makes, rather than silently contacting an unrelated provider or disabling privacy/security checks. [checked: [Power Query discovery and source analysis](notes/powerquery.md#connector-behavior-and-ingestion-gaps), source pin and 2026-12-10 commands.]

**Verified free-local-runtime follow-up outcome — M execution still unverified:** under Tony's authorization to download and set up a free local environment, the Power Query lane downloaded Microsoft Power Query SDK Tools `2.160.2` (proprietary licence permitting internal connector dev/testing only, Windows x86-64 / .NET Framework 4.7.2) and comparison `2.150.3`, unpacked an isolated native .NET `10.0.16` runtime (`osx-arm64`), installed Apple's Rosetta 2 prerequisite without `sudo` or an administrator prompt (documented by Apple on 2026-09-21 for macOS 27 and earlier), and unpacked portable Wine Stable `11.0`/Mono `10.4.1` and Wine Devel `11.23`/Mono `11.3.0` outside Git. `PQTest.exe version` succeeded under Wine/Rosetta (`Application=2.160.2`, `MashupEngine=2.160.29.0`), but every untraced evaluation attempt — the deterministic synthetic connector (`engine-study.mez`, 9 proposed assertions) and plain `1 + 1` — returned JSON `Status: "Failed"`, `RowCount: 0`, and `Couldn't impersonate token.` (despite process exit code 0), while the trace-enabled `1 + 1` attempt threw `System.NotImplementedException` in `EnableTracing` with exit code 1. No security or impersonation bypass was attempted, no live SIS-CC query was run after offline failure, and all study Wine servers were stopped (zero lingering study Wine processes). The least established supported prerequisite for genuine M and SIS-CC connector execution is a validly entitled **Windows x64** host with .NET Framework `>=4.7.2` and SDK Tools or Power BI Desktop; no claim is made that Windows is free, and no Windows purchase, VM or install was attempted. [checked: [Power Query runtime setup](prototypes/powerquery/runtime-setup.md) and [runtime pins](prototypes/powerquery/runtime-pins.json), 2026-12-10 UTC / 2026-12-11 local.]

**Inferred implementation priority:** use sdmx1's successful XML path as the next Python adapter candidate, with explicit regression fixtures for the metadata failure and attachment-level attributes. Evaluate another library if a required format is unsupported. Keep the JavaScript npm-versus-source choice explicit, including licence/runtime differences and decimal preservation. Use Power Query only for the host/distribution and refresh path actually verified; do not infer unattended service behavior from a desktop import or a syntax check.

**Still unverified:** additional ABS dataflows/series/formats, release-day latency/currentness, real gateway throttling and splitting behavior, browser/CORS, complete metadata drift coverage, group-level attribute handling, source-version migrations, immutable revision storage, economic/base reconciliation, and dataset-specific attribution/distribution clearance. Proposed M execution, library adoption and production integration are not accepted merely because the research scripts ran. For data rights, retain and apply the separate [ABS licence evidence](../abs-data-licence.md); client-library licences cover software, not statistical reuse by themselves.

## 8. Research record

The final reader paths are this report, the three notes and their prototypes. Historical lane records retain branch names at the time of capture; the Python lane was subsequently renamed to `research/SDMX-ingestion-python`, and the separate synthesis branch is `research/SDMX-ingestion`. Source snapshots integrated here are Python `316989f07b6fdb03c3b805f8c56680b23aea95d9`, JavaScript `388ecc8ad09a0a49802049e2babacced783b2f6d` and Power Query `4b878491a4d54b1599225b5eac353bc17bd50698`. Processing commits for the captured live probes are separately recorded in their manifests; a later integration/report commit is not presented as the producer of those earlier responses.

Detailed primary-source registers: [Python](notes/python.md#maintenance-lineage-licence-and-runtime), [JavaScript](notes/javascript.md#source-register), [Power Query](notes/powerquery.md#primary-sources-and-pins) and [Power Query runtime setup](prototypes/powerquery/runtime-setup.md#sources-licence-and-platform-boundary). Conclusions above distinguish those sources from executed paths, source-code inference and proposed application work. No research branch was merged into main, and no production path was changed by this study.

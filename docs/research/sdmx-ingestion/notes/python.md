# Python SDMX ingestion lane

Authoring metadata: Python research worker; checked 2026-12-10 UTC (2026-12-11 Adelaide).

This is a research experiment, not production ingestion or a formal review PASS. Initial HEAD was `9cf75cfd5a9960397a664d493c526f265d3dc522`, the dispatched frozen main. Orca initially selected `33Vito/research/SDMX-ingestion`; only this worker's new branch was renamed with `git branch -m research/SDMX-ingestion`, before writing. The exact final branch is `research/SDMX-ingestion`. No main, other workspace, production paths, README, governance or branch-map files were edited; nothing was pushed.

## Findings and evidence status

**Verified in this study:** pandaSDMX was exercised first. Its published ABS profile points at the older `stat.data.abs.gov.au/sdmx-json` service. With the endpoint explicitly configured to the repository's verified current ABS REST base, pandaSDMX 1.10.0 received HTTP 200 metadata for the exact CPI version but raised `pandasdmx.exceptions.XMLParseError: RuntimeError` on a content constraint containing an empty `common:TimeRange`. The raw response and failure log are retained. This does not show that ABS's XML is invalid, nor that every pandaSDMX data request fails. Its data reader separately parsed the retained real three-observation data response successfully. [checked: installed `pandasdmx/api.py`, `reader/sdmxml.py`, source profile and commands below; upstream source commit `c72224efd2219db9b926de9c7ca8d312132ab592`]

**Verified in this study:** sdmx1 2.28.0 parsed the pinned CPI dataflow/DSD/codelists and made the bounded data request through its actual `Client.get` path. It returned three populated observations, zero explicit missing observations, and the expected three selected month keys. Offline replay through the same client and reader produced byte-identical normalized output. These results establish interoperability for this message and slice only. They do not establish economic correctness, active/latest publication status, full historical coverage, release vintage, or reconciliation.

**Inferred recommendation for Research Bot's synthesis:** prefer further evaluation of sdmx1 over starting new work on pandaSDMX. The reasons are its newer release/runtime support, explicit current ABS profile, successful scoped experiment and broader formats. The package choice remains Research Bot/Tony's decision; this lane does not approve a production dependency. pysdmx is a credible second modern candidate, especially for .Stat/CSV and metadata workflows, but its ABS connector was not run here.

## Maintenance, lineage, licence and runtime

The following are **verified package/repository metadata**, checked 2026-12-10 UTC. Release dates are PyPI artifact-upload dates, not ABS dates. All four main libraries have Apache 2.0 licence declarations; these licences do not clear the underlying statistical data.

| Distribution / import | Published version and release date | Runtime declaration | Maintenance evidence and interpretation |
| :--- | :--- | :--- | :--- |
| `pandaSDMX` / `pandasdmx` | 1.10.0, 2023-02-25 | `>=3.9.6,<3.12` | GitHub not archived; reported last push 2023-12-28. Default-branch source commit `c72224efd2219db9b926de9c7ca8d312132ab592`, dated 2023-02-25. **Inferred:** comparatively stale; this is not proof of abandonment. |
| `sdmx1` / `sdmx` | 2.28.0, 2026-10-18 | `>=3.11` | GitHub not archived; main commit `beaac45bd1e8ad15fb4525d3373d3bacbb3dece0`, 2026-10-18. Continued releases in its changelog. |
| `pysdmx` / `pysdmx` | 1.23.0, 2026-11-20 | `>=3.9` | BIS Open Tech/sdmx.io project; GitHub not archived, reported push 2026-12-10; main commit `20ff4e8d80aa060c092728c9cd961ad17229d61f`, 2026-11-20. Repo push time is not necessarily a main code change. |
| `sdmxthon` / `sdmxthon` | 2.6.11, 2026-06-03 | No `Requires-Python` in retrieved PyPI metadata; classifiers include Python 3.7–3.9 | GitHub not archived; main source commit `5efd4e65744619ebce395f45147d40cb5896f837`, 2026-06-03. Hosted docs identify 2.6.7 and a 2024 timestamp: documentation/release drift, not proof the newer wheel is broken. |

Primary locators: [pandaSDMX PyPI JSON](https://pypi.org/pypi/pandaSDMX/json), [sdmx1 PyPI JSON](https://pypi.org/pypi/sdmx1/json), [pysdmx PyPI JSON](https://pypi.org/pypi/pysdmx/json), [sdmxthon PyPI JSON](https://pypi.org/pypi/sdmxthon/json); each `info`, `urls.upload_time_iso_8601` and dependency metadata. Repository API records: [pandaSDMX](https://api.github.com/repos/dr-leo/pandaSDMX), [sdmx](https://api.github.com/repos/khaeru/sdmx), [pysdmx](https://api.github.com/repos/bis-med-it/pysdmx), [sdmxthon](https://api.github.com/repos/Meaningful-Data/sdmxthon). Source licence files: [pandaSDMX](https://github.com/dr-leo/pandaSDMX/blob/c72224efd2219db9b926de9c7ca8d312132ab592/LICENSE), [sdmx1](https://github.com/khaeru/sdmx/blob/beaac45bd1e8ad15fb4525d3373d3bacbb3dece0/LICENSE), [pysdmx](https://github.com/bis-med-it/pysdmx/blob/20ff4e8d80aa060c092728c9cd961ad17229d61f/LICENSE), [sdmxthon](https://github.com/Meaningful-Data/sdmxthon/tree/5efd4e65744619ebce395f45147d40cb5896f837). Metadata endpoints are rolling records; retained copies are under the evidence directory below. Source files are dated by the cited commits; documentation without a displayed source date is undated.

**Verified lineage:** sdmx1's own changelog describes v1.0.0 (2020-05-01) as a fork and rename: Python module `sdmx`, PyPI distribution `sdmx1`, because an older distribution already used `sdmx`. This is not a simple rename of current pandaSDMX 1.10.0. PyPI's separate `sdmx` distribution reports 0.2.10 uploaded 2015-05-05 and another repository; installing `sdmx` is not how to install sdmx1. [checked: [sdmx1 changelog, v1.0.0](https://sdmx1.readthedocs.io/en/stable/whatsnew.html#v1-0-0-2020-05-01), source date 2020-05-01; [sdmx PyPI metadata](https://pypi.org/pypi/sdmx/json), checked 2026-12-10]

## Documented support versus demonstrated support

| Topic | pandaSDMX 1.10.0 | sdmx1 2.28.0 | Other credible alternatives; not executed |
| :--- | :--- | :--- | :--- |
| REST/messages/media | **Documented:** SDMX 2.1 REST, XML and JSON data; no SDMX 2.0 or CSV. **Source inference:** v1-style URL builder, no demonstrated REST v2 support. | **Documented:** SDMX 2.1 and partial 3.0; REST 1.5+ and 2.1+ URL implementations, XML 2.1/3.0, JSON 1.0; JSON 2.0 reading/writing is not supported. CSV 2.0 reading is supported; CSV 1.0 reading is explicitly not supported. A media-type enum alone proves no reader support. | **pysdmx:** documented XML/JSON/CSV IO, REST 2.x and .Stat connector. Its released 1.23.0 wheel contains format enums for XML 2.1/3.0/3.1, JSON and CSV versions, but this lane did not execute every reader. **sdmxthon:** wheel describes SDMX 2.1 model, XML/CSV reading and writing, validation and API interaction; exact REST/media interoperability remains unverified. |
| ABS interoperability | **Verified:** stock profile is old; configured pinned metadata request fails parsing. Real data reader and synthetic client queries work. | **Documented:** ABS XML profile added in 2.10.0; `ABS_JSON` separate. **Verified:** pinned XML metadata and bounded generic XML data work here. | **pysdmx source inference:** released `StatEndpoints.ABS` points to `https://data.api.abs.gov.au/rest/v2`; connector reads XML 2.1 structures and CSV data. Provider support for that endpoint is unverified here. Docs call connectors experimental with no semantic-versioning guarantee. **sdmxthon:** no ABS-specific demonstration in this lane. |
| Dataflows, DSD and codelists | Library model supports them; current full CPI metadata failed. | **Verified:** dataflow agency/version and DSD validated, five non-time dimensions checked in DSD order, every requested dimension code found in its referenced versioned codelist. Attribute codelists are version-recorded too; official labels resolved for delivered codes. | pysdmx's released .Stat connector has dataflow, data structure and code methods; source inspection only. sdmxthon documents structural validation. |
| Dimensions and missing values | **Verified synthetic:** two series/two periods, explicit missing retained as `None`, actual zero stays `'0'`, lexical decimal `'12.30'` retained. | Same synthetic result. **Verified live:** five series dimensions plus time preserved. | No equivalent executions. Neither published feature lists nor pandas conversion prove missing/status preservation. |
| Status, units, multiplier, adjustment, base | Both expose dataset/series/observation attributes in the tested model. Observation `.attrib` alone omits dataset attributes. | **Verified:** explicit dataset merge retains `BASE_PERIOD=25`, series `UNIT_MEASURE=IN`; synthetic fixture retains observation status `M` and series multipliers `3`/`0`. ABS live status and multiplier absent remain null. `TSEST` adjustment code/label and frequency retained. | Relevant concepts exist in alternative models, but end-to-end inheritance and lossless normalization are unverified here. |
| Bounds, errors, retries | **Verified:** configured requests can pin exact agency/flow/version and bounds; errors surface. Old explicit-URL path has an additional pre-network bug described below. | **Verified:** same pins/bounds; 404/413/429/503 exposed in synthetic client tests. | pysdmx's source exposes timeout and filter/query facilities; no ABS failure/retry experiment. sdmxthon not tested. |

Primary documentation, undated unless stated, checked 2026-12-10: [pandaSDMX implementation, Formats and Web services](https://pandasdmx.readthedocs.io/en/latest/implementation.html#formats); [sdmx1 implementation, Standards versions and REST](https://sdmx1.readthedocs.io/en/stable/implementation.html#standards-versions); [sdmx1 format details](https://sdmx1.readthedocs.io/en/stable/api/format.html#sdmx-csv); [sdmx1 ABS profile](https://sdmx1.readthedocs.io/en/stable/sources.html#abs-australian-bureau-of-statistics-sdmx-ml); [pysdmx .Stat connector](https://py.sdmx.io/howto/stat.html); [sdmxthon documentation](https://docs.sdmxthon.meaningfuldata.eu/) (displayed version 2.6.7, HTTP-derived published timestamp 2024-07-29). Released alternative wheels were downloaded without dependencies and inspected outside Git; they were not installed or executed.

**Verified/source inference:** the inspected sdmx1 default session has `Retry(total=0, connect=None, read=False, redirect=None, status=None)`. Our recording session likewise makes no configured automatic retries. The offline HTTP tests verify failure propagation, not a production retry policy. **Proposed design:** the application must classify 404 availability versus ended series, honor `Retry-After`, apply bounded backoff to transient failures, and split an oversized/time-limited slice rather than repeat it unchanged. Do not infer ABS quotas from any library default. ABS's [Using the API](https://www.abs.gov.au/statistics/application-programming-interfaces-apis/data-api-user-guide/using-api) documents agency/flow/version, key order, inclusive bounds, content negotiation and attachment shape; it does not promise that a library implements these correctly. Source date not displayed in retrieved page; checked 2026-12-10.

## Prototype and reproduction

Study files: [probe.py](../prototypes/python/probe.py), [self_check.py](../prototypes/python/self_check.py), [study-config.json](../prototypes/python/study-config.json), [dependency pins](../prototypes/python/requirements.txt), [synthetic XML](../prototypes/python/synthetic.xml). The synthetic fixture is hand-authored; it is not an ABS response. No runtime packages, responses or generated datasets are committed.

Run from the repository root. Use the existing retained directory for replay; use a new external directory for each live attempt, because live capture refuses to overwrite evidence. Dependencies were installed only into this lane's venv. Resolved dependencies are pinned in the study; Python was 3.11.15. Python 3.13's system urllib initially failed certificate verification during source acquisition; using the existing Python 3.11 interpreter succeeded without disabling TLS verification. An initial one-line metadata collector had a syntax error and was replaced by a readable temporary script.

```sh
python3.11 -m venv /tmp/abs-sdmx-python-study/venv
/tmp/abs-sdmx-python-study/venv/bin/python -m pip install -r docs/research/sdmx-ingestion/prototypes/python/requirements.txt
/tmp/abs-sdmx-python-study/venv/bin/python docs/research/sdmx-ingestion/prototypes/python/self_check.py

# Reproduce the named package's scoped metadata failure; new evidence directory.
/tmp/abs-sdmx-python-study/venv/bin/python docs/research/sdmx-ingestion/prototypes/python/probe.py --library pandasdmx --evidence-dir /tmp/abs-sdmx-python-study/pandasdmx-reproduction --live

# Explicit opt-in network mode; new evidence directory.
/tmp/abs-sdmx-python-study/venv/bin/python docs/research/sdmx-ingestion/prototypes/python/probe.py --library sdmx --evidence-dir /tmp/abs-sdmx-python-study/sdmx-reproduction --live

# Replay the retained final run; no network code is called in this mode.
/tmp/abs-sdmx-python-study/venv/bin/python docs/research/sdmx-ingestion/prototypes/python/probe.py --library sdmx --evidence-dir /tmp/abs-sdmx-python-study/sdmx-validated
```

**Verified command results:** initial named package install was `python -m pip install pandaSDMX`; it installed 1.10.0. Only after exercising/importing it was `python -m pip install sdmx1==2.28.0` run. The initial `Request.get(url=...)` path raised `ValueError: unrecognized arguments: {'resource_type': None, 'resource_id': None}` before transport, corresponding to `api.py` inserting those defaults then rejecting them. Passing a Source object into its constructor also fails (`AttributeError: 'Source' object has no attribute 'upper'`); the prototype instead sets the public source property on an empty Request and uses resource arguments. Neither library was patched or monkey-patched. These are distinct from the later HTTP-200 metadata parse failure. The configured named-package run's data request is never issued because metadata validation fails first.

The final `self_check.py` run reported `Ran 7 tests in 0.405s` and `OK`: seven test methods, with library/status subtests, not seven live requests. It checks missing versus zero, lexical values, two-dimensional series, attribute attachment levels, tampered raw hashes, changed request URLs, required bounds/version, HTTP errors and truncated messages. An initial malformed fixture used `<ObsValue/>`, and both libraries rejected its missing required `value` attribute. The corrected missing observation omits `ObsValue` altogether. This matches the official [SDMX 2.1 generic schema](https://github.com/sdmx-twg/sdmx-ml/blob/v2.1/schemas/SDMXDataGenericBase.xsd), `ObsType` and `ObsValueType`: the element is optional but its value attribute is required when present (source tag v2.1; checked 2026-12-10). Assertions were preserved. Truncation tests intentionally produce parser diagnostics in the log.

**Verified implementation boundary:** requests go through actual library clients and parsers, with a supplied `requests.Session` that records completed response bodies before parsing. It captures exact prepared URL/Accept, UTC start/end, HTTP status, response headers and SHA-256 of the decoded entity bytes. These are not original compressed wire bytes; gzip Content-Length can differ from recorded body length. Offline send returns only matching recorded responses, verifies hashes, and never invokes the base network sender. Rows retain strings, including lexical numeric precision, and unknown release/vintage. Missing values are never zero-filled. A run ID resolves to a retained manifest containing code/config/probe hashes and raw/metadata paths. This is not a raw-HTTP replacement labelled as library verification; there is no M-engine verification in this lane.

**Proposed design still required:** durable immutable evidence storage rather than temporary files; strict input/config schemas; metadata change and newer-version alerts; quarantine on incompatible in-place DSD/codelist/semantic change; codelist collision and label-change fixtures; expected coverage from release calendars/content constraints; key/period/duplicate/gap checks beyond this one selection; revisions within full identity, append-only history, replay idempotence and bulk rebase detection; scoped lineage warnings; source vintage records; reconciliation with published ABS/RBA canaries and classified differences; source-specific rights/attribution. No dataset is cleared for distribution. See the existing [licence evidence](../../abs-data-licence.md). No specialist fact is superseded by this parser experiment, and none was overwritten. Base metadata is conservatively quarantined here because economic/base validation was not performed; this is not evidence of a base defect in the selected original series.

**Unverified/open:** all ABS flows/keys/formats outside the recorded slice; real provider-side 429/413/timeout behavior; JSON and CSV interoperability; production pandas conversion; alternative-library ABS runs; group-level attribute attachment; independent economic parity; final dependency choice and production implementation. No material Tony decision blocks completion of this research lane. Research Bot owns synthesis, Coding Bot/Critic reviews, evidence retention and any eventual production proposal.

## Retained evidence and exact live results

All paths below are on this Mac, outside Git, and must be retained by the coordinator before `/tmp` is cleaned or the machine restarts. `/tmp` resolves to `/private/tmp`. The lane has not deleted any HTTP evidence. Package-source snapshots, downloaded wheels, docs, install logs, failure logs and check logs live under `/tmp/abs-sdmx-python-study/`; see `evidence/`. `pandasdmx-live`, `sdmx-live`, `pandasdmx-final` and `sdmx-final` contain earlier attempts; `sdmx-validated` is the final successful run with attribute labels. Source acquisition used agent-reach's `gh api` and Jina Reader routes, plus PyPI's primary JSON API. The installed agent-reach's optional `check-update` command returned `BAD_INPUT` (unsupported); it did not alter the environment.

### Final sdmx1 run

**Verified:** producing code commit `a7e41cbff0d162d3e6d284cff8bff661765a1574`; Python `3.11.15`; sdmx1 `2.28.0`; official dataflow title `Consumer Price Index (CPI)`, `ABS,CPI,2.0.0`, monthly Australia All groups Original index scope. DSD `CPI(2.0.0)`; non-time dimension order `MEASURE.INDEX.TSEST.REGION.FREQ`. Each requested code was validated against its DSD-referenced codelist before data retrieval.

Exact command executed (exit 0):

```sh
/tmp/abs-sdmx-python-study/venv/bin/python docs/research/sdmx-ingestion/prototypes/python/probe.py --library sdmx --evidence-dir /tmp/abs-sdmx-python-study/sdmx-validated --live
```

Request 0: `GET https://data.api.abs.gov.au/rest/dataflow/ABS/CPI/2.0.0?references=all`

- Accept: `application/vnd.sdmx.structure+xml;version=2.1`
- UTC start `2026-12-10T23:12:04.374341+00:00`; completion `2026-12-10T23:12:04.792316+00:00`.
- HTTP `200`; transport `completed`; decoded bytes `189532`.
- Retained body: `/private/tmp/abs-sdmx-python-study/sdmx-validated/response-0.xml`
- SHA-256: `be162cf3e75a4715bdfa25beebb6d701ee905d6675309507fa00f8dde131a983`

Request 1: `GET https://data.api.abs.gov.au/rest/data/ABS,CPI,2.0.0/1.10001.10.50.M?startPeriod=2025-09&endPeriod=2025-11`

- Accept: `application/vnd.sdmx.genericdata+xml;version=2.1`
- UTC start `2026-12-10T23:12:04.830957+00:00`; completion `2026-12-10T23:12:04.963941+00:00`.
- HTTP `200`; transport `completed`; decoded bytes `1901`.
- Retained body: `/private/tmp/abs-sdmx-python-study/sdmx-validated/response-1.xml`
- SHA-256: `3a4b2dc4b94dc3ad92bb127b6713cde416eea7617d56c801007326dc8b908077`

Expected observations: 3, based on the study hypothesis of one observation per explicitly selected month, not a verified release calendar; actual populated `3`, explicitly missing `0`. Periods were `2025-09`, `2025-10`, `2025-11`. This tiny coverage check does not validate economics or completeness of other selections.

DSD-pinned codelists (all maintaining agency ABS; null URNs in the parsed objects were left null rather than invented):

| Component | Codelist | Version |
| :--- | :--- | :--- |
| `MEASURE` | `CL_CPI_MEASURES` | `1.1.0` |
| `INDEX` | `CL_CPI_INDEX` | `1.0.0` |
| `TSEST` | `CL_TSEST` | `1.0.0` |
| `REGION` | `CL_CPI_REGION` | `1.1.0` |
| `FREQ` | `CL_FREQ` | `1.0.0` |
| `UNIT_MEASURE` | `CL_UNIT_MEASURE` | `1.0.0` |
| `OBS_STATUS` | `CL_OBS_STATUS` | `1.0.0` |
| `DECIMALS` | `CL_DECIMALS` | `1.0.0` |
| `BASE_PERIOD` | `CL_BASE_PERIOD` | `1.1.0` |

Sample normalized row (the base label is a delivered declaration, not an independently verified economic base):

```json
{
  "agency_id": "ABS",
  "dataflow_id": "CPI",
  "dataflow_version": "2.0.0",
  "series_key": "1.10001.10.50.M",
  "time_period": "2025-09",
  "obs_value": "100",
  "obs_status": null,
  "base_period_status": "quarantined",
  "base_validation": "not run in this parser experiment",
  "attributes": {
    "BASE_PERIOD": "25",
    "UNIT_MEASURE": "IN"
  },
  "dimension_codes": {
    "MEASURE": "1",
    "INDEX": "10001",
    "TSEST": "10",
    "REGION": "50",
    "FREQ": "M",
    "TIME_PERIOD": "2025-09"
  },
  "measure_label": "Index numbers",
  "index_label": "All groups CPI",
  "tsest_label": "Original",
  "region_label": "Australia",
  "freq_label": "Monthly",
  "base_period_label": "Sep 2025 = 100.0",
  "unit_measure_label": "Index Numbers",
  "frequency": "M",
  "adjustment": "10",
  "unit": "IN",
  "multiplier": null,
  "source_vintage": "unknown",
  "run_id": "570586c76548ddae73417c71b7a083fa5a2b2b60e6b006620d57a12157639329"
}
```

Normalized output: `/tmp/abs-sdmx-python-study/sdmx-validated/normalized-sdmx.json`. Live and offline replay SHA-256 are both `9995caece182122472b2f85daf068f862f94461976c1e33324d9f9b3de76501d`; the replay assertion checked byte equality, without nondeterministic-field exclusions. Run manifest: `/tmp/abs-sdmx-python-study/sdmx-validated/manifest-570586c76548ddae73417c71b7a083fa5a2b2b60e6b006620d57a12157639329.json`. Its immutable identifier within the retained run directory is `570586c76548ddae73417c71b7a083fa5a2b2b60e6b006620d57a12157639329`.

- `/tmp/abs-sdmx-python-study/sdmx-validated/manifest-570586c76548ddae73417c71b7a083fa5a2b2b60e6b006620d57a12157639329.json` SHA-256 `fbcfe8b1584219106f753b599cf5d3b31a69e02624e423f6dfcf633ab18abbbf`
- `/tmp/abs-sdmx-python-study/sdmx-validated/summary-sdmx-live.json` SHA-256 `fbcfe8b1584219106f753b599cf5d3b31a69e02624e423f6dfcf633ab18abbbf`
- `/tmp/abs-sdmx-python-study/sdmx-validated/summary-sdmx-offline-replay.json` SHA-256 `a11d34ba4a0ab3b2e2580ab4b88a97363b430ba0409a85c6ac99623e059263a0`
- `/tmp/abs-sdmx-python-study/sdmx-validated/run-context.json` SHA-256 `3fd6979ca9316f9251bced54a5ebc9a381a4d51581835369706448eac3c8b49d`

Replay command quoted above exited 0; key output: `"mode": "offline-replay"`, `"populated": 3`, `"explicit_missing": 0`. Source release/vintage remains `unknown`; neither `Prepared`, fetch time nor HTTP Last-Modified was substituted for it.

### Named-package failure record

Exact configured command executed (exit 1):

```sh
/tmp/abs-sdmx-python-study/venv/bin/python docs/research/sdmx-ingestion/prototypes/python/probe.py --library pandasdmx --evidence-dir /tmp/abs-sdmx-python-study/pandasdmx-final --live
```

`GET https://data.api.abs.gov.au/rest/dataflow/ABS/CPI/2.0.0?references=all`, Accept `application/vnd.sdmx.structure+xml;version=2.1`; UTC `2026-12-10T23:11:04.447051+00:00` to `2026-12-10T23:11:04.730131+00:00`; HTTP `200`, transport completed, decoded bytes `189530`. Retained `/private/tmp/abs-sdmx-python-study/pandasdmx-final/response-0.xml`; SHA-256 `257b88e1c24b8ef06954b43d7c73923a160269a984140f1fd434957c7fe65cba`. Producing commit for this attempt was `029528380915d2a89a4a9c002eb0ed763bea0612`, before attribute-label enrichment.

Quoted failure: `pandasdmx.exceptions.XMLParseError: RuntimeError`. Log: `/tmp/abs-sdmx-python-study/evidence/pandasdmx-final.log`; request/context JSON remain beside the body. Data retrieval and full normalization did not run for this attempt. The independent retained-data reader command returned `pandaSDMX retained real data reader: 3 observations; dataset attributes: {BASE_PERIOD: 25}`; that was a reader-only check, not a successful live ingestion path.

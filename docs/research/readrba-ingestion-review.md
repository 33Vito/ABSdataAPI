# readrba ingestion review

Checked: 2026-12-04. Question: what can ABSdataAPI reuse from readrba's ingestion design?
Scope: source inspection, package metadata and small offline checks. No pipeline code, config or pin is changed. Recommendations describe possible changes, not implementation approval.

## Finding

readrba is a useful reference for discovering RBA tables, adapting workbook layouts and exposing economic metadata. It is a file downloader and tidier, not an SDMX ingestion system or a revision store. Use its patterns for an RBA reconciliation adapter; retain our own version, completeness, snapshot and base checks. [checked: S2-S8; A1]

## Identity and release status

- The current CRAN package is **0.1.12**, published **2025-08-18 23:50:24 UTC**. Maintainer: Matt Cowgill; Angus Moore is a contributor. Software licence: **MIT + file LICENSE**. The checked CRAN results page lists 13 builds of 0.1.12, all OK, with update time 2026-12-04 06:50:26 CET. This does not prove that every live-source test runs on CRAN. [checked: S1, S10]
- Upstream is **MattCowgill/readrba**. The inspected default-branch HEAD is `15caf43016fdbdc8b36e1bb149248c75f7b29091`, dated **2025-08-04 22:19:00 UTC**, with DESCRIPTION version 0.1.12. The newest GitHub release by publication time is 0.1.11, published 2024-09-27; GitHub marks the older 0.1.5 as Latest. CRAN publication, source commit and GitHub release are different dates. [checked: S1, S11]
- It covers current and historical Statistical Tables, including A-series tables, plus RBA forecasts and a cash-rate convenience function. The bundled catalogue contains A1, A2, A3, A3.1, A3.2, A4-A7; this is a package snapshot, not a fresh inventory of today's RBA site. Some tables are explicitly unreadable. The software MIT licence does not license the downloaded data; the package directs users to RBA conditions. Those data terms were not cleared in this review. [checked: S3, S5, S8, S12; P1]

The CRAN 0.1.12 source archive was downloaded separately. `diff -qr` found no differences between its `R/` directory and the inspected upstream `R/`. Archive sha256: `2063f6cf6545328de623771d6f3343d63ac48e6801513071b7d6b769ed467232`. This comparison covers runtime R files, not the entire release archive. [checked: P1]

## How ingestion works

### Discovery and bytes

`read_rba(table_no=..., series_id=..., cur_hist=..., update_urls=...)` first maps a table number to workbook URLs. A series ID is resolved through bundled `series_list` metadata to its table and current/historical category. The table path defaults to bundled `table_list`; `update_urls=TRUE` scrapes the live catalogue instead. Failed URL checks trigger another catalogue scrape. A wholly unmatched request errors before this fallback, so it is not automatic discovery of newly added series. [checked: S2-S3]

The scraper reads `https://www.rba.gov.au/statistics/tables/` or `https://www.rba.gov.au/statistics/historical-data.html`, selects XLS/XLSX links with CSS selectors, and derives table numbers/titles from link text. One table can map to multiple files. Historical exchange-rate tables without official numbers receive package-defined identifiers. This is HTML discovery plus workbook downloading, not an RBA data API or CSV reader. [checked: S3; S2 `get_rba_urls`]

The downloader uses `utils::download.file`, binary mode, a package User-Agent, `cacheOK=FALSE` and the optional `R_READRBA_DL_METHOD` environment setting. It downloads the entire workbook into `path`, default `tempdir()`, under its URL basename. There is no period filter at the network boundary; series selection occurs during parsing. [checked: S2, S4]

### Parsing, identity and layout changes

The loader checks the file signature, repairs a mismatched Excel extension and chooses XLS/XLSX parsing accordingly. It reads all sheets except a named exclusion list, which includes Notes and Series breaks. This is useful format handling, but omitted note sheets can contain economically relevant context. [checked: S4]

The normal parser finds Series ID or Mnemonic and Description rows rather than relying only on fixed column positions. It combines title, ID and description while pivoting wide data to long form, then exposes `date`, `series`, `series_id`, `description`, `frequency`, `series_type`, `units`, `source`, `pub_date`, `value` and `table_title`. Dates accept Excel serials, text dates and mixed formats. The `source` column is copied from the Source metadata row; government-name and whitespace normalization applies to `series` and `description`. The returned frame is not a verbatim source representation. [checked: S5]

Known exceptions have explicit adapters for old F2/F16/F17 layouts and A5 intervention data. A missing Publication date label is repaired when a particular row looks like a date. The minimal format check requires Title, Description and Source labels; later parsing rejects a missing Series ID row. This is a collection of guarded layout fixes, not schema negotiation or a general detector of semantic changes. NEWS records releases prompted by workbook changes and incomplete columns. [checked: S5, S9; P1]

Ranges such as `17 to 17.5` become their midpoint. Unparseable values become NA, and the normal tidier drops NA-valued rows. Entirely empty columns, and columns whose first four metadata cells are all missing, are removed. These choices support convenient analysis but must not become our completeness or missing-value policy. [checked: S5; P1]

### Cache, freshness and forecasts

The catalogue, series lookup and three forecast collections are shipped in `R/sysdata.rda`. `data-raw/internal_data.R` rebuilds these objects and stores them during package development. `browse_rba_tables(refresh=TRUE)` returns a fresh scraped catalogue; it does not persist a user cache. `browse_rba_series()` uses the bundled series lookup and has no refresh argument. There is no expiry-based refresh of that lookup. [checked: S6; P1]

Statistical workbooks are downloaded on each call rather than checked against a persistent cached data vintage. The inspected paths implement no ETag/Last-Modified comparison, content hash comparison, TTL, revision ledger or expected-release monitor. `pub_date` is preserved as source metadata, not used as a runtime update gate. Reusing a basename can replace the local file, so choosing a permanent `path` does not create immutable history. A forecast helper infers the latest publication month from archive links; the main refresh path still downloads the workbook unconditionally. These are findings about the inspected paths, not all possible downstream user workflows. [checked: S2, S4-S7]

Forecasts are different: `rba_forecasts(refresh=FALSE)` returns bundled data; default TRUE downloads `https://www.rba.gov.au/statistics/xls/smp-forecast-archive.xlsx`. It reads a Contents sheet and individual forecast sheets, warns about missing sheets, then joins descriptions, notes and source. Historical forecasts through 2014 and 2015-2018 SMP HTML tables are prepared into bundled objects. The combined result uses source priority for duplicate `(forecast_date, date, series)` combinations. `forecast_date` is an approximate publication month, not an exact release timestamp. Default filtering removes observations more than 180 days before the forecast date. These are forecast-vintage semantics, not an observation revision log. [checked: S7-S8]

### Failure and partial-result behaviour

The statistical downloader retries once after five seconds when an error is thrown, then errors with the URLs. The HTML reader has similar retry logic. The forecast workbook calls the lower-level downloader directly, so do not assume it inherits the statistical batch retry. There is no application-level checksum, expected-length test, atomic promotion or response manifest in these paths. A parseable partial workbook is not proven complete. [checked: S4, S7, S13]

Two offline fault checks exposed specific limits. Asking URL lookup for one known and one unknown table can return just the known URL without an error. A synthetic error inside the batch downloader leaves R's global timeout at 120 instead of restoring its prior value, because restoration is after the failing call. These observations establish the local behaviours only; they are not live RBA outages. [checked: P1; S2, S4]

## Engineering practice

Tests combine pure conversion and bundled-data checks with live website integration tests. Download, URL, current-table and refreshed-forecast tests use the live site and skip on CRAN/offline; historical-table and URL-refresh tests also skip CI. The checked tests tree has no recorded workbook or HTTP fixture files. Bundled forecast/catalogue objects support offline tests, but are not raw transport fixtures. The suite checks types, column counts, some expected series and broad row/date bounds; it does not demonstrate truncation, revision or raw-snapshot replay coverage. [checked: S9-S10]

GitHub workflow files configure a five-entry OS/R-version check matrix on pushes/PRs, a daily macOS check, coverage reporting and pkgdown publication. Their current execution success was not checked. NEWS explains source-driven fixes and internal-metadata refreshes; the maintainer-run rebuild script makes release content inspectable. User errors usually name the bad table, URL or format, although the main argument errors still say `cat_no` rather than `table_no`. [checked: S2, S6, S9-S11]

Provenance is useful to economists: units, adjustment/type, source, publication date and RBA series identifiers travel with values; forecasts retain both target and forecast dates. It lacks our per-run request/response hashes, retained metadata snapshots and processing commit. Its source descriptions are documentation, not proof that an RBA analytical series equals an ABS series. [checked: S5, S7; A1]

## Mapping to our invariants

The brief's eight concerns are shown below. The table relates series identity and lineage to AGENTS' Revisions and lineage rule, and covers Structural checks, Bounded/versioned fetch, Codelist resolution and Completeness. Reconciliation is covered in our published-table reconciliation notes; base checks belong to the Output contract. This is a comparison to the committed policy at `58ddf7b`, not an audit of the moving pipeline branch. [checked: A1]

| Concern | readrba behaviour | Transfer and difference |
| :--- | :--- | :--- |
| Series identity | RBA series ID plus title/description; lookup through bundled catalogue. [S2,S5] | Keep identifiers distinct from labels. An RBA mnemonic is not our agency/flow/version/full-key identity. |
| DSD-pinned codelists | Reads workbook metadata; no DSD or codelist version. [S4-S5] | Same need for economic meaning, different protocol. Retain our DSD reference pins. |
| Structure before fetch | Catalogue readability flag before download; signature/metadata checks after it. [S2-S5] | Copy format checks for workbook canaries. It cannot replace pre-ingestion SDMX structure comparisons. |
| Bounded/versioned fetch | Whole workbook at mutable URL; current versus historical selector. [S2-S4] | A table snapshot is not a dataflow version. Retain bounded ABS requests and immutable downloaded snapshots. |
| Completeness | Basic structure, nonempty result and test bounds; NA rows removed. [S2,S5,S9] | Reject as a completeness contract. Require expected coverage, transport checks and explicit missingness. |
| Revisions within one identity | Latest workbook replaces local basename; forecasts carry issuance months. [S4,S7] | Forecast vintages are useful but do not supply an observation-revision ledger. Keep both retrieval snapshots. |
| Lineage | Named historical adapters, synthetic table IDs, forecast source priority. [S3,S5,S7] | Copy explicit mappings as documented adapters. Do not silently splice ABS flows based on labels or priority. |
| Base-type invariants | Units/type retained; no reference-base validator found in inspected loaders/tidiers. [S4-S5,S7] | Workbook metadata is an input to comparison, not proof of a valid base. Keep our original/SA/FY-base distinctions. |

## Recommendations

These are design recommendations inferred from the cited source, not tested changes to our pipeline. Cost is relative effort: low is a bounded adapter/check; medium needs fixtures and integration; high adds an ingestion domain. [inferred: S2-S10; A1]

| Decision | Concrete ABSdataAPI change | Cost | Evidence |
| :--- | :--- | :--- | :--- |
| take | Give the RBA reconciliation adapter an explicit table/series registry with source URL, source date, refresh command and unknown-ID rejection. Refresh discovery separately from data retrieval. | medium | S2-S3,S6; mixed-ID check P1 |
| take | Detect workbook format from bytes; add named, narrow layout adapters with saved-fixture tests and a recorded repair log. | medium | S4-S5,S9 |
| take | Carry source units, adjustment and publication metadata into canary comparison records, alongside our unchanged ABS identity and source snapshots. | low-medium | S5,S7; A1 |
| take | Separate deterministic parser/failure fixtures from an explicitly enabled live RBA canary job. Do not equate CRAN or general CI green with live-source coverage. | medium | S9-S10 |
| reject | Do not copy dropping NA/unparseable values or midpoint conversion into raw ingestion. Preserve raw text/status; put approved conversion in a derived field with method. | low-medium | S5; P1 |
| reject | Do not use temp-file/basename replacement and successful parsing as a cache, completeness proof or revision store. Retain atomic, hashed raw snapshots and per-run manifests. | medium | S4; P1; A1 |
| investigate | If economists need RBA forecast vintages, evaluate a separate adapter retaining forecast month, target period, source priority and raw ranges. Keep this outside the current ABS slice until requested. | high | S7-S8 |

## Verification limits and reproducible checks

No live RBA workbook ingestion was executed, so present endpoint availability, every supported layout and current freshness remain [unverified]. The full upstream suite was not run: local R is 4.4.2 and `testthat` is absent. No dependency was installed. GitHub workflow files were read; their latest run outcomes were not checked. Current RBA data reuse terms and every bundled forecast's source fidelity were not audited. [checked: P1; unverified for the stated exclusions]

P1 was run with `Rscript /tmp/abs-rb-1-probes.R` against the pinned clone. It sourced the existing functions and used mocks, without network calls. The central checks can be repeated with this R code after cloning and checking out the source commit:

```r
root <- "/tmp/abs-rb-1-readrba"
e <- new.env(parent = globalenv())
source(file.path(root, "R/get_rba_urls.R"), local = e)
e$table_list <- data.frame(current_or_historical = "current", no = "A1",
                          url = "https://example.invalid/a1.xlsx")
e$url_exists <- function(urls) rep(TRUE, length(urls))
length(e$get_rba_urls(c("A1", "MISSING"))) # 1, without error
source(file.path(root, "R/download_rba.R"), local = e)
e$dl_file <- function(...) stop("synthetic transfer error")
old_timeout <- getOption("timeout")
options(timeout = 13)
tryCatch(e$do_download_files("https://example.invalid/a.xlsx", tempfile()),
         error = function(e) invisible(NULL))
getOption("timeout") # 120 after the error
options(timeout = old_timeout)
source(file.path(root, "R/rba_value_to_num.R"), local = e)
e$rba_value_to_num(c("17 to 17.5", "N/A")) # 17.25, NA
source(file.path(root, "R/check_if_rba_ts.R"), local = e)
e$check_if_rba_ts(data.frame(x = c("Title", "Description", "Source"))) # TRUE
```

The executed script also loaded `R/sysdata.rda` and listed its seven objects and A-series entries. Release comparison command: `diff -qr /tmp/abs-rb-1-readrba/R /tmp/abs-rb-1-cran/readrba/R`, output empty. CRAN archive URL: `https://cran.r-project.org/src/contrib/readrba_0.1.12.tar.gz`. These checks did not measure network reliability or establish a production failure. [checked: P1, command outputs recorded in this task]

## Source locators

All sources were checked 2026-12-04. For S2-S13, local source locators are the named paths and line ranges at upstream commit `15caf43016fdbdc8b36e1bb149248c75f7b29091`, cloned to `/tmp/abs-rb-1-readrba`. The snapshot's commit date is 2025-08-04 UTC; this is not a claim that every file changed that day. The links reopen those exact bytes.

- **S1:** [CRAN DESCRIPTION](https://cran.r-project.org/web/packages/readrba/DESCRIPTION), Version/Maintainer/License/Date-Publication, source publication 2025-08-18; [upstream DESCRIPTION](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/DESCRIPTION#L1-L27), lines 1-27. [checked]
- **S2:** [R/read_rba.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/read_rba.R#L76-L220), lines 76-220; [R/get_rba_urls.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/get_rba_urls.R#L12-L58), lines 12-58. [checked]
- **S3:** [R/scrape_table_list.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/scrape_table_list.R#L25-L124), lines 25-124. [checked]
- **S4:** [R/download_rba.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/download_rba.R#L14-L78), lines 14-78; [R/load_rba_sheet.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/load_rba_sheet.R#L8-L76), lines 8-76. [checked]
- **S5:** [R/tidy_rba.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/tidy_rba.R#L10-L231), lines 10-231; [R/prelim_tidy_rba.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/prelim_tidy_rba.R#L10-L249), named layout adapters; [R/check_if_rba_ts.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/check_if_rba_ts.R#L9-L18); [R/rba_value_to_num.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/rba_value_to_num.R#L18-L52). [checked]
- **S6:** [R/browse_data.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/browse_data.R#L47-L79), lines 47-79; [data-raw/internal_data.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/data-raw/internal_data.R#L14-L51), lines 14-51 and 230-248. [checked]
- **S7:** [R/rba_forecasts.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/rba_forecasts.R#L18-L266), provenance docs lines 18-42, combination lines 50-110, archive parser lines 158-266. [checked]
- **S8:** [data-raw/internal_data.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/data-raw/internal_data.R#L53-L157), historical forecast preparation, lines 53-157 and 209-248; [R/read_cashrate.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/read_cashrate.R#L22-L51), lines 22-51. [checked]
- **S9:** [tests/testthat/test-read_rba.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/tests/testthat/test-read_rba.R#L1-L134), lines 1-134; tests/testthat/test-download_rba.R:3-20, test-rba_forecasts.R:1-41, test-rba_value_to_num.R:1-38 and test-browse_data.R:1-33 at the same commit; [NEWS.md](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/NEWS.md#L1-L40), lines 1-40. [checked]
- **S10:** [.github/workflows/R-CMD-check.yaml](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/.github/workflows/R-CMD-check.yaml#L3-L51), lines 3-51; R-CMD-check-cron.yaml:1-26, covr.yaml:14-48 and pkgdown.yaml:1-18 at the same commit. [CRAN checks](https://cran.r-project.org/web/checks/check_results_readrba.html), page update 2026-12-04 06:50:26 CET, 13 version rows all OK in the directly fetched HTML. [checked]
- **S11:** [upstream commit](https://github.com/MattCowgill/readrba/commit/15caf43016fdbdc8b36e1bb149248c75f7b29091), commit date 2025-08-04 UTC; [GitHub releases](https://github.com/MattCowgill/readrba/releases), individual publication dates from `gh release list -R MattCowgill/readrba --limit 5 --json tagName,publishedAt,isLatest`. [checked]
- **S12:** [LICENSE.md](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/LICENSE.md#L1-L21), lines 1-21; [README disclaimer](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/README.md#L411-L415), lines 411-415. [checked]
- **S13:** [R/safely_read_html.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/safely_read_html.R#L13-L44), lines 13-44; [R/url_exists.R](https://github.com/MattCowgill/readrba/blob/15caf43016fdbdc8b36e1bb149248c75f7b29091/R/url_exists.R#L6-L27), URL checking uses GET. [checked]
- **A1:** ABSdataAPI `AGENTS.md` at `58ddf7b91c2a011b89c5fd235e96db6e45775827`, Ingestion invariants and Output contract, read in the authorized research worktree; [local policy](../../AGENTS.md). [checked]

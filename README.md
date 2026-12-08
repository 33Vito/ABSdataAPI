# ABSdataAPI

Proof of concept for automated ingestion of Australian Bureau of Statistics (ABS) data for Reserve Bank of Australia (RBA) economists.

The pipeline will poll the ABS Data API, a free and keyless SDMX 2.1 REST service at `https://data.api.abs.gov.au/rest/`, for RBA-core indicators such as CPI, Labour Force, National Accounts, WPI and International Trade. It will resolve codelist codes to readable labels and write CSV/Parquet output with provenance metadata.

**Status:** the Phase 1 pipeline for the ABS Data API (channel C1) is built in `src/absdataapi/` for CPI, CPI_Q, LF, ANA_AGG and WPI. Phase 2 (more channels, series mapping and reconciliation) is at the design-draft stage.

## Start here

| Document | Role |
| :--- | :--- |
| [Ingestion pipeline spec](docs/spec/ingestion-pipeline.md) | **Phase 2 design draft.** Channels C2–C7, series mapping, reconciliation and the channel decision matrix, on top of the built Phase 1 C1 pipeline. Builds on the research below. |
| [ABS API research notes](docs/research/abs-api-research.md) | **Implementation evidence.** Live-tested endpoints, verified dataflows (§5), release timing (§6), pitfalls (§8) and the Phase 1 architecture (§9). |
| [Central bank ingestion report](docs/research/central-bank-ingestion/report.md) | **Design rationale.** How the RBA, Fed, Bundesbank and BoK (with the BoE as a benchmark) ingest national statistics, and why that supports a bounded, auditable pull. |
| [ABS series continuity](docs/research/abs-series-continuity.md) | **Version and lineage research record (draft).** Cross-review strengthened; its follow-ups are reconciled. Recorded changes to dataflow versions, codelists and reference bases. |
| [Published table reconciliation](docs/research/published-table-reconciliation.md) | **Parity research draft (cross-review strengthened; follow-ups reconciled).** How Data API output compares with ABS workbooks and RBA tables, the decision taxonomy (§6) and the recommended Phase 1 checks (§8). |
| [Reconciliation status register](docs/research/reconciliation-status.md) | **Claim disposition register.** How each superseding claim in the two notes above was reconciled into the ABS API notes, and which probes are still unresolved. |
| [Research notes index](docs/research/central-bank-ingestion/report.md#research-notes) | The five cited source notes behind the report. |

## Evidence rules

Only claims that the research notes verified count as facts. Everything else stays labelled as unverified.

- **Verified:** the base URL is `https://data.api.abs.gov.au/rest/` and there is no auth key. The API uses SDMX 2.1. The ABS gateway documents a 30-second timeout and a 10 MB response limit. The verified dataflow IDs and versions are listed in §5 of the ABS notes.
- **Release time:** under the ABS [Policy on Pre-Release Access](https://www.abs.gov.au/about/legislation-and-policy/policy-pre-release-access-abs-statistics), the website generally releases at 11:30am Canberra time, and the Indicator API publishes when the embargo lifts.
- **Not guaranteed:** the ABS doesn't document when data reaches the Beta Data API after the embargo lifts, so that time varies. "~12:30pm" is a community assumption. Poll from 12:00pm Canberra time on release days and accept variable latency.
- **Unverified:** the 1M-observation cap per request and the "CSV required above 100K observations" rule come from community repositories. Don't treat either as a hard limit. Size requests to the documented gateway limits and test them empirically.
- **Unreliable:** don't use `updatedAfter` in production. Use bounded `startPeriod`/`endPeriod` slices and value comparison instead.
- Candidate dataflow IDs must be checked against the metadata endpoint before use.

When a new probe changes one of these facts, record it in the relevant research note and reconcile it into the ABS API research notes first. Then update this section and any consuming config before code relies on it. Complete these dependent updates in the same change. Research Bot owns research evidence and this Evidence rules section. AGENTS.md and CLAUDE.md contain policy and pointers rather than copied operational API values; update them when that policy or those pointers change. Other contributors submit evidence and proposed corrections to that owner.

The [reconciliation status](docs/research/reconciliation-status.md) records the disposition of the specialist notes' superseding claims. For ABS reuse and attribution, see the [licence evidence](docs/research/abs-data-licence.md). Product-specific exceptions still require a source-level check.

The [data dictionary and diff research](docs/research/data-dictionary-research.md) evaluates proposed metadata generation, validation and change monitoring against pinned upstream sources and the existing pipeline. The [data-dict and data-diff design](docs/research/data-dictionary/design.md) and the [prototype record](research/data-dictionary/prototype.md#0-decided-behaviour-tony-2026-12-09) describe the decided workflow: a dictionary seeded once per dataflow and curated in `config/data-dict/`, checked on each run against the typed Parquet view, report only. The pipeline publishes that view (`*.typed.parquet`: exact decimal `obs_value`, real nulls) next to the unchanged string Parquet; it is not part of `content_hash`, and a failure to write it never blocks publication.

## Repository layout

```
README.md                  Human entry point; canonical layout, naming and evidence rules
AGENTS.md                  Rules and pointers for all agents; no API values
CLAUDE.md                  Claude Code–specific instructions
docs/
  spec/
    ingestion-pipeline.md  Phase 2 design draft: channels, mapping, reconciliation
  research/
    abs-api-research.md    ABS API implementation evidence
    abs-series-continuity.md
                           Dataflow version, codelist and lineage evidence
    published-table-reconciliation.md
                           Parity with ABS workbooks and RBA tables
    reconciliation-status.md
                           Dispositions of the specialist notes' superseding claims
    abs-data-licence.md    ABS licence and attribution evidence
    data-dictionary-research.md
                           data-dict and data-diff tool research
    data-dictionary/       data-dict.yaml and diff report design, with mocks
    central-bank-ingestion/
      report.md            Cross-jurisdiction design rationale
      notes/               Source notes for the report, one per jurisdiction or theme
```

### Python layout

Built for Phase 1 (C1). Phase 2 extends the same package; see the spec.

```
pyproject.toml             Package metadata and dependencies
src/absdataapi/            Pipeline package (fetch, codelist resolution, storage, provenance)
tests/                     Test suite
config/                    Dataflow list (verified IDs and versions from ABS notes §5), not hardcoded
config/data-dict/          Curated data-dict.yaml per dataflow (seeded once, edited by hand)
outputs/                   Generated output (gitignored); per published run: string CSV and Parquet, the typed Parquet view (`*.typed.parquet`) and the manifest
```

## Naming and placement

- File and directory names use lowercase kebab-case (`south-korea-bok.md`). They contain no spaces, capitals or underscores. Python modules are the exception and follow PEP 8 (`snake_case.py`).
- Build specs go under `docs/spec/`. Research and reference material goes under `docs/research/`. A multi-file study gets its own directory with `report.md` and a `notes/` folder.
- Generated data goes in `outputs/` and is never committed.
- Use relative links between documents. After you move or rename a file, update every link that points to it and check that each one still resolves, including `#section` anchors.

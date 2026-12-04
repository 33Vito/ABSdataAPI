# ABSdataAPI

> ABS automated data ingestion PoC for economists at the Reserve Bank of Australia.

Read [README.md](README.md) for the project overview, repository layout, naming rules and evidence rules. Read [AGENTS.md](AGENTS.md) for the rules that apply to all agents. This file only adds instructions specific to Claude.

## Model

Use `claude-sonnet-5-5` for all coding in this project (pinned, not alias).

## Project context

Goal: build a Python pipeline that polls the ABS Data API for RBA-core economic indicators, resolves codelist codes to readable labels, and writes structured CSV/Parquet with provenance metadata. Use README and the research notes for API properties and verified coverage.

Operational constraints (API base URL, release timing, gateway limits, which claims are verified) are summarised in the [README "Evidence rules"](README.md#evidence-rules) section, which links the research notes that record them. Follow it, and don't copy those facts into this file.

## Files

- `docs/research/abs-api-research.md`: ABS API implementation evidence (verified dataflows §5, Phase 1 architecture §9)
- `docs/research/central-bank-ingestion/report.md`: design rationale from five central banks
- `docs/research/central-bank-ingestion/notes/`: source notes for the report
- `docs/research/abs-series-continuity.md`: dataflow version, codelist and lineage evidence
- `docs/research/published-table-reconciliation.md`: parity with ABS workbooks and RBA tables, and the decision taxonomy
- `docs/research/reconciliation-status.md`: dispositions of the specialist notes' superseding claims, and the unresolved probes
- `docs/research/abs-data-licence.md`: ABS licence, attribution and modification-notice evidence

# ABSdataAPI

> ABS automated data ingestion PoC for economists at the Reserve Bank of Australia.

Read [README.md](README.md) for the project overview, repository layout, naming rules and evidence rules. Read [AGENTS.md](AGENTS.md) for the rules that apply to all agents. This file only adds instructions specific to Claude.

## Model

When coding in Claude Code, use the model ID `claude-opus-5-5`. If the session runs on another model, report the mismatch and get Tony's yes before coding; independent non-coding work may continue.

## Project context

Goal: build a Python pipeline that polls the ABS Data API for RBA-core economic indicators, resolves codelist codes to readable labels, and writes structured CSV/Parquet with provenance metadata. Use README and the research notes for API properties and verified coverage.

Operational constraints (API base URL, release timing, gateway limits, which claims are verified) are summarised in the [README "Evidence rules"](README.md#evidence-rules) section. Follow that summary and use [Start here](README.md#start-here) for the underlying notes. Keep operational values out of this file.

## Research references

- `docs/research/abs-api-research.md`: ABS API implementation evidence (dataflow evidence and candidates §5, Phase 1 architecture §9)
- `docs/research/central-bank-ingestion/report.md`: design rationale from five central banks
- `docs/research/central-bank-ingestion/notes/`: source notes for the report
- `docs/research/abs-series-continuity.md`: dataflow version, codelist and lineage evidence
- `docs/research/published-table-reconciliation.md`: parity with ABS workbooks and RBA tables, and the decision taxonomy
- `docs/research/reconciliation-status.md`: dispositions of the specialist notes' superseding claims, and the unresolved probes
- `docs/research/abs-data-licence.md`: ABS licence, attribution and modification-notice evidence

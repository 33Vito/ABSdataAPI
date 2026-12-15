# ABS research reconciliation status

Date checked: 2026-12-04. Task: ABS-AGENTS-1 supplementary facts.

This register reconciles the change lists in continuity §7 and published-table reconciliation §8 against the consolidated ABS API notes. All API findings below come from their recorded 2026-11-23 probes. No API request was rerun for this integration. A settled document correction does not establish present API availability or independently validate every original measurement.

The source records are available in baseline commit `6e2704ee4ba2561e20345b4efc0a44a9ebd40052`. Locators below refer to sections in those records, with the integration changes in this commit. Original logs and quotations are historical evidence, not alternative instructions.

## Dispositions

| ID and original claim | Disposition in abs-api-research.md | Source locator |
| :--- | :--- | :--- |
| C1: §9 WPI 1.0.0 | Corrected to 1.2.0, consistent with §5. Old-version 404 is a dated finding. | [Continuity F1](abs-series-continuity.md#f1-a-new-major-version-replaced-the-old-one-under-the-same-dataflow-id-and-both-remain-live), baseline lines 42-50 |
| C2: CPI_M and CPI contain the same monthly data | §4 now distinguishes different statistics and prohibits an assumed simple rebase. | [Continuity F3](abs-series-continuity.md#f3-the-same-series-key-in-a-successor-dataflow-is-a-different-statistic), baseline lines 70-95 |
| C3: Prefer CPI_Q for quarterly tables | §4 and §9 distinguish headline original CPI in CPI from older-basis quarterly SA/underlying measures in CPI_Q. Ingest both when both are required. | Continuity F3; [reconciliation §4](published-table-reconciliation.md#4-case-study-2--consumer-price-index-cpi-200--cpi_q-100-vs-64010-excel-vs-rba-tables-g1--g4) |
| C4: CPI 2.0.0 history is 1972+ | §4 now gives quarterly All groups from 1948-Q3 and monthly from 2024-04, scoped to the recorded probes. | Continuity F1, baseline lines 43-45 |
| C5: All CPI series have September 2025 base | §4 and §5 scope that base to headline original CPI and flag the 18 monthly SA exceptions. No universal equals-100 test. | [Continuity F6](abs-series-continuity.md#f6-the-base_period-attribute-does-not-always-match-the-dataand-naive-v--100-detection-fails), baseline lines 134-150; reconciliation §4, §7.1 |
| C6: NonProductionDataflow warns of ceased/stale data | §5 and §8 now say the flag is not a currentness test. BOP had data through 2026-Q2 in the recorded probes. | [Continuity F7](abs-series-continuity.md#f7-status-signals-ceased-nonproductiondataflow-and-dataconstraints), baseline lines 152-157; reconciliation §8 |
| C7: A listed version is the only available version | §8.10 qualifies §5 and historical §11 as selected versions, not exhaustive inventories. Five audited flows had multiple versions; older versions can stop silently. | Continuity F1, baseline lines 42-50 |
| C8: LF has no transition caveat | §8.10 distinguishes headline LF continuity through 2026-10 from LF_EDU stopping after 2026-03. | [Continuity F8](abs-series-continuity.md#f8-counterexamples-beyond-cpi-in-place-rebases-and-silent-stops-without-version-bumps), baseline lines 159-165 |
| P1: CPI_Q can replace quarterly CPI | Corrected with C3. | Reconciliation §8 follow-up 1, baseline line 791; §4 |
| P2: Codelist endpoint not verified | §8.2 links the recorded inline-label, referenced-codelist and direct-codelist requests. | [Reconciliation §2](published-table-reconciliation.md#absence-of-abs-series-ids-and-verified-codelist-resolution), baseline lines 54-64; §8 follow-up 2 |
| P3: BOP flag suggests stale data | Corrected with C6. Recorded coverage through 2026-Q2 is not a claim of current December coverage. | Reconciliation §8 follow-up 3, baseline line 793 |
| P4: WPI 1.0.0 in architecture | Corrected with C1. | Reconciliation §8 follow-up 4, baseline line 794 |
| P5: General DECIMALS rule; codelist membership means data exists | §8.2 and §8.11 now scope DECIMALS to audited LF, require key validation, and distinguish codelist membership from available data. | Reconciliation §8 follow-up 5, baseline lines 795-799; §8 Tier 1 |
| P6: NonProductionDataflow status inference | Corrected with C6. Exact flag semantics remain undocumented. | Reconciliation §8 follow-up 6, baseline line 800; continuity F7 |

## Unresolved scope and required probes

- C9: The old §4 CPI_Q history cell said `1972+` without establishing the earliest period for every required series. It is superseded by an unresolved marker. Query `https://data.api.abs.gov.au/rest/data/ABS,CPI_Q,1.0.0/{full-key}?format=csv&firstNObservations=1` for each selected key. Record the returned period and retrieval timestamp.
- Present availability is not revalidated. Before consuming a configured flow, query `/rest/dataflow/ABS/{id}/all?detail=allstubs` and a bounded data slice for the selected exact version/key. Record HTTP/transport outcome, coverage and metadata. Do not promote dated endpoints or row counts to current guarantees.
- Release-day lag and the `api_not_yet_updated` classification remain design hypotheses. On an actual release day, fetch the named ABS workbook and bounded API series, record timestamps, compare latest periods, and retain both vintages before interpreting differences. See reconciliation §9 gaps.
- **Contested** — For seasonally adjusted monthly indices, [the reconciliation rule](published-table-reconciliation.md#followed-discrepancy-5-base_period25-metadata-bug-in-cpi200) flags any off-base match, while [continuity §5](abs-series-continuity.md#5-what-phase-1-should-do) tests the first period. [Continuity F6](abs-series-continuity.md#f6-the-base_period-attribute-does-not-always-match-the-dataand-naive-v--100-detection-fails) records incidental matches. Preserve documented quarantines. Block only new classifications that depend on this disputed trigger until Research resolves it.
- Original probe artefact completeness and every research numerical claim were not independently audited in this integration. Reproduction scripts and source lists remain in the two specialist notes. This register is not an acceptance of those entire documents.

## Fact ownership and update order

Research Bot owns evidence maintenance in `docs/research/` and the README Evidence rules summary. Other bots may submit probes and proposed changes. The task owner coordinates changes to other bots' deliverables.

The order is probe record, relevant specialist research note, consolidated `abs-api-research.md`, README Evidence rules, then consuming config. Label conflicting claims contested and record the issue as unresolved. No code or config may rely on a contested claim until the conflict is resolved. `AGENTS.md` and `CLAUDE.md` point to these policies and records; they do not carry operational values. This order adds an explicit consolidation step to the proposed probe-to-research-to-README-to-config chain.

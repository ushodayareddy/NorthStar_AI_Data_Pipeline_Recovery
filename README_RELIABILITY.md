# NorthStar Day 06 — Reliability module
**Assigned engineer: Gunda Jyothsna Sree | 26 December 2026**

This is a standalone, read-only Python rules engine for the six incident scenarios in the team's NorthStar starter. This contribution-only ZIP relies on the existing team starter input/ directory. It omits the raw inputs to avoid duplicating or replacing shared datasets. The included reference reports were calculated from the exact shared fixtures. The module does not modify any teammate's application, AI assistant, approval flow or recovery simulator; it provides the numerical evidence and severity they can consume.

## Run on Windows

Extract this ZIP and copy its contents into the team NorthStar repository root or the previously extracted standalone module folder that already contains input/. Open Command Prompt in that folder.

```bat
python --version
python reliability.py
python -m unittest -v test_reliability
python reliability.py --incident INC-01
python reliability.py --incident INC-02
python reliability.py --incident INC-03
python reliability.py --incident INC-04
python reliability.py --incident INC-05
python reliability.py --incident INC-06
```

Python 3.10+ is sufficient; the reliability module uses only the standard library. No API key, Java, Spark, database, or package installation is required. The original shared web app may still require pandas. Do not execute generate.py against the team's shared inputs; that script overwrites the fixture directory.

The CLI calculates all six rules each time. --incident adds compact evidence and metrics for one rule (full IDs are in CSV/JSON). The default report container is reliability_outputs/; --input and --output accept paths. Each execution publishes a fresh, immutable run-<UUID>/ subdirectory and prints its exact location; use the returned generation path, not the historical root reference files. Raw fixtures are never regenerated. Each test uses a disposable copy. A missing or invalid scenario file produces a NEEDS_INVESTIGATION status instead of guessed impact; the CLI exits nonzero when this occurs.

## Verified incident results (shared B26 fixtures)

| Rule | Evidence and calculated impact | Severity |
|---|---|---|
| INC-01 | 500 source rows, 320 target rows; 180 missing order IDs (321–500), 10 affected products; missing sales value 18,000.00 | Critical |
| INC-02 | 1,000 retry rows, 500 distinct keys; 500 duplicate keys, 500 excess rows; confirmed identical duplicate value 50,000.00 | High |
| INC-03 | 500 assumed-paid orders, 491 successful payment rows, 490 distinct matched order IDs; expected 50,000.00 vs received 49,080.00; variance 920.00 | High |
| INC-04 | quantity removed, qty added; same-type possible rename; 500 incoming rows at risk | Critical |
| INC-05 | Five orders dated 2026-12-20 are strictly before watermark 2026-12-24; 500.00 order value potentially missed | Medium |
| INC-06 | 15 invalid quantity rows out of 500, 3.00% vs 2.00% threshold; 485 otherwise valid candidates; HOLD_BATCH | High |

The six scenarios share one source and are independent. Never sum these values into one total loss. All monetary values use exact integer minor-unit arithmetic and synthetic amount units (the starter dashboard presents rupees). Financial_impact_magnitude is absolute missing/duplicate/late exposure, or gross payment discrepancy (shortfalls plus excess, not the signed net).

### Reconciliation: distinguish references from repeated captures
All baseline orders are assumed paid (the starter has no order payment-status column). Each expected order amount is quantity × unit_price − discount; discount is an absolute line amount. Aggregate only documented successful payment rows (case-insensitive success), including all captures as recorded. The supported non-success value is failed; any other status requires contract confirmation. Known-success totals are provisional when an unknown status appears, and the affected order is not counted as confirmed missing solely on that basis. Compare each order ID and include orphan payment orders in an outer-key union. Do not silently drop repeated captures or deduplicate actual payment IDs when calculating the raw discrepancy.

- Missing successful payments: order IDs 491–500 (10 orders, 1,000.00).
- Underpayment: order 1, expected 100.00 / actual 80.00 / short 20.00.
- Multiple successful captures: order 490, two distinct payment IDs 490 and 491, expected 100.00 / actual 200.00 / excess 100.00.
- Exact repeated payment_id values: zero. This is repeated capture for one order, not repeated payment_id.
- 12 unique affected order IDs: 10 missing and 2 with amount mismatch (one of these has multiple captures).
- Positive shortfall 1,020.00; excess received 100.00; signed net variance 920.00 = 50,000.00 − 49,080.00.

### Severity conditions (deterministic)
- INC-01: Critical when a failed load is corroborated by absent source IDs, or payload mismatch is detected; otherwise High for target inconsistency. Metadata disagreement or missing load corroboration is separately flagged NEEDS_INVESTIGATION.
- INC-02: Critical if duplicate payloads conflict or the repeated key is blank; otherwise High when duplicate extra rows occur.
- INC-03: High if any missing, orphan, amount-mismatch, multiple capture, or repeated payment ID exists, even if the net variance happens to cancel.
- INC-04: Critical for removed contract fields or observed type change; Medium for additive-only columns. A single same-type added/removed pair is a *possible* rename, not proof.
- INC-05: Medium when at least one valid event date is strictly before the configured watermark. Equality is not late under this contract.
- INC-06: High when distinct invalid rows / actual checked rows strictly exceeds configured threshold. Equality does not breach. Invalid rows must still be quarantined even when below threshold.
- Low / CLEAR means the rule has not triggered, not a recovery claim. NEEDS_INVESTIGATION means incomplete/inconsistent evidence and must not be treated as resolved. The engine uses severity, affected-record count, known absolute financial exposure and incident ID for deterministic ranking. Affected records are rule-specific (schema at-risk rows are not proven lost; duplicate count is extra rows); this is a simple ordering rather than a calibrated cross-pipeline risk score. The source does not supply pipeline criticality.

### Quality and schema limitations
Checks include positive integral quantity, ISO date, order/customer ID presence, and product references against provided inventory product IDs. No customer master is supplied, so customer referential validity cannot be established; only customer-ID presence is checked. Aggregate failures count each invalid source row once even if multiple rules fail. A technically SUCCESS run can still breach quality. Input contract data types are compared to observed nonblank CSV values (int64, float64, bool, object); all-blank fields are unverified, not fabricated. Type inference is a CSV demo heuristic; signed int64 limits and float64 finite-range/decimal round-trip checks prevent silently incompatible values. Unverified fields always require investigation. Owner-confirmed schema mapping is required before recovery. Late records are candidates for backfill based on event date and aggregate run metadata; the starter has no separate persisted target file for this scenario, so absence of individual keys must be verified downstream.

## Output files (within each new run directory)

| Path under reliability_outputs/run-<UUID>/ | Contents |
|---|---|
| incident_report.json | Ranked incidents, rule metrics, run/task/log/quality evidence, disposition and evidence references |
| incident_summary.csv | Concise ranked incident list |
| missing_orders.csv | Missing order IDs with product/value |
| duplicate_orders.csv | Repeated IDs, occurrences, excess rows, conflict/source match, confirmed extra value |
| payment_reconciliation.csv | Full expected, received, successful captures, payment IDs, variance and flags for every order/reference |
| schema_differences.csv | Removed, added, type-changed and unverified fields |
| late_records.csv | Event dates, watermark, affected products and values |
| quality_failed_rows.csv | Original row fields, source line number and failed rule codes |

Evidence/Jyothsna contains genuine reference executions made in the development workspace. Screenshots/Jyothsna contains nine genuine Windows screenshots provided by the engineer, including all six detailed incidents, 18 passed tests (3.679 seconds), and the eight generated reports. The included reference CSV/JSON files are not direct copies from the laptop, although the visible Windows controls match them.

## Team integration: stable API

```python
from reliability import analyze

result = analyze("input")
for item in result["incidents"]:
    print(item["incident_id"], item["severity"], item["status"], item["metrics"])
ledger = result["evidence_tables"]["payment_reconciliation"]
```

Ushodaya: give the AI diagnosis only incident-specific evidence, metrics and run excerpts from result; label hypotheses and do not let AI change counts. Use source-confirmed order_id keys and preserve raw files. Recovery and approval remain your separate module.
Shreya: read the ranked incidents and render status, severity, run_id, affected_records, evidence and metrics. Use the evidence_tables for drilldowns. The existing app.py in the starter currently uses its original detect/reconcile functions and hardcoded severity; it must be wired to the new API by the integration team. This package deliberately leaves app.py untouched so concurrent team work is not overwritten. Use status NEEDS_INVESTIGATION independently of severity. Rerun against the appropriate staged snapshot when verifying recovery, not the original incident fixture.
The supplied run-to-incident mapping uses NorthStar fixture run IDs 1–6; new datasets with different run IDs require mapping changes.

## GitHub change list (only your own contribution)
Copy these into the team repository root on your own branch:
- reliability.py
- test_reliability.py
- README_RELIABILITY.md
- reliability_outputs/
- Evidence/Jyothsna/
- Documentation/Individual_Contributions/Jyothsna_Day06_Individual_Contribution.md
- Screenshots/Jyothsna/ (nine genuine Windows screenshots included)

The input/ directory is intentionally omitted from this contribution-only archive. Use the existing team fixtures; do not replace or duplicate them. Do not overwrite teammates' README, app.py, tests, recovery files, or CI. Suggested branch: jyothsna-reliability-module. Create a PR to main and leave open for review.


## Sourcery review corrections (follow-up)

All 14 findings from PR #1 were addressed in the correction package. The original 18 tests were retained (test 17 now uses the returned generation path); 17 regression tests were added. **35/35 tests passed in the development reference environment** with the original six incident results and all original metric values unchanged. See SOURCERY_REVIEW_RESPONSE.md for the mapping and genuine test log. The earlier 18-test Windows screenshots remain historical evidence; a fresh Windows rerun and GitHub re-review are required.

- Inputs are captured twice and compared before all rules share immutable bytes. Changed captures fail closed; producers must still supply a stable batch, because a file-based snapshot is not a transactional lock against all external writes.
- Configuration errors affect only watermark/quality rules; missing ancillary evidence is reported separately. Partial-load and quality metadata disagreements trigger investigation.
- CSV exports escape formula-leading text; the in-memory evidence remains unchanged. CLI escapes control/format characters.
- Report publication uses a new private staging directory, exclusive file creation, and same-volume directory rename; each run has its own unique folder. Old reference reports at the container root remain unchanged. Do not read them as the latest run. No shared latest pointer is maintained. Linked report destinations (including Windows reparse points) are rejected; use a trusted output directory. Pass input_dir to write_reports() to enforce the output/input separation at API level.
- Monetary inputs that exceed the documented 1,000-digit/exponent bounds or contain sub-cent amounts are rejected as unverified rather than rounded. Float64 round-trip checks use its shortest decimal spelling, not exact binary representation.
- On Windows, if symlink creation is not permitted, the dedicated regression test may be skipped. It passed in the development environment; do not disable security settings to run it.

For integrations that read files rather than analyze(), migrate to the returned report path:

```python
from reliability import analyze, write_reports
result = analyze("input")
generation = write_reports(result, "reliability_outputs", input_dir="input")
report = generation / "incident_report.json"
```

Upload these correction files to the same existing branch, jyothsna-reliability-module, rather than opening a new PR.

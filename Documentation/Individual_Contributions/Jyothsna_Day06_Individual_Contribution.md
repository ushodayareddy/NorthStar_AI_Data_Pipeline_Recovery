# Individual contribution report — Day 06 NorthStar
**Gunda Jyothsna Sree | Reliability Engineer | 26 December 2026**

## Assigned responsibilities
Implement six deterministic incident rules (Mission B), severity, operational impact and payment reconciliation (Mission D), schema drift evidence and late-record/quality checks, prepare validation evidence, documentation and a personal GitHub contribution. The AI explanation, recovery simulator/verification and dashboard are owned by the other team members.

## Additional implementation on the starter
The NorthStar starter contained basic rule and reconciliation functions embedded in app.py. The additional reliability.py module separates deterministic detection from the interface and recovery code, accepts an input directory, returns ranked structured incident dictionaries, computes metrics from source and scenario files, and exports eight reproducible CSV/JSON reports. It uses Python standard-library CSV, JSON, Counter, date and Decimal. It does not execute recovery operations, call AI, or mutate input data.

## Incident investigation and numerical evidence

| Incident | Observed result | Calculated severity |
|---|---|---|
| INC-01 partial load | 500 source rows; 320 target rows; 180 absent IDs, 10 affected products, missing value 18,000.00. Confirmed against failed load metadata and snapshot. | Critical |
| INC-02 retry | 1,000 rows; 500 distinct order IDs; 500 duplicated keys and 500 extra rows. Identical duplicate payload value 50,000.00. Conflicts are separately identified rather than discarded arbitrarily. | High |
| INC-03 reconciliation | 500 assumed-paid orders; 491 successful payment rows; 490 distinct orders with successful payment; expected 50,000.00; received 49,080.00; net gap 920.00. | High |
| INC-04 drift | quantity missing; qty added, both inferred int64; possible rename requiring confirmation. 500 rows are at risk. | Critical |
| INC-05 late events | Five events from Dec 20 precede Dec 24 watermark; potential missed value 500.00. Backfill must verify missing keys. | Medium |
| INC-06 quality | 15 invalid quantities in 500 rows; 3% versus configured 2%; 1 percentage-point breach. 485 candidate valid rows; hold publication pending approved quarantine. | High |

The rules compute severity from evidence, not incident number. Low/CLEAR is used when no rule triggers. A conflicting duplicate payload is more severe than an identical replay; additive-only drift is Medium, while removing or changing a required field is Critical. Missing evidence is marked NEEDS_INVESTIGATION. The ranking is severity, affected row count, known financial exposure, then incident ID. The scenarios are separate snapshots, so these amounts must not be added as one loss estimate.

## Payment reconciliation
Expected amount is quantity × unit price − absolute discount. The ledger uses exact decimal money arithmetic. All 500 starter orders are assumed paid because they have no paid-status column. The reconciliation includes all successful payment records by order ID, plus orphan references, instead of an inner join that would discard missing payments. Ten missing settlement order IDs (491–500) account for 1,000.00. Order 1 has a 20.00 shortfall, and order 490 has two successful captures with distinct payment IDs (490 and 491), creating a 100.00 overpayment. No repeated payment_id exists in the shared fixture. Thus positive variance is 1,020.00, excess received is 100.00 and net expected-minus-received is 920.00. Twelve distinct orders have reconciliation issues. Neither the numeric difference nor the recovery recommendation authorizes settlement modification.

## Schema, late events and quality
The schema comparison reports missing, added and observed type-changed fields; it labels the quantity-to-qty mapping as a hypothesis. Empty columns are type-unverified. Late event dates are compared strictly to the configured watermark; these are potential misses, not proof that each key is absent from a persistent target. Quality rules check date validity, positive integral quantity, product existence against inventory, and order/customer ID presence. Without a customer master, customer referential validity cannot be independently claimed. Invalid rows are counted once even when multiple rules fail. Quality breach uses actual checked rows and the configured fraction (strictly greater, not greater-or-equal). A technical SUCCESS run may still be held.

## Verification results
The reference development environment executed the module on the unchanged team data: six incidents triggered, no unresolved evidence on the supplied fixture. All 18 independent automated tests passed, covering exact values, changed inputs, no-incident cases, conflicting duplicates, decimal payment variance, orphan/reused payment IDs, schema type changes, watermark boundary, threshold equality, multi-rule failures, missing evidence, report creation and byte-level raw input preservation. Tests operate on temporary copies. See Evidence/Jyothsna/ and reliability_outputs/. The engineer also ran the module on Windows on 26 December 2026: all six incidents triggered as expected, with two Critical, three High and one Medium; zero NEEDS_INVESTIGATION. All 18 tests passed in 3.679 seconds. Detailed execution screenshots for INC-01 through INC-06 and the eight generated CSV/JSON reports are present in Screenshots/Jyothsna/. The included CSV/JSON files and text logs are development reference artifacts; the Windows screenshots independently corroborate the reported controls. No recovery was executed.

## Challenges and solutions
- The initial Windows command could not find reliability.py because the ZIP extracted into nested directories. Entering the inner project directory resolved the path error.
- Baseline payment totals alone hide cancelling discrepancies: computed per-order variances, distinct affected IDs, gross shortfall/excess and signed net variance using Decimal.
- Repeated orders, repeated payment IDs and repeated captures are different: counted each separately.
- A removed and added same-type field may represent a rename, not proof: reported a candidate and required owner confirmation.
- The source includes technically successful jobs with failed quality: computed quality from raw records and configuration, independent of technical status.
- Data missing or inconsistent: explicitly marked needs investigation; no recovery or source modification takes place.

## Handoff and pending evidence
The new analyze(input_dir) API is ready for the AI/recovery and dashboard engineers. Reference report and test logs are included. This is the reliability module, not the complete platform; the starter app.py remains unchanged and team integration and recovery acceptance tests are separate. Nine genuine laptop screenshots are included. GitHub branch/commit/PR URL and final team integration remain pending and must not be reported as complete until confirmed.

# Day 06 — Sourcery review response

Contributor: Gunda Jyothsna Sree | Reliability Engineer
Existing PR: https://github.com/ushodayareddy/NorthStar_AI_Data_Pipeline_Recovery/pull/1

All 14 review findings were inspected directly in PR #1, rather than inferred from the count. The following code corrections are prepared for the same branch. The GitHub update and automatic Sourcery re-review have not yet been verified.

| # | Finding | Correction | Regression tests |
|---|---|---|---|
| 1 | Configuration failures abort analysis | Read/validate configuration within each dependent rule; independent incidents continue. | 19 |
| 2 | Ancillary files suppress independent findings | Isolate run/task/log/quality evidence errors; preserve available computed metrics. | 20, 35 |
| 3 | Contradictory run evidence goes unflagged | Compare partial load run/task statuses and counts; compare recorded individual quality results with recomputed rule counts and PASS/FAIL. Do not conflate technical run success and quality failure. | 21 |
| 4 | Affected record count is zero | Count missing keys plus the union of unexpected/mismatching target rows and correct-key surplus occurrences. | 22 |
| 5 | Reports mix analysis generations | Write exclusively to a unique staging directory and atomically rename it to an immutable run folder. No concurrent run can overwrite another. | 23, 24 |
| 6 | Incidents use different input snapshots | Compare two complete captures, then evaluate every rule from one frozen set of bytes. Reject changed captures. | 25, 26 |
| 7 | Out-of-range values appear compatible | Check signed int64 limits; float64 range and decimal round-trip precision. | 27 |
| 8 | Spreadsheet formulas execute | Neutralize formula-leading text in CSV; retain safe numeric negatives and preserve original evidence in memory. | 28 |
| 9 | Symlinked reports overwrite inputs (Critical) | Reject links and Windows reparse points in report destination paths; exclusively create new files in a private stage. Raw inputs stay intact. | 29, 35 |
| 10 | Unrecognized payments appear missing | Explicit success/failed contract; unrecognized statuses require investigation, provisional totals, no confirmed missing from unknown alone. | 30 |
| 11 | Large amounts lose exact precision | Use exact integer minor units in all monetary calculations, aggregation, formatting and ranking with explicit raw bounds. | 31 |
| 12 | Unverified fields go unreported | Mark investigation even when other schema differences exist. | 32 |
| 13 | Extra columns mimic payload drift | Compare the defined order contract projection only. | 33 |
| 14 | Terminal output can be spoofed | Escape control and format characters in CLI evidence/log fields. | 34 |

## Validation

- Original 18 tests retained, with test 17 using the returned generation path.
- 17 new regression tests. All 35 passed (including the symlink test) in the development reference workspace.
- All original metric keys and values, incident severity, ranking, status, trigger flag and affected-record/financial-impact controls matched the original reference report.
- All 13 input files were byte-identical before and after validation.
- These are reference-environment results, not a representation of a new Windows execution or Sourcery's final approval.

| Incident | Severity | Confirmed baseline control |
|---|---|---|
| INC-01 | Critical | 180 absent source IDs; 18,000.00 missing order value |
| INC-02 | High | 500 repeated IDs, 500 surplus rows; 50,000.00 extra sales value |
| INC-03 | High | Expected 50,000.00; received 49,080.00; net variance 920.00 |
| INC-04 | Critical | Two schema differences; 500 rows at risk |
| INC-05 | Medium | Five late records; 500.00 value potentially at risk |
| INC-06 | High | 15/500 invalid, 3% versus 2% threshold; HOLD_BATCH |

## Integration note

The analyze(input_dir) response API is retained; additional metrics and evidence-error fields are provided. The write_reports() return value points to a unique, atomically published generation directory. Dashboard consumers that read files must use the returned directory, not the historical static CSV/JSON in the output root. Input snapshot detection is not a substitute for producer-side atomic batch publication. On Windows, symlink creation may be unavailable and test 29 may be skipped; the development test passed. No new dependency is required.

## Actual reference test log

```text
test_01_all_six_and_severity (test_reliability.ReliabilityTests.test_01_all_six_and_severity) ... ok
test_02_partial_exact_keys_and_impact (test_reliability.ReliabilityTests.test_02_partial_exact_keys_and_impact) ... ok
test_03_retry_exact_dups_and_financial (test_reliability.ReliabilityTests.test_03_retry_exact_dups_and_financial) ... ok
test_04_payment_exact_totals_and_references (test_reliability.ReliabilityTests.test_04_payment_exact_totals_and_references) ... ok
test_05_schema_rename_candidate (test_reliability.ReliabilityTests.test_05_schema_rename_candidate) ... ok
test_06_late_watermark_boundary (test_reliability.ReliabilityTests.test_06_late_watermark_boundary) ... ok
test_07_quality_union_and_breach (test_reliability.ReliabilityTests.test_07_quality_union_and_breach) ... ok
test_08_threshold_equal_and_change (test_reliability.ReliabilityTests.test_08_threshold_equal_and_change) ... ok
test_09_no_duplicate_after_dedup (test_reliability.ReliabilityTests.test_09_no_duplicate_after_dedup) ... ok
test_10_conflicting_duplicate_not_valued (test_reliability.ReliabilityTests.test_10_conflicting_duplicate_not_valued) ... ok
test_11_partial_recovered_clear (test_reliability.ReliabilityTests.test_11_partial_recovered_clear) ... ok
test_12_type_change_and_add_only (test_reliability.ReliabilityTests.test_12_type_change_and_add_only) ... ok
test_13_payment_exact_cents_and_orphan_and_reused_id (test_reliability.ReliabilityTests.test_13_payment_exact_cents_and_orphan_and_reused_id) ... ok
test_14_payment_balanced_clear (test_reliability.ReliabilityTests.test_14_payment_balanced_clear) ... ok
test_15_missing_evidence_is_not_fabricated (test_reliability.ReliabilityTests.test_15_missing_evidence_is_not_fabricated) ... ok
test_16_metadata_disagreement_flagged (test_reliability.ReliabilityTests.test_16_metadata_disagreement_flagged) ... ok
test_17_raw_unchanged_and_reports (test_reliability.ReliabilityTests.test_17_raw_unchanged_and_reports) ... ok
test_18_schema_valid_clear (test_reliability.ReliabilityTests.test_18_schema_valid_clear) ... ok
test_19_missing_malformed_config_isolated (test_reliability.ReliabilityTests.test_19_missing_malformed_config_isolated) ... ok
test_20_sidecar_failures_preserve_independent_findings (test_reliability.ReliabilityTests.test_20_sidecar_failures_preserve_independent_findings) ... ok
test_21_contradictory_task_and_quality_evidence (test_reliability.ReliabilityTests.test_21_contradictory_task_and_quality_evidence) ... ok
test_22_nonmissing_partial_affected_union (test_reliability.ReliabilityTests.test_22_nonmissing_partial_affected_union) ... ok
test_23_partial_report_write_preserves_prior_generation (test_reliability.ReliabilityTests.test_23_partial_report_write_preserves_prior_generation) ... ok
test_24_concurrent_report_generations (test_reliability.ReliabilityTests.test_24_concurrent_report_generations) ... ok
test_25_frozen_snapshot_between_rules (test_reliability.ReliabilityTests.test_25_frozen_snapshot_between_rules) ... ok
test_26_detect_change_while_capturing (test_reliability.ReliabilityTests.test_26_detect_change_while_capturing) ... ok
test_27_schema_range_and_precision (test_reliability.ReliabilityTests.test_27_schema_range_and_precision) ... ok
test_28_spreadsheet_formula_neutralized (test_reliability.ReliabilityTests.test_28_spreadsheet_formula_neutralized) ... ok
test_29_symlink_protects_raw_input (test_reliability.ReliabilityTests.test_29_symlink_protects_raw_input) ... ok
test_30_unknown_payment_status_not_confirmed_missing (test_reliability.ReliabilityTests.test_30_unknown_payment_status_not_confirmed_missing) ... ok
test_31_large_monetary_values_exact (test_reliability.ReliabilityTests.test_31_large_monetary_values_exact) ... ok
test_32_unknown_schema_type_alongside_drift (test_reliability.ReliabilityTests.test_32_unknown_schema_type_alongside_drift) ... ok
test_33_extra_payload_columns_do_not_mimic_drift (test_reliability.ReliabilityTests.test_33_extra_payload_columns_do_not_mimic_drift) ... ok
test_34_terminal_controls_visible_not_executable (test_reliability.ReliabilityTests.test_34_terminal_controls_visible_not_executable) ... ok
test_35_malformed_sidecar_and_input_path_guard (test_reliability.ReliabilityTests.test_35_malformed_sidecar_and_input_path_guard) ... ok

----------------------------------------------------------------------
Ran 35 tests in 1.734s

OK
```

## Push and verification

Replace the four corrected files in the existing local project next to input/. Run python reliability.py and python -m unittest -v test_reliability. Upload the four files at the root of jyothsna-reliability-module, commit, and check the existing PR #1; do not create another PR. Notify Usha only after confirming the commit and local validation status.

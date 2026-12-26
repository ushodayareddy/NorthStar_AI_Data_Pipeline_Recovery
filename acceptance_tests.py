import pandas as pd
import json
import tempfile
import sys
import shutil

from pathlib import Path
from unittest.mock import patch
from datetime import datetime

import recovery_simulator as simulator
from observability import build_observability_report
from ai_assistant import generate_diagnosis

INPUT = Path("input")
REPORTS = Path("Reports")

REPORTS.mkdir(exist_ok=True)

results = []


# -------------------------------------------------
# TEST EXECUTION FRAMEWORK
# -------------------------------------------------

def check(condition, message):

    if not condition:
        raise AssertionError(message)


def run_test(test_id, name, function):

    try:

        evidence = function()

        status = "PASS"

    except Exception as error:

        status = "FAIL"
        evidence = str(error)

    results.append({
        "Test_ID": test_id,
        "Test_Name": name,
        "Status": status,
        "Evidence": evidence
    })

    print(f"\n{test_id} - {name}")
    print(f"Result: {status}")
    print(f"Evidence: {evidence}")


def read_data(name):

    return pd.read_csv(
        INPUT / f"{name}.csv"
    )


def get_target(action):

    batch = (
        "B26-"
        + simulator.calculate_fingerprint()[:12]
    )

    return pd.read_csv(
        simulator.OUTPUT
        / batch
        / action
        / "target.csv"
    )


# -------------------------------------------------
# T01 - IDEMPOTENT BATCH REPLAY
# -------------------------------------------------

def test_idempotency():

    first = simulator.recover(
        "INC-02",
        "Automated Test",
        True
    )

    initial = get_target("deduplicate")

    second = simulator.recover(
        "INC-02",
        "Automated Test",
        True
    )

    repeated = get_target("deduplicate")

    check(
        first["status"] == "RESOLVED",
        "Initial deduplication failed"
    )

    check(
        second["status"].startswith("SKIPPED"),
        "Repeated batch was not skipped"
    )

    check(
        repeated["order_id"].duplicated().sum() == 0,
        "Duplicate orders detected"
    )

    pd.testing.assert_frame_equal(
        initial,
        repeated
    )

    check(
        len(repeated) == 500,
        "Unexpected final row count"
    )

    return "1000 to 500 rows, repeat retained 500 unique orders"


# -------------------------------------------------
# T02 - PARTIAL LOAD RECOVERY
# -------------------------------------------------

def test_partial_load():

    result = simulator.recover(
        "INC-01",
        "Automated Test",
        True
    )

    check(
        result["before"]["rows"] == 320,
        "Incorrect partial load count"
    )

    check(
        result["before"]["missing"] == 180,
        "Incorrect missing record calculation"
    )

    check(
        result["after"]["rows"] == 500,
        "Recovery count mismatch"
    )

    check(
        result["after"]["missing"] == 0,
        "Missing records remain"
    )

    check(
        result["status"] == "RESOLVED",
        "Recovery failed"
    )

    return "320 to 500 rows, 180 missing orders recovered"


# -------------------------------------------------
# T03 - SCHEMA DRIFT DETECTION
# -------------------------------------------------

def test_schema_drift():

    with open(INPUT / "schema.json") as file:

        contract = json.load(file)

    incoming = read_data("drift")

    actual = incoming.dtypes.astype(str).to_dict()

    missing = set(contract) - set(actual)

    added = set(actual) - set(contract)

    changed = {
        column: (contract[column], actual[column])
        for column in set(contract) & set(actual)
        if contract[column] != actual[column]
    }

    check(
        "quantity" in missing,
        "Missing quantity column not identified"
    )

    check(
        "qty" in added,
        "New qty column not identified"
    )

    return (
        f"Missing: {sorted(missing)}, "
        f"Added: {sorted(added)}, "
        f"Type changes: {changed}"
    )


# -------------------------------------------------
# T04 - PAYMENT RECONCILIATION
# -------------------------------------------------

def test_payment_reconciliation():

    orders = read_data("orders_batch")
    payments = read_data("payments_batch")

    expected = (
        orders["quantity"]
        * orders["unit_price"]
        - orders["discount"]
    )

    expected.index = orders["order_id"]

    successful = payments[
        payments["payment_status"].str.lower()
        == "success"
    ]

    received = successful.groupby(
        "order_id"
    )["amount"].sum()

    counts = successful.groupby(
        "order_id"
    ).size()

    ledger = pd.concat([
        expected.rename("expected"),
        received.rename("received"),
        counts.rename("payment_count")
    ], axis=1).fillna(0)

    ledger["variance"] = (
        ledger["expected"]
        - ledger["received"]
    )

    variance = ledger["variance"].sum()

    missing = int(
        (ledger["payment_count"] == 0).sum()
    )

    repeated = int(
        (ledger["payment_count"] > 1).sum()
    )

    mismatched = int((
        (ledger["payment_count"] == 1)
        & (ledger["variance"] != 0)
    ).sum())

    check(variance == 920, "Incorrect variance")
    check(missing == 10, "Incorrect missing payments")
    check(repeated == 1, "Incorrect duplicate references")
    check(mismatched == 1, "Incorrect amount mismatch")

    ledger.to_csv(
        REPORTS / "Payment_Test_Evidence.csv"
    )

    return (
        f"Variance INR {variance:.2f}, "
        f"missing {missing}, repeated {repeated}, "
        f"amount mismatch {mismatched}"
    )


# -------------------------------------------------
# T05 - WATERMARK AND BACKFILL
# -------------------------------------------------

def test_watermark():

    result = simulator.recover(
        "INC-05",
        "Automated Test",
        True
    )

    check(
        result["before"]["rows"] == 495,
        "Incorrect initial record count"
    )

    check(
        set(result["late_ids"]) == {1, 2, 3, 4, 5},
        "Late record identification failed"
    )

    check(
        result["after"]["rows"] == 500,
        "Backfill failed"
    )

    check(
        result["after"]["duplicates"] == 0,
        "Backfill introduced duplicates"
    )

    return (
        f"Watermark {result['watermark']}, "
        f"late IDs {result['late_ids']}, "
        "495 to 500 records"
    )


# -------------------------------------------------
# T06 - POST RECOVERY VERIFICATION
# -------------------------------------------------

def test_post_recovery():

    source = read_data("orders_batch")

    verified = []

    for action in [
        "restart",
        "deduplicate",
        "backfill"
    ]:

        recovered = get_target(action)

        simulator.verify_recovery(
            recovered,
            source
        )

        check(
            len(recovered) == len(source),
            f"Row mismatch for {action}"
        )

        check(
            recovered["order_id"].is_unique,
            f"Duplicate IDs in {action}"
        )

        verified.append(action)

    return (
        f"{len(verified)} recovered datasets "
        "match the complete original source"
    )


# -------------------------------------------------
# T07 - OFFLINE FALLBACK AND DASHBOARD
# -------------------------------------------------

def test_offline_fallback():

    from streamlit.testing.v1 import AppTest

    with patch.dict(
        "os.environ",
        {
            "OPENAI_API_KEY": "",
            "GEMINI_API_KEY": ""
        }
    ):

        report = build_observability_report()

        check(
            len(report) == 6,
            "Observability failed"
        )

        check(
            int(report["count_difference"].iloc[0])
            == 180,
            "Deterministic metrics unavailable"
        )

        logs = read_data("pipeline_logs")

        data = report.merge(
            logs[["run_id", "stage", "message"]],
            on="run_id",
            how="left"
        )

        diagnoses = [
            generate_diagnosis(row)
            for _, row in data.iterrows()
        ]

        check(
            len(diagnoses) == 6,
            "Offline diagnoses unavailable"
        )

        check(
            all(
                "OFFLINE" in d["mode"]
                for d in diagnoses
            ),
            "Offline mode missing"
        )

        app = AppTest.from_file(
            "dashboard.py",
            default_timeout=30
        )

        app.run()

        check(
            len(app.exception) == 0,
            f"Dashboard error: {app.exception}"
        )

        check(
            len(app.metric) >= 8,
            "Dashboard KPI cards missing"
        )

        check(
            any(
                m.label == "Detected Incidents"
                and str(m.value) == "6"
                for m in app.metric
            ),
            "Incident metric mismatch"
        )

    return (
        "Offline diagnoses, deterministic metrics "
        "and dashboard overview available"
    )


# -------------------------------------------------
# T08 - HUMAN APPROVAL ENFORCEMENT
# -------------------------------------------------

def test_approval_gate():

    original_output = simulator.OUTPUT

    try:

        with tempfile.TemporaryDirectory() as temp:

            simulator.OUTPUT = Path(temp)

            result = simulator.recover(
                "INC-01",
                "Automated Test",
                False
            )

            check(
                result["status"] == "BLOCKED",
                "Unapproved recovery was allowed"
            )

            targets = list(
                simulator.OUTPUT.rglob("target.csv")
            )

            check(
                len(targets) == 0,
                "Recovery target created without approval"
            )

            audit_file = (
                simulator.OUTPUT / "audit.jsonl"
            )

            check(
                audit_file.exists(),
                "Blocked action missing from audit"
            )

            event = json.loads(
                audit_file.read_text().strip()
            )

            check(
                event["status"] == "BLOCKED",
                "Incorrect audit status"
            )

    finally:

        simulator.OUTPUT = original_output

    return (
        "Unapproved recovery blocked, "
        "no target created, audit recorded"
    )


# -------------------------------------------------
# MAIN TEST EXECUTION
# -------------------------------------------------

def main():

    print("=" * 70)
    print("NORTHSTAR - MANDATORY ACCEPTANCE TESTS")
    print("=" * 70)

    print("Execution Time:", datetime.now())
    print("Testing Mode: Isolated Recovery Environment")

    original_output = simulator.OUTPUT
    original_hash = simulator.calculate_fingerprint()

    try:

        with tempfile.TemporaryDirectory() as temp:

            simulator.OUTPUT = Path(temp)

            run_test(
                "T01",
                "Idempotent Batch Replay",
                test_idempotency
            )

            run_test(
                "T02",
                "Partial Load Recovery",
                test_partial_load
            )

            run_test(
                "T03",
                "Schema Drift Detection",
                test_schema_drift
            )

            run_test(
                "T04",
                "Payment Reconciliation",
                test_payment_reconciliation
            )

            run_test(
                "T05",
                "Watermark and Backfill",
                test_watermark
            )

            run_test(
                "T06",
                "Post Recovery Verification",
                test_post_recovery
            )

            run_test(
                "T07",
                "Offline Fallback and Dashboard",
                test_offline_fallback
            )

            run_test(
                "T08",
                "Human Approval Enforcement",
                test_approval_gate
            )

    finally:

        simulator.OUTPUT = original_output

    report = pd.DataFrame(results)

    report.to_csv(
        REPORTS / "Acceptance_Test_Report.csv",
        index=False
    )

    passed = int(
        (report["Status"] == "PASS").sum()
    )

    failed = int(
        (report["Status"] == "FAIL").sum()
    )

    unchanged = (
        simulator.calculate_fingerprint()
        == original_hash
    )

    print("\n" + "=" * 70)
    print("FINAL ACCEPTANCE TEST SUMMARY")
    print("=" * 70)

    print(
        report[
            ["Test_ID", "Test_Name", "Status"]
        ].to_string(index=False)
    )

    print("\nTotal Tests:", len(report))
    print("Passed:", passed)
    print("Failed:", failed)

    print(
        "Success Rate:",
        f"{passed / len(report) * 100:.2f}%"
    )

    print("Original Input Files Unchanged:", unchanged)

    print(
        "Report: Reports/Acceptance_Test_Report.csv"
    )

    if failed == 0 and unchanged:

        print("\nALL 8 ACCEPTANCE TESTS PASSED")

    else:

        print("\nREVIEW REQUIRED")
        sys.exit(1)

    print("=" * 70)


if __name__ == "__main__":
    main()
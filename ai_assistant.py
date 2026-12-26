import pandas as pd
import json
from pathlib import Path

OUTPUT = Path("outputs")
OUTPUT.mkdir(exist_ok=True)

MODE = "OFFLINE FALLBACK DEMO"

RULES = {
    "load": {
        "summary": "Partial pipeline load",
        "cause": "Possible interruption during target loading",
        "action": "Verify target records and replay missing orders",
        "risk": "Duplicate records during unrestricted restart",
        "check": "Compare source and target order IDs"
    },
    "payments": {
        "summary": "Payment reconciliation mismatch",
        "cause": "Possible missing or duplicate payment references",
        "action": "Reconcile successful payments against orders",
        "risk": "Incorrect revenue reporting",
        "check": "Compare payment references and transaction amounts"
    },
    "ingest": {
        "summary": "Schema drift detected",
        "cause": "Possible source column name or type change",
        "action": "Validate incoming schema against the contract",
        "risk": "Incorrect field mapping and data loss",
        "check": "Compare incoming columns with schema.json"
    },
    "increment": {
        "summary": "Late-arriving records",
        "cause": "Possible records arriving before the watermark",
        "action": "Prepare a controlled incremental backfill",
        "risk": "Overlapping records during backfill",
        "check": "Compare event dates with the saved watermark"
    },
    "quality": {
        "summary": "Data quality threshold breach",
        "cause": "Possible invalid source records",
        "action": "Inspect failed records and prepare quarantine",
        "risk": "Incorrect inventory and business metrics",
        "check": "Validate quantity, dates and foreign keys"
    }
}


def generate_diagnosis(row):

    stage = row["stage"]
    difference = int(row["count_difference"])

    if stage == "load" and difference < 0:

        rule = {
            "summary": "Possible duplicate batch after retry",
            "cause": "A previously loaded batch may have been retried",
            "action": "Check duplicate keys before deduplication",
            "risk": "Inflated sales and order counts",
            "check": "Identify repeated order IDs in retry.csv"
        }

    else:
        rule = RULES.get(stage)

    if rule is None or pd.isna(row["message"]):

        return {
            "incident_id": f"INC-{int(row['run_id']):02d}",
            "summary": "Needs investigation",
            "likely_cause": "Insufficient evidence",
            "evidence_refs": [],
            "confidence": "Low",
            "recommended_actions": ["Collect additional logs"],
            "risks": ["Incorrect diagnosis"],
            "next_checks": ["Review pipeline metadata"],
            "mode": MODE
        }

    evidence = [
        f"Run ID: {row['run_id']}",
        f"Stage: {stage}",
        f"Status: {row['status']}",
        f"Source records: {row['source_count']}",
        f"Loaded records: {row['loaded_count']}",
        f"Count difference: {difference}",
        f"Failed quality records: {row['failed_checks']}",
        f"Log evidence: {row['message']}"
    ]

    diagnosis = {
        "incident_id": f"INC-{int(row['run_id']):02d}",
        "summary": rule["summary"],
        "likely_cause": rule["cause"],
        "evidence_refs": evidence,
        "confidence": "Medium",
        "recommended_actions": [rule["action"]],
        "risks": [rule["risk"]],
        "next_checks": [rule["check"]],
        "approval_required": True,
        "mode": MODE
    }

    return diagnosis


def validate_diagnosis(result):

    required_fields = [
        "incident_id",
        "summary",
        "likely_cause",
        "evidence_refs",
        "confidence",
        "recommended_actions",
        "risks",
        "next_checks"
    ]

    if not all(field in result for field in required_fields):
        return False

    if result["confidence"] not in ["Low", "Medium", "High"]:
        return False

    return all(
        isinstance(result[field], list)
        for field in [
            "evidence_refs",
            "recommended_actions",
            "risks",
            "next_checks"
        ]
    )


def run_assistant():

    report = pd.read_csv(
        OUTPUT / "pipeline_observability.csv"
    )

    logs = pd.read_csv("input/pipeline_logs.csv")

    data = report.merge(
        logs[["run_id", "stage", "message"]],
        on="run_id",
        how="left"
    )

    results = []

    for _, row in data.iterrows():

        if row["health"] == "HEALTHY":
            continue

        diagnosis = generate_diagnosis(row)

        if validate_diagnosis(diagnosis):
            results.append(diagnosis)
        else:
            raise ValueError("Invalid diagnosis structure")

    with open(
        OUTPUT / "ai_diagnosis.json",
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(results, file, indent=4)

    return results


if __name__ == "__main__":

    results = run_assistant()

    print("=" * 65)
    print("NORTHSTAR - AI ROOT CAUSE ASSISTANT")
    print("=" * 65)

    print("Operating Mode:", MODE)
    print("Automatic Recovery: DISABLED")
    print("Human Approval: REQUIRED")

    for result in results:

        print("\n" + "-" * 65)
        print("Incident:", result["incident_id"])
        print("Summary:", result["summary"])
        print("Hypothesis:", result["likely_cause"])
        print("Confidence:", result["confidence"])
        print("Action:", result["recommended_actions"][0])
        print("Risk:", result["risks"][0])
        print("Next Check:", result["next_checks"][0])
        print("Evidence Count:", len(result["evidence_refs"]))

    print("\n" + "=" * 65)
    print("Total Diagnoses:", len(results))
    print("Structured Output Validation: PASSED")
    print("Report: outputs/ai_diagnosis.json")
    print("=" * 65)
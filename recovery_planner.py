import json
from pathlib import Path

OUTPUT = Path("outputs")
OUTPUT.mkdir(exist_ok=True)

PLANS = {
    "INC-01": {
        "purpose": "Recover missing orders from partial load",
        "precondition": "Source batch and partial target available",
        "check": "Identify missing order IDs",
        "action": "Replay missing orders into temporary staging",
        "expected": "All source orders present exactly once",
        "risk": "Duplicate orders during replay",
        "rollback": "Discard recovered staging table"
    },

    "INC-02": {
        "purpose": "Remove duplicate business records",
        "precondition": "Order ID confirmed as business key",
        "check": "Detect duplicate IDs and conflicting values",
        "action": "Deduplicate identical records in staging",
        "expected": "One valid record per order ID",
        "risk": "Removal of legitimate conflicting records",
        "rollback": "Discard deduplicated staging output"
    },

    "INC-03": {
        "purpose": "Restore payment reconciliation accuracy",
        "precondition": "Order and payment datasets available",
        "check": "Identify missing, duplicate and mismatched payments",
        "action": "Isolate disputed references for finance review",
        "expected": "All payment discrepancies accounted for",
        "risk": "Incorrect financial adjustments",
        "rollback": "Discard temporary reconciliation changes"
    },

    "INC-04": {
        "purpose": "Handle incoming schema changes",
        "precondition": "Approved schema contract available",
        "check": "Compare incoming columns and data types",
        "action": "Apply approved column mapping in staging",
        "expected": "Staging schema matches approved contract",
        "risk": "Incorrect column mapping",
        "rollback": "Restore previous mapping and discard staging"
    },

    "INC-05": {
        "purpose": "Recover late-arriving records",
        "precondition": "Last successful watermark available",
        "check": "Identify records older than watermark",
        "action": "Backfill missing historical records into staging",
        "expected": "Late records recovered without duplicates",
        "risk": "Overlapping processing windows",
        "rollback": "Discard backfill output and retain watermark"
    },

    "INC-06": {
        "purpose": "Prevent invalid records from reaching reports",
        "precondition": "Quality rules and thresholds available",
        "check": "Identify records violating quality rules",
        "action": "Separate invalid records into quarantine staging",
        "expected": "Validated output meets quality threshold",
        "risk": "Valid business records incorrectly quarantined",
        "rollback": "Discard quarantine output and review rules"
    }
}


def create_plan(incident):

    incident_id = incident["incident_id"]
    config = PLANS[incident_id]

    steps = [
        {
            "step": 1,
            "action": config["check"],
            "purpose": "Confirm the incident and affected records",
            "precondition": config["precondition"],
            "expected_result": "Affected records identified",
            "risk": "Incomplete source evidence",
            "rollback": "Stop and request additional evidence",
            "approval_required": False,
            "type": "READ_ONLY"
        },

        {
            "step": 2,
            "action": config["action"],
            "purpose": config["purpose"],
            "precondition": "Evidence verified and approval recorded",
            "expected_result": config["expected"],
            "risk": config["risk"],
            "rollback": config["rollback"],
            "approval_required": True,
            "type": "CONTROLLED_RECOVERY"
        },

        {
            "step": 3,
            "action": "Rerun validation and compare before and after",
            "purpose": "Verify recovery effectiveness",
            "precondition": "Recovery staging output available",
            "expected_result": config["expected"],
            "risk": "Unresolved discrepancies",
            "rollback": config["rollback"],
            "approval_required": False,
            "type": "READ_ONLY"
        }
    ]

    return {
        "incident_id": incident_id,
        "incident_summary": incident["summary"],
        "recovery_purpose": config["purpose"],
        "status": "AWAITING APPROVAL",
        "automatic_execution": False,
        "source_modification": False,
        "steps": steps
    }


def generate_recovery_plans():

    with open(
        OUTPUT / "ai_diagnosis.json",
        encoding="utf-8"
    ) as file:
        incidents = json.load(file)

    plans = []

    for incident in incidents:

        if (
            incident["incident_id"] not in PLANS
            or not incident.get("evidence_refs")
        ):
            print(
                "Needs investigation:",
                incident.get("incident_id")
            )
            continue

        plans.append(create_plan(incident))

    with open(
        OUTPUT / "recovery_plans.json",
        "w",
        encoding="utf-8"
    ) as file:
        json.dump(plans, file, indent=4)

    return plans


if __name__ == "__main__":

    plans = generate_recovery_plans()

    print("=" * 65)
    print("NORTHSTAR - RECOVERY RECOMMENDATION PLANNER")
    print("=" * 65)

    print("Automatic Execution: DISABLED")
    print("Source Modification: DISABLED")
    print("Human Approval: REQUIRED")

    for plan in plans:

        print("\n" + "-" * 65)
        print("Incident:", plan["incident_id"])
        print("Purpose:", plan["recovery_purpose"])
        print("Status:", plan["status"])

        for step in plan["steps"]:

            print(
                f"Step {step['step']}: {step['action']}"
            )

            print(
                "  Approval Required:",
                step["approval_required"]
            )

        print("Risk:", plan["steps"][1]["risk"])
        print("Rollback:", plan["steps"][1]["rollback"])

    total_steps = sum(
        len(plan["steps"]) for plan in plans
    )

    approval_steps = sum(
        step["approval_required"]
        for plan in plans
        for step in plan["steps"]
    )

    print("\n" + "=" * 65)
    print("RECOVERY PLANNING SUMMARY")
    print("=" * 65)

    print("Total Recovery Plans:", len(plans))
    print("Total Recovery Steps:", total_steps)
    print("Approval Required Steps:", approval_steps)
    print("Read Only Steps:", total_steps - approval_steps)
    print("Actions Executed: 0")
    print("Original Data Modified: NO")

    print("\nReport: outputs/recovery_plans.json")
    print("=" * 65)
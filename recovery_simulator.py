import pandas as pd
import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone

INPUT = Path("input")
OUTPUT = Path("outputs/mission_f")

OUTPUT.mkdir(parents=True, exist_ok=True)

KEY = "order_id"

ACTIONS = {
    "INC-01": "restart",
    "INC-02": "deduplicate",
    "INC-05": "backfill"
}


# Verify original source file integrity
def calculate_fingerprint():

    fingerprint = hashlib.sha256()

    for file in sorted(INPUT.glob("*")):
        if file.is_file():
            fingerprint.update(file.name.encode())
            fingerprint.update(
                hashlib.sha256(file.read_bytes()).digest()
            )

    return fingerprint.hexdigest()


# Read CSV datasets
def read_data(name):

    return pd.read_csv(INPUT / f"{name}.csv")


# Calculate recovery metrics
def calculate_metrics(data, source):

    return {
        "rows": len(data),
        "missing": len(
            set(source[KEY]) - set(data[KEY])
        ),
        "duplicates": int(
            data[KEY].duplicated().sum()
        )
    }


# Verify complete recovered dataset
def verify_recovery(data, source):

    recovered = data.sort_values(
        KEY
    ).reset_index(drop=True)

    original = source.sort_values(
        KEY
    ).reset_index(drop=True)

    pd.testing.assert_frame_equal(
        recovered,
        original,
        check_exact=True
    )


# Maintain approval and execution history
def save_audit(record):

    with open(
        OUTPUT / "audit.jsonl",
        "a",
        encoding="utf-8"
    ) as file:

        file.write(json.dumps(record) + "\n")

    return record


# Execute controlled recovery
def recover(incident, approver, approved):

    action = ACTIONS[incident]

    with open(
        INPUT / "pipeline_config.json"
    ) as file:

        config = json.load(file)

    if action not in config["allowed"]:
        raise PermissionError(
            "Recovery action not permitted"
        )

    fingerprint = calculate_fingerprint()

    batch_id = "B26-" + fingerprint[:12]

    folder = OUTPUT / batch_id / action

    target = folder / "target.csv"
    registry = folder / "registry.json"

    record = {
        "batch": batch_id,
        "incident": incident,
        "action": action,
        "approver": approver.strip(),
        "timestamp": datetime.now(
            timezone.utc
        ).isoformat(),
        "input_sha256": fingerprint
    }

    # A5 - Human approval gate
    if approved is not True or not approver.strip():

        record["status"] = "BLOCKED"

        return save_audit(record)

    source = read_data("orders_batch")

    if (
        source[KEY].isna().any()
        or source[KEY].duplicated().any()
    ):
        raise ValueError(
            "Invalid source business keys"
        )

    # A1 - Idempotent batch processing
    if registry.exists():

        saved = json.loads(
            registry.read_text()
        )

        if saved["input_sha256"] != fingerprint:
            raise ValueError("Registry mismatch")

        existing = pd.read_csv(target)

        verify_recovery(existing, source)

        record["before"] = calculate_metrics(
            existing, source
        )

        record["after"] = calculate_metrics(
            existing, source
        )

        record["status"] = (
            "SKIPPED - already verified"
        )

        return save_audit(record)

    # INC-01 - Partial load recovery
    if action == "restart":

        current = read_data("partial")

        candidates = source

    # INC-02 - Duplicate recovery
    elif action == "deduplicate":

        current = read_data("retry")

    # INC-05 - Watermark and backfill
    elif action == "backfill":

        watermark = pd.Timestamp(
            config["watermark"]
        )

        order_dates = pd.to_datetime(
            source["order_date"]
        )

        late_records = order_dates < watermark

        current = source.loc[
            ~late_records
        ].copy()

        candidates = source.loc[
            late_records
        ].copy()

        record["watermark"] = str(watermark)

        record["late_ids"] = (
            candidates[KEY].tolist()
        )

    record["before"] = calculate_metrics(
        current, source
    )

    # Perform recovery in memory
    if action == "deduplicate":

        result = current.drop_duplicates()

        if result[KEY].duplicated().any():

            record["status"] = (
                "BLOCKED - conflicting order values"
            )

            return save_audit(record)

    else:

        missing = candidates.loc[
            ~candidates[KEY].isin(current[KEY])
        ]

        result = pd.concat(
            [current, missing],
            ignore_index=True
        )

    record["after"] = calculate_metrics(
        result, source
    )

    # Post-recovery verification
    try:

        verify_recovery(result, source)

        if calculate_fingerprint() != fingerprint:

            raise ValueError(
                "Original input files changed"
            )

        folder.mkdir(
            parents=True,
            exist_ok=True
        )

        staged = folder / "pending.csv"

        result.to_csv(
            staged,
            index=False
        )

        verify_recovery(
            pd.read_csv(staged),
            source
        )

        staged.replace(target)

    except (AssertionError, ValueError, OSError):

        record["status"] = "UNRESOLVED"

        save_audit(record)

        raise

    record["status"] = "RESOLVED"

    save_audit(record)

    registry.write_text(
        json.dumps(record, indent=4)
    )

    return record


# Main execution
def main():

    with open(
        "outputs/recovery_plans.json",
        encoding="utf-8"
    ) as file:

        plans = json.load(file)

    original = calculate_fingerprint()

    print("=" * 65)
    print("NORTHSTAR - CONTROLLED RECOVERY SIMULATOR")
    print("=" * 65)

    print("Human Approval: ENABLED")
    print("Idempotency: ENABLED")
    print("Audit Trail: ENABLED")
    print("Source Protection: ENABLED")

    approver = input(
        "\nEnter Approver Name: "
    ).strip()

    if not approver:
        raise SystemExit(
            "Approver name is required"
        )

    for incident, action in ACTIONS.items():

        matches = [
            plan for plan in plans
            if plan["incident_id"] == incident
        ]

        if (
            len(matches) != 1
            or matches[0]["steps"][1][
                "approval_required"
            ] is not True
        ):
            raise ValueError(
                "Invalid recovery plan"
            )

        step = matches[0]["steps"][1]

        print("\n" + "-" * 65)
        print("Incident:", incident)
        print("Recovery Action:", action)
        print("Description:", step["action"])
        print("Risk:", step["risk"])
        print("Rollback:", step["rollback"])

        print("\nType APPROVE to continue.")
        print("Press Enter to reject.")

        decision = input(
            "Your Decision: "
        ).strip()

        result = recover(
            incident,
            approver,
            decision == "APPROVE"
        )

        print("\nRecovery Status:", result["status"])

        if "before" in result:
            print("Before Recovery:", result["before"])

        if "after" in result:
            print("After Recovery:", result["after"])

        if "watermark" in result:
            print("Watermark:", result["watermark"])

        if "late_ids" in result:
            print("Late Record IDs:", result["late_ids"])

    if calculate_fingerprint() != original:

        raise RuntimeError(
            "Original source files modified"
        )

    print("\n" + "=" * 65)
    print("RECOVERY EXECUTION COMPLETED")
    print("Original Source Files: UNCHANGED")
    print("Audit Report: outputs/mission_f/audit.jsonl")
    print("=" * 65)


if __name__ == "__main__":
    main()
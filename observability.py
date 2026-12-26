import pandas as pd
from pathlib import Path

INPUT = Path("input")
OUTPUT = Path("outputs")
OUTPUT.mkdir(exist_ok=True)


def build_observability_report():

    runs = pd.read_csv(INPUT / "pipeline_runs.csv")
    tasks = pd.read_csv(INPUT / "pipeline_tasks.csv")
    logs = pd.read_csv(INPUT / "pipeline_logs.csv")
    quality = pd.read_csv(INPUT / "data_quality_results.csv")

    # Calculate execution duration
    runs["start_time"] = pd.to_datetime(runs["start_time"])
    runs["end_time"] = pd.to_datetime(runs["end_time"])

    runs["duration_minutes"] = (
        runs["end_time"] - runs["start_time"]
    ).dt.total_seconds() / 60

    # Identify failed and incomplete tasks
    tasks["failed_stage"] = tasks["task_name"].where(
        tasks["task_status"] == "FAILED", ""
    )

    task_summary = tasks.groupby("run_id").agg(
        rows_read=("rows_read", "sum"),
        rows_written=("rows_written", "sum"),
        failed_stage=(
            "failed_stage",
            lambda x: ", ".join(v for v in x if v)
        )
    ).reset_index()

    # Consolidate pipeline logs
    log_summary = logs.groupby("run_id").agg(
        log_messages=("message", lambda x: " | ".join(x)),
        error_count=("severity", lambda x: (x == "ERROR").sum())
    ).reset_index()

    # Consolidate quality checks
    quality_summary = quality.groupby("run_id").agg(
        failed_checks=("failed_count", "sum")
    ).reset_index()

    # Consolidated pipeline view
    report = runs.merge(task_summary, on="run_id", how="left")
    report = report.merge(log_summary, on="run_id", how="left")
    report = report.merge(quality_summary, on="run_id", how="left")

    # Calculate loading differences
    report["count_difference"] = (
        report["source_count"] - report["loaded_count"]
    )

    report["count_status"] = report["count_difference"].apply(
        lambda x: "MATCHED" if x == 0
        else "SHORT LOAD" if x > 0
        else "EXCESS LOAD"
    )

    # Detect unhealthy pipelines
    report["health"] = "HEALTHY"

    report.loc[
        (report["status"] != "SUCCESS")
        | (report["count_difference"] != 0)
        | (report["failed_checks"].fillna(0) > 0)
        | (report["error_count"].fillna(0) > 0),
        "health"
    ] = "ATTENTION REQUIRED"

    return report


if __name__ == "__main__":

    report = build_observability_report()

    report.to_csv(
        OUTPUT / "pipeline_observability.csv",
        index=False
    )

    print("=" * 75)
    print("NORTHSTAR - PIPELINE OBSERVABILITY ENGINE")
    print("=" * 75)

    print("\nPIPELINE EXECUTION SUMMARY\n")

    print(report[[
        "run_id",
        "status",
        "duration_minutes",
        "source_count",
        "loaded_count",
        "count_difference"
    ]].to_string(index=False))

    print("\nPIPELINE HEALTH ANALYSIS\n")

    print(report[[
        "run_id",
        "count_status",
        "failed_stage",
        "failed_checks",
        "health"
    ]].to_string(index=False))

    print("\nOVERALL SUMMARY")
    print("-" * 50)

    print("Total Pipeline Runs:", len(report))
    print("Failed Runs:", (report["status"] == "FAILED").sum())
    print("Warning Runs:", (report["status"] == "WARNING").sum())
    print("Successful Runs:", (report["status"] == "SUCCESS").sum())

    print(
        "Runs Requiring Attention:",
        (report["health"] == "ATTENTION REQUIRED").sum()
    )

    print("\nReport saved successfully.")
    print("outputs/pipeline_observability.csv")
    print("=" * 75)
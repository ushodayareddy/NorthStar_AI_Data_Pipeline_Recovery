# NorthStar | Pipeline recovery and reliability

Day 06 · NorthStar Retail Analytics · 26 December 2026

The dashboard ranks six incidents in synthetic retail data, explains the evidence and lets an operator simulate three recoveries in a separate staging area. It runs locally with Python, pandas, Plotly and Streamlit. The root-cause assistant uses labelled offline rules. No API key is required.

![Input, analysis, decision and recovery flow](Documentation/NorthStar_Architecture.png)

## Run from the repository root

The team used Python 3.14.7 on macOS. The following commands use a macOS or Linux shell.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python observability.py
python ai_assistant.py
python recovery_planner.py
python reliability.py
python -m streamlit run dashboard.py
```

Open the local URL printed by Streamlit. Use the supplied input directory. Running generate.py overwrites the synthetic fixtures. Regenerate the observability, diagnosis and plan files in the order above after any input change. The dashboard calls reliability.analyze directly. The CLI also creates a separate run directory under reliability_outputs.

## Interpret the dashboard

The original six runs contain two failures, three warnings and one technical success. The last run still fails the quality threshold. Rank uses severity, affected count, known absolute exposure and incident ID, in that order. Incident exposure values describe independent scenarios and cannot be summed.

| Rank | Incident | Evidence | Disposition |
|---|---|---|---|
|1|INC-04 Critical|quantity removed, qty added, 500 rows at risk|Confirm mapping and units|
|2|INC-01 Critical|180 orders missing, INR 18,000 exposed|Replay missing IDs in staging|
|3|INC-02 High|500 excess rows, INR 50,000 duplicated|Remove identical duplicates only|
|4|INC-06 High|15 invalid rows out of 500, above 2%|Hold publication|
|5|INC-03 High|12 affected orders, INR 920 net gap|Finance review|
|6|INC-05 Medium|Five events before 2026-12-24, INR 500 exposed|Backfill absent IDs|

## Demonstrate recovery

In Recovery Simulator, select INC-01, INC-02 or INC-05. Review the risk and rollback, enter your name and leave approval unchecked to demonstrate a blocked action. Approve explicitly to run a simulation. Each action writes an audit event. Verified targets and registries live under outputs/mission_f by batch and action. A rerun validates the existing target and skips duplicate work.

A checkout may contain previous recovery evidence. For a fresh demonstration, use a separate disposable copy and move its outputs/mission_f directory outside that copy before launching. Preserve the original evidence. Discard the disposable copy to roll back the demo.

## Verify

```bash
mkdir -p "$HOME/NorthStar_Test_Temp"
TMPDIR="$HOME/NorthStar_Test_Temp" python -m unittest -v test_reliability
TMPDIR="$HOME/NorthStar_Test_Temp" python acceptance_tests.py
```

The integrated run passed 35 reliability tests and eight acceptance checks. The acceptance suite uses temporary recovery targets and refreshes CSV reports. See [testing evidence](Reports/Day06_Testing_Report.pdf), [project report](Reports/Day06_Project_Report.pdf), [engineering notes](Documentation/Challenges_and_Solutions.md) and [team contributions](Documentation/Individual_Contributions/).

## Limits

The demo uses local CSV and JSON files. Approver names are self-entered. Recovery is confined to staging. A resolved staging copy can coexist with an open source incident. Schema mapping, disputed payments and quality decisions require manual review. The fallback produces hypotheses only. No live model, production writes or authenticated approval service are included.

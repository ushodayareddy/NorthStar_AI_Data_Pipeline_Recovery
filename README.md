# NorthStar • Day 06
From this folder on macOS with Python 3.11 or later
```
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python test_demo.py
python app.py
```
Open http://127.0.0.1:8501 and stop with Control C. preview.html is read-only.
Inputs are included. generate.py recreates the synthetic fixtures and overwrites input files, so run it only in a fresh copy.

## Workflow
```mermaid
flowchart TD
 A[Run logs and tasks] --> C[Run evidence]
 B[Batch snapshots and schema] --> D[Python checks and ledger]
 C --> E[Ranked console and offline explanations]
 D --> E
 E --> F{Approved?}
 F -->|Yes| G[Separate staging copy]
 F -->|No| H[No change]
 G --> I[Compare all rows with trusted source]
 I --> J[Audit registry and console]
```
Six independent scenarios share one synthetic batch B26. All 500 orders are assumed paid. Discount is an absolute amount. Received payments include repeated captures. The ledger shows 1000 missing plus 20 short minus 100 repeated. The 15 negative quantities breach the 2% limit so hold the batch. A missing required column or partial failed load is Critical, repeated orders, settlement differences and quality breaches are High, late events Medium. Rank by severity then trigger count. Counts use different units across rules.

## Demonstration
Show input and run evidence, expand the ledger, describe the schema hypothesis and quality hold. Try a restart without approval. Approve restart and deduplication separately, then backfill. Inspect recovery folders and tests.txt. A1 uses one registry per action for fixed B26. A3 adds only the five older records. A5 records approval and before/after metrics. Tests use temporary copies with simulated approvals. Keep the audit directory and use a fresh extraction for another demo.

## Limits and handoff
Single local demo, fixed filenames and schema, one task and log per run. Use the bundled data only. Registry assumes immutable B26. No authentication, live AI, production writes or automatic publishing. Explanations use scenario templates. Original incident cards remain visible after staging. Schema mapping, finance and quality are manual plans. The tests exercise Python and HTML rendering, not a browser click sequence.
Record actual changes, test evidence, issues and solutions separately per contributor. Include the final commit, screenshots and recording in the team submission. Disclose starter assistance according to course rules.

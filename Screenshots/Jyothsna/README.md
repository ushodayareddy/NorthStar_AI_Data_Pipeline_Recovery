# Day 06 — Windows execution evidence

All nine screenshots were provided by Jyothsna from her Windows laptop on 26 December 2026. Original screenshots are unmodified; only filenames were changed for clarity.

1. `01_All_Six_Incidents.webp` — All six rules triggered; no investigation-only statuses.
2. `02_INC01_Partial_Load.webp` — 180 absent order IDs and missing value 18,000.00.
3. `03_INC02_Duplicate_Batch.webp` — 500 repeated IDs, 500 extra rows and confirmed extra value 50,000.00.
4. `04_INC03_Payment_Reconciliation.webp` — Expected 50,000.00; received 49,080.00; 920.00 net variance.
5. `05_INC04_Schema_Drift.webp` — Missing quantity, added qty; 500 rows at risk.
6. `06_INC05_Late_Records.webp` — Five late events and 500.00 value potentially at risk.
7. `07_INC06_Quality_Threshold.webp` — 15/500 invalid rows, 3% vs 2%; HOLD_BATCH.
8. `08_Independent_Tests.webp` — 18 tests ran in 3.679 seconds; OK.
9. `09_Generated_Reports.webp` — Windows Explorer shows the eight generated CSV/JSON reports.

GitHub branch and pull-request evidence is pending. Add the actual PR screenshot/link after creating the PR.

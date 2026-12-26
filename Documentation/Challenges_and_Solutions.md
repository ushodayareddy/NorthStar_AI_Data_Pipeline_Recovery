# Engineering notes

## Five report-writing errors on macOS
The report path protection rejected /var while tests created temporary folders. Setting TMPDIR to a dedicated folder under the home directory retained the path safeguard. The rerun passed all 35 tests. The initial error log and the successful rerun are preserved in Evidence/Ushodaya.

## Stale report risk
The reporting CLI writes a separate directory per generation. The dashboard now calls reliability.analyze on current input. Observability and fallback explanations still use generated files, so refresh them after changing inputs.

## Schema interpretation
The pandas acceptance check detected object versus str differences in order_date and source_system. The integrated schema rule reported no semantic type change in this fixture. Both found quantity missing and qty added. Confirm meaning and units with the source owner before mapping.

## Payment counts
491 successful rows cover 490 distinct orders. One order has two captures. This explains why a row gap of nine coexists with ten unpaid orders. The repeated capture uses separate payment IDs.

## Replay and audit
The registry checks the staged result on a repeat request. A blocked UI attempt increased the audit history from nine to ten events without changing the staged output. Event counts will change with future submissions.

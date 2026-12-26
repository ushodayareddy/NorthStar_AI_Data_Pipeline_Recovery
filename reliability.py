"""NorthStar deterministic incident engine (Day 06, Reliability Engineer).

Read-only inputs; writes new report files only. No AI or recovery execution.
The six scenarios are independent views of the same B26 source batch.
"""
from __future__ import annotations

import argparse
import csv
import json
import io
import math
import os
import re
import shutil
import stat
import tempfile
import unicodedata
from uuid import uuid4
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

ORDER_COLUMNS = (
    "order_id", "customer_id", "product_id", "order_date", "quantity",
    "unit_price", "discount", "source_system",
)
PAYMENT_COLUMNS = ("payment_id", "order_id", "amount", "payment_status", "payment_time")
NAMES = {
    1: "Partial pipeline load", 2: "Duplicate batch after retry",
    3: "Payment reconciliation mismatch", 4: "Schema drift",
    5: "Late-arriving records", 6: "Data-quality threshold breach",
}
LEVEL = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}
# Money is exact integer minor units, never rounded by Decimal's context.
# Bound hostile numeric inputs; values beyond this explicit limit require investigation.
MAX_NUMERIC_DIGITS = 1000
PAYMENT_SUCCESS = frozenset({"success"})  # the supplied source contract
PAYMENT_NONSUCCESS = frozenset({"failed"})  # explicitly supported failure status
INPUT_FILES = (
    "pipeline_config.json", "pipeline_runs.csv", "pipeline_tasks.csv",
    "pipeline_logs.csv", "data_quality_results.csv", "schema.json",
    "orders_batch.csv", "partial.csv", "retry.csv", "payments_batch.csv",
    "drift.csv", "quality.csv", "inventory_snapshot.csv",
)
EVIDENCE_ERRORS = (OSError, ValueError, KeyError, TypeError, InvalidOperation, csv.Error)


class InputSnapshot:
    """Capture a stable, immutable set of fixture bytes before evaluating any rule.

    Two complete reads must agree; if not, no cross-file incident is confirmed.
    Producers should still publish/quiesce their batch before analysis; this is
    a change detector, not a transactional lock on arbitrary external writers.
    Missing/unreadable files are retained as per-file errors.
    """
    def __init__(self, root):
        def capture():
            captured = {}
            for name in INPUT_FILES:
                try:
                    captured[name] = (root / name).read_bytes()
                except OSError as exc:
                    captured[name] = exc
            return captured

        first, second = capture(), capture()
        def comparable(value):
            return (type(value), str(value)) if isinstance(value, Exception) else value
        if any(comparable(first[k]) != comparable(second[k]) for k in INPUT_FILES):
            raise ValueError("input changed during snapshot capture; retry against a stable batch")
        self._files = first

    def read(self, name):
        value = self._files[name]
        if isinstance(value, Exception):
            raise value
        return value


def input_bytes(root, name):
    return root.read(name) if isinstance(root, InputSnapshot) else (root / name).read_bytes()


def read_json(root, name):
    return json.loads(input_bytes(root, name).decode("utf-8-sig"), parse_float=Decimal)


def terminal_text(value):
    # Render controls visibly, including ANSI/OSC, CR/LF, C1 and bidi controls.
    return "".join(
        f"\\u{ord(c):04x}" if unicodedata.category(c) in {"Cc", "Cf", "Cs"} else c
        for c in str(value)
    )



def dec(v):
    d = Decimal(str(v).strip())
    if not d.is_finite():
        raise ValueError("nonfinite numeric value")
    return d


def amount(v):
    """Parse exact cents without context-dependent rounding."""
    d = dec(v)
    sign, digits, exponent = d.as_tuple()
    if len(digits) > MAX_NUMERIC_DIGITS or abs(exponent) > MAX_NUMERIC_DIGITS:
        raise ValueError("monetary value exceeds supported numeric bounds")
    coefficient = int("".join(map(str, digits)))
    shift = exponent + 2
    if shift >= 0:
        cents = coefficient * 10**shift
    else:
        cents, remainder = divmod(coefficient, 10**(-shift))
        if remainder:
            raise ValueError("monetary value has sub-cent precision")
    return -cents if sign else cents


def rendered_cents(value):
    """Inverse of money(), for engine-generated canonical amount strings only."""
    negative = value.startswith("-")
    whole, fraction = value.lstrip("-").split(".")
    cents = int(whole) * 100 + int(fraction)
    return -cents if negative else cents


def money(cents):
    whole, fraction = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}{whole}.{fraction:02d}"


def line_value(row):
    q = dec(row["quantity"])
    if q <= 0 or q != q.to_integral_value() or q.adjusted() >= MAX_NUMERIC_DIGITS:
        raise ValueError("invalid or out-of-bounds order quantity")
    q = int(q)
    price, discount = amount(row["unit_price"]), amount(row["discount"])
    if price < 0 or discount < 0 or discount > q * price:
        raise ValueError("invalid order price or discount")
    return q * price - discount


def sorted_ids(keys):
    return sorted(keys, key=lambda x: (0, int(x)) if x.isdigit() else (1, x))


def read_rows(root, filename, required=()):
    with io.StringIO(input_bytes(root, filename).decode("utf-8-sig"), newline="") as f:
        reader = csv.DictReader(f, strict=True)
        fields = reader.fieldnames or []
        if not fields or len(fields) != len(set(fields)):
            raise ValueError(f"{filename}: empty or repeated column names")
        missing = set(required) - set(fields)
        if missing:
            raise ValueError(f"{filename}: missing columns {sorted(missing)}")
        rows = []
        for i, row in enumerate(reader, 2):
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"{filename}: malformed CSV row {i}")
            rows.append({k: v.strip() for k, v in row.items()})
    return fields, rows


def index_orders(rows, name):
    counter = Counter(r["order_id"] for r in rows)
    if "" in counter or any(v != 1 for v in counter.values()):
        raise ValueError(f"{name}: trusted source must have unique, nonblank order IDs")
    return {r["order_id"]: r for r in rows}


def context(root, no):
    # Each optional sidecar has its own error boundary; only dependent checks
    # need investigation. The numeric scenario can still be evaluated.
    ctx = {"run": {}, "tasks": [], "logs": [], "quality_checks": [], "evidence_errors": {}}
    sidecars = (
        ("run", "pipeline_runs.csv", ("run_id", "pipeline_name", "status", "source_count", "loaded_count")),
        ("tasks", "pipeline_tasks.csv", ("run_id", "task_name", "task_status", "rows_read", "rows_written")),
        ("logs", "pipeline_logs.csv", ("run_id", "stage", "error_code", "message")),
        ("quality_checks", "data_quality_results.csv", ("run_id", "rule_name", "checked_count", "failed_count", "status")),
    )
    for key, filename, columns in sidecars:
        try:
            _, rows = read_rows(root, filename, columns)
            matched = [r for r in rows if r["run_id"] == str(no)]
            if key == "run":
                if len(matched) != 1:
                    raise ValueError(f"expected exactly one run_id={no} metadata row")
                ctx[key] = matched[0]
            else:
                ctx[key] = matched
        except EVIDENCE_ERRORS as exc:
            ctx["evidence_errors"][key] = f"{filename}: {exc}"
    return ctx


def payload(row):
    return tuple(row[k] for k in ORDER_COLUMNS)


def investigate(result, reason):
    result["status"] = "NEEDS_INVESTIGATION"
    result.setdefault("investigation_reasons", []).append(reason)
    return result


def incident(no, ctx, severity, triggered, count, metrics, detail, refs, action, financial=None, status=None):
    return {
        "incident_id": f"INC-{no:02}", "title": NAMES[no], "run_id": no,
        "severity": severity, "status": status or ("OPEN" if triggered else "CLEAR"),
        "triggered": bool(triggered), "affected_records": count,
        "financial_impact_magnitude": None if financial is None else money(abs(financial)),
        "metrics": metrics, "evidence": detail, "evidence_refs": refs,
        "run_evidence": ctx, "recommended_disposition": action,
    }


def source(root):
    _, rows = read_rows(root, "orders_batch.csv", ORDER_COLUMNS)
    return index_orders(rows, "orders_batch.csv")


def partial(root, ctx):
    o = source(root)
    _, target = read_rows(root, "partial.csv", ORDER_COLUMNS)
    keys = Counter(r["order_id"] for r in target)
    missing = sorted_ids(set(o) - set(keys))
    unexpected = sorted_ids(set(keys) - set(o))
    extra = sum(v - 1 for v in keys.values())
    mismatch = sorted_ids({r["order_id"] for r in target if r["order_id"] in o and payload(r) != payload(o[r["order_id"]])})
    missing_value = sum(line_value(o[k]) for k in missing)
    run = ctx["run"]
    loads = [t for t in ctx["tasks"] if t["task_name"].lower() == "load"]
    metadata_agrees = False
    task_agrees = False
    failed_load = False
    try:
        metadata_agrees = int(run["source_count"]) == len(o) and int(run["loaded_count"]) == len(target)
        task_agrees = (
            len(loads) == 1
            and loads[0]["task_status"].upper() == run["status"].upper()
            and int(loads[0]["rows_read"]) == len(o)
            and int(loads[0]["rows_written"]) == len(target)
            and run["status"].upper() in {"FAILED", "SUCCESS", "WARNING"}
        )
        failed_load = task_agrees and run["status"].upper() == "FAILED"
    except (KeyError, ValueError, TypeError):
        pass
    bad_target_rows = sum(
        row["order_id"] not in o or payload(row) != payload(o[row["order_id"]])
        for row in target
    )
    # Count absent source rows, plus the union of unexpected/mismatched
    # target rows and surplus occurrences of otherwise correct keys.
    valid_seen = set()
    good_extra_rows = 0
    for row in target:
        key = row["order_id"]
        if key in o and payload(row) == payload(o[key]):
            good_extra_rows += key in valid_seen
            valid_seen.add(key)
    affected_count = len(missing) + bad_target_rows + good_extra_rows
    involved_keys = set(missing) | set(mismatch) | {k for k, count in keys.items() if count > 1}
    affected_products = sorted_ids(
        {o[k]["product_id"] for k in involved_keys if k in o}
        | {r["product_id"] for r in target if r["order_id"] in involved_keys or r["order_id"] not in o}
    )
    triggered = bool(missing or unexpected or extra or mismatch)
    severity = ("Critical" if failed_load and missing or mismatch else "High") if triggered else "Low"
    metrics = dict(source_rows=len(o), target_rows=len(target), missing_order_count=len(missing),
                   duplicate_order_rows=extra, unexpected_order_count=len(unexpected),
                   mismatched_payload_count=len(mismatch), metadata_matches_snapshot=metadata_agrees,
                   task_matches_snapshot=task_agrees, confirmed_failed_load=failed_load, affected_product_count=len(affected_products),
                   missing_order_value=money(missing_value), missing_order_ids=missing,
                   unexpected_order_ids=unexpected, mismatched_order_ids=mismatch,
                   affected_product_ids=affected_products)
    result = incident(1, ctx, severity, triggered, affected_count,
                      metrics, f"{len(target)}/{len(o)} rows stored; {len(missing)} source IDs absent; "
                      f"missing-order value {money(missing_value)}; metadata agrees={metadata_agrees}.",
                      ["orders_batch.csv", "partial.csv", "pipeline_runs.csv:run_id=1",
                       "pipeline_tasks.csv:run_id=1", "pipeline_logs.csv:run_id=1"],
                      "Preserve target snapshot; verify keys and replay only missing IDs after approval."
                      if triggered else "No missing source keys or unexpected target changes.", missing_value)
    if (not metadata_agrees or not task_agrees or (missing and not failed_load)
            or (triggered and run.get("status", "").upper() == "SUCCESS")
            or (not triggered and failed_load)):
        investigate(result, "Run/load-task counts or statuses disagree with the source and target snapshot, or corroboration is missing.")
    return result, [{"order_id": k, "product_id": o[k]["product_id"],
                     "missing_order_value": money(line_value(o[k]))} for k in missing]


def duplicates(root, ctx):
    o = source(root)
    _, target = read_rows(root, "retry.csv", ORDER_COLUMNS)
    grouped = defaultdict(list)
    for row in target:
        grouped[row["order_id"]].append(row)
    details, conflicting = [], []
    inflation = 0
    for key in sorted_ids(grouped):
        group = grouped[key]
        if len(group) > 1:
            same = all(payload(r) == payload(group[0]) for r in group)
            if not same:
                conflicting.append(key)
            # Only quantify inflation for identical payloads matching trusted source.
            verified = same and key in o and payload(group[0]) == payload(o[key])
            value = line_value(group[0]) * (len(group) - 1) if verified else None
            if value is not None:
                inflation += value
            details.append({"order_id": key, "occurrences": len(group),
                            "extra_rows": len(group)-1, "identical_payloads": same,
                            "matches_source": verified,
                            "confirmed_extra_value": money(value) if value is not None else ""})
    extras = sum(d["extra_rows"] for d in details)
    missing = sorted_ids(set(o)-set(grouped))
    unexpected = sorted_ids(set(grouped)-set(o))
    products = {r["product_id"] for d in details for r in grouped[d["order_id"]]}
    triggered = extras > 0
    severity = "Critical" if conflicting or (triggered and "" in grouped) else "High" if triggered else "Low"
    metrics = dict(source_rows=len(o), target_rows=len(target), distinct_target_keys=len(grouped),
                   duplicate_order_count=len(details), duplicate_extra_rows=extras,
                   conflicting_duplicate_keys=len(conflicting), conflicting_order_ids=conflicting,
                   missing_order_count=len(missing), unexpected_order_count=len(unexpected),
                   affected_product_count=len(products), confirmed_extra_sales_value=money(inflation),
                   all_duplicate_values_confirmed=all(d["matches_source"] for d in details),
                   duplicate_order_ids=[d["order_id"] for d in details])
    result = incident(2, ctx, severity, triggered, extras, metrics,
                      f"{len(target)} rows, {len(details)} repeated order IDs, {extras} excess rows; "
                      f"confirmed duplicated sales value {money(inflation)}; conflicting keys {len(conflicting)}.",
                      ["retry.csv", "orders_batch.csv", "pipeline_logs.csv:run_id=2"],
                      "Use order_id as business key; deduplicate identical source-matching rows only; "
                      "quarantine conflicting payloads and require approval before staged rerun."
                      if triggered else "No repeated order keys.", inflation)
    if missing or unexpected or "" in grouped:
        result["status"] = "NEEDS_INVESTIGATION"
    return result, details


def payment_reconciliation(root):
    o = source(root)
    _, payments = read_rows(root, "payments_batch.csv", PAYMENT_COLUMNS)
    success = [r for r in payments if r["payment_status"].casefold() in PAYMENT_SUCCESS]
    unknown = [r for r in payments if r["payment_status"].casefold() not in PAYMENT_SUCCESS | PAYMENT_NONSUCCESS]
    unknown_keys = {r["order_id"] for r in unknown}
    if any(not r["payment_id"] or not r["order_id"] for r in success):
        raise ValueError("successful payment has blank payment_id/order_id")
    by_order = defaultdict(list)
    refs = Counter(r["payment_id"] for r in success)
    for r in success:
        value = amount(r["amount"])
        if value < 0:
            raise ValueError("negative successful payment requires settlement/refund policy")
        by_order[r["order_id"]].append((r, value))
    rows = []
    for key in sorted_ids(set(o) | set(by_order) | unknown_keys):
        entries = by_order[key]
        expected = line_value(o[key]) if key in o else 0
        received = sum(v for _, v in entries)
        flags = []
        if key in unknown_keys:
            flags.append("UNRECOGNIZED_PAYMENT_STATUS")
        if key not in o and entries:
            flags.append("ORPHAN_PAYMENT")
        elif key in o and not entries and key not in unknown_keys:
            flags.append("MISSING_SUCCESS")
        if len(entries) > 1:
            flags.append("MULTIPLE_SUCCESSFUL_CAPTURES")
        if any(refs[r["payment_id"]] > 1 for r, _ in entries):
            flags.append("REPEATED_PAYMENT_ID")
        if key in o and entries and key not in unknown_keys and received != expected:
            flags.append("AMOUNT_MISMATCH")
        rows.append(dict(order_id=key, expected=money(expected), received=money(received),
                         successful_payment_count=len(entries), variance=money(expected-received),
                         payment_ids=";".join(r["payment_id"] for r, _ in entries),
                         issues=";".join(flags) or "MATCHED"))
    return rows, refs, len(success), len(payments), unknown


def payment_rule(root, ctx):
    ledger, refs, successful_count, all_count, unknown = payment_reconciliation(root)
    def ids(flag):
        return [r["order_id"] for r in ledger if flag in r["issues"].split(";")]
    missing, multiple, mismatch, orphan = [ids(f) for f in (
        "MISSING_SUCCESS", "MULTIPLE_SUCCESSFUL_CAPTURES", "AMOUNT_MISMATCH", "ORPHAN_PAYMENT")]
    repeated = sorted_ids([k for k, v in refs.items() if v > 1])
    affected = [r for r in ledger if r["issues"] != "MATCHED"]
    total_e = sum(rendered_cents(r["expected"]) for r in ledger)
    total_r = sum(rendered_cents(r["received"]) for r in ledger)
    short = sum(max(rendered_cents(r["variance"]), 0) for r in ledger)
    over = sum(max(-rendered_cents(r["variance"]), 0) for r in ledger)
    gap = total_e-total_r
    assert short-over == gap
    matched_success = sum(r["successful_payment_count"] > 0 and "ORPHAN_PAYMENT" not in r["issues"] for r in ledger)
    metrics = dict(assumed_paid_orders=len(source(root)), payment_rows=all_count,
                   successful_payment_rows=successful_count, distinct_orders_with_success=matched_success,
                   missing_payment_orders=len(missing), missing_order_ids=missing,
                   multiple_capture_orders=len(multiple), multiple_capture_order_ids=multiple,
                   excess_successful_capture_rows=sum(r["successful_payment_count"]-1 for r in ledger if r["order_id"] in multiple),
                   repeated_payment_id_count=len(repeated), repeated_payment_ids=repeated,
                   amount_mismatch_orders=len(mismatch), amount_mismatch_order_ids=mismatch,
                   single_capture_amount_mismatch_order_ids=[r["order_id"] for r in ledger if r["order_id"] in mismatch and r["successful_payment_count"] == 1],
                   orphan_payment_orders=len(orphan), orphan_order_ids=orphan, affected_orders=len(affected),
                   unrecognized_status_count=len(unknown),
                   unrecognized_payment_statuses=sorted({r["payment_status"] for r in unknown}),
                   unrecognized_status_order_ids=sorted_ids({r["order_id"] for r in unknown}),
                   totals_provisional=bool(unknown),
                   expected_total=money(total_e), received_total=money(total_r),
                   positive_shortfall=money(short), excess_received=money(over), expected_minus_received=money(gap))
    result = incident(3, ctx, "High" if affected else "Low", bool(affected), len(affected), metrics,
                      f"Expected {money(total_e)}, received {money(total_r)}, net variance {money(gap)}; "
                      f"{len(missing)} missing orders, {len(multiple)} multiple-capture orders, "
                      f"{len(mismatch)} amount mismatches, {len(repeated)} repeated payment IDs.",
                      ["orders_batch.csv", "payments_batch.csv", "pipeline_logs.csv:run_id=3"],
                      "Hold disputed settlements for finance review; do not refund or modify payments automatically."
                      if affected else "All assumed-paid source orders reconcile.", None if unknown else short+over)
    if unknown:
        investigate(result, "Unrecognized payment status; displayed received totals and variances are provisional (known-success captures only). Confirm upstream status contract.")
        result["evidence"] += " Payment status mapping incomplete; totals provisional."
    return result, ledger


def infer_type(values):
    vals = [v for v in values if v != ""]
    if not vals:
        return "unknown"
    if all(v.lower() in ("true", "false") for v in vals):
        return "bool"
    try:
        ints = [int(v) for v in vals]
    except ValueError:
        ints = None
    if ints is not None:
        return "int64" if all(-(2**63) <= v < 2**63 for v in ints) else "integer_out_of_range"
    try:
        decimals = [dec(v) for v in vals]
    except (InvalidOperation, ValueError):
        return "object"
    # Decimal(str(float)) round trip tests the decimal value exposed by
    # float64, not exact binary representability of common values like 0.1.
    for d in decimals:
        try:
            f = float(d)
            if not math.isfinite(f) or Decimal(str(f)) != d:
                return "float64_out_of_range_or_precision"
        except (OverflowError, ValueError):
            return "float64_out_of_range_or_precision"
    return "float64"


def schema_rule(root, ctx):
    expected = read_json(root, "schema.json")
    if not isinstance(expected, dict) or not expected or not all(isinstance(v, str) for v in expected.values()):
        raise ValueError("invalid schema contract")
    columns, rows = read_rows(root, "drift.csv")
    actual = {k: infer_type([r[k] for r in rows]) for k in columns}
    removed = sorted(set(expected)-set(actual))
    added = sorted(set(actual)-set(expected))
    changed = sorted(k for k in set(expected)&set(actual) if actual[k] not in (expected[k], "unknown"))
    unknown = sorted(k for k in actual if actual[k]=="unknown")
    candidate = None
    if len(removed)==len(added)==1 and expected[removed[0]] == actual[added[0]]:
        candidate = f"{removed[0]} -> {added[0]}"
    details = ([dict(field=k, expected_type=expected[k], received_type="", difference="REMOVED") for k in removed] +
               [dict(field=k, expected_type="", received_type=actual[k], difference="ADDED") for k in added] +
               [dict(field=k, expected_type=expected[k], received_type=actual[k], difference="TYPE_CHANGED") for k in changed] +
               [dict(field=k, expected_type=expected.get(k, ""), received_type="unknown", difference="TYPE_UNVERIFIED") for k in unknown])
    count = len(removed)+len(added)+len(changed)
    severity = "Critical" if removed or changed else "Medium" if added else "Low"
    metrics = dict(missing_columns=removed, added_columns=added, type_changed_columns=changed,
                   unverified_type_columns=unknown, possible_rename=candidate,
                   schema_difference_count=count, incoming_rows=len(rows),
                   rows_at_risk=len(rows) if removed or changed else 0,
                   expected_schema=expected, observed_schema=actual)
    result = incident(4, ctx, severity, count>0, len(rows) if removed or changed else 0, metrics,
                      f"Removed={removed}; added={added}; type changed={changed}; possible rename={candidate}; "
                      f"incoming rows={len(rows)}.",
                      ["schema.json", "drift.csv", "pipeline_logs.csv:run_id=4"],
                      "Block incompatible ingestion; confirm mapping and units with source owner. "
                      "A same-type rename candidate is not proof of equivalence."
                      if count else "No confirmed incompatible schema difference.")
    if unknown:
        investigate(result, "One or more observed field types remain unverified.")
    return result, details


def late_rule(root, ctx, cfg):
    o = source(root)
    boundary = date.fromisoformat(cfg["watermark"])
    late, invalid = [], []
    for key, row in o.items():
        try:
            event = date.fromisoformat(row["order_date"])
        except ValueError:
            invalid.append(key)
            continue
        if event < boundary:
            late.append(dict(order_id=key, order_date=row["order_date"], product_id=row["product_id"],
                             watermark=boundary.isoformat(), order_value=money(line_value(row))))
    value = sum(rendered_cents(r["order_value"]) for r in late)
    try:
        loaded_count = int(ctx["run"]["loaded_count"])
    except (KeyError, ValueError, TypeError):
        loaded_count = None
    metrics = dict(watermark=boundary.isoformat(), comparison="order_date < watermark",
                   source_rows=len(o), late_record_count=len(late), late_order_ids=[r["order_id"] for r in late],
                   invalid_event_date_count=len(invalid), invalid_event_date_ids=invalid,
                   projected_on_time_rows=len(o)-len(late)-len(invalid),
                   metadata_loaded_count=loaded_count,
                   affected_product_count=len({r["product_id"] for r in late}), late_order_value_at_risk=money(value))
    result = incident(5, ctx, "Medium" if late else "Low", bool(late), len(late), metrics,
                      f"{len(late)} events before {boundary}; {money(value)} order value at risk; "
                      f"run reports {loaded_count} loaded.",
                      ["orders_batch.csv:order_date", "pipeline_config.json:watermark", "pipeline_runs.csv:run_id=5"],
                      "Verify whether keys are missing from target; perform approved idempotent backfill "
                      "only for absent IDs prior to watermark. Do not advance watermark for older records."
                      if late else "No valid event date earlier than the watermark.", value)
    if invalid or metrics["projected_on_time_rows"] != metrics["metadata_loaded_count"]:
        investigate(result, "Late-event dates or run loaded-count metadata require verification.")
    return result, late


def quality_rule(root, ctx, cfg):
    _, rows = read_rows(root, "quality.csv", ORDER_COLUMNS)
    _, inventory = read_rows(root, "inventory_snapshot.csv", ("product_id",))
    products = {r["product_id"] for r in inventory if r["product_id"]}
    if not products:
        raise ValueError("inventory has no usable product reference keys")
    threshold = dec(cfg["threshold"])
    if not Decimal(0) <= threshold <= Decimal(1):
        raise ValueError("threshold must be a fraction in [0,1]")
    if not rows:
        raise ValueError("empty quality batch; no denominator")
    details, counts = [], Counter()
    for line, row in enumerate(rows, 2):
        flags = []
        try:
            q = dec(row["quantity"])
            if q <= 0 or q != q.to_integral_value():
                flags.append("INVALID_QUANTITY")
        except (InvalidOperation, ValueError):
            flags.append("INVALID_QUANTITY")
        try:
            date.fromisoformat(row["order_date"])
        except ValueError:
            flags.append("INVALID_DATE")
        if not row["product_id"] or row["product_id"] not in products:
            flags.append("MISSING_OR_UNKNOWN_PRODUCT")
        if not row["customer_id"]:
            flags.append("MISSING_CUSTOMER_ID")
        if not row["order_id"]:
            flags.append("MISSING_ORDER_ID")
        if flags:
            counts.update(flags)
            details.append(dict(csv_line=line, **{k: row[k] for k in ORDER_COLUMNS}, failed_rules=";".join(flags)))
    n = len(details)
    # Compare exact integers/Decimal, not rounded display rate.
    threshold_num, threshold_den = threshold.as_integer_ratio()
    breach = n * threshold_den > threshold_num * len(rows)
    with localcontext() as dc:
        dc.prec = max(40, len(threshold.as_tuple().digits) + 20)
        rate = Decimal(n)/len(rows)
        rate_pct = format(rate*100, ".4f")
        threshold_pct = format(threshold*100, ".4f")
        breach_pct = format((rate-threshold)*100, ".4f")
    metrics = dict(checked_rows=len(rows), failed_rows=n, accepted_candidate_rows=len(rows)-n,
                   failure_rate_pct=rate_pct, threshold_pct=threshold_pct,
                   breach_percentage_points=breach_pct,
                   threshold_breached=breach, failed_rules=dict(counts),
                   affected_product_count=len({r["product_id"] for r in details if r["product_id"]}),
                   missing_customer_check="Presence only: customer master not supplied.",
                   disposition="HOLD_BATCH" if breach else "QUARANTINE_INVALID_ROWS" if n else "ACCEPT")
    result = incident(6, ctx, "High" if breach else "Low", breach, n, metrics,
                    f"{n}/{len(rows)} distinct invalid rows ({metrics['failure_rate_pct']}%); "
                    f"configured limit {metrics['threshold_pct']}%; {metrics['disposition']}.",
                    ["quality.csv", "inventory_snapshot.csv", "pipeline_config.json:threshold",
                     "data_quality_results.csv:run_id=6"],
                    "Hold batch publication; review then quarantine invalid rows in approved staging."
                    if breach else "Keep invalid rows out of accepted data; no threshold breach.")
    # Metadata records individual rules, not the distinct union or the batch
    # threshold decision. A technical SUCCESS is not inconsistent with FAIL.
    known_checks = {
        "positive_quantity": "INVALID_QUANTITY", "valid_date": "INVALID_DATE",
        "known_product": "MISSING_OR_UNKNOWN_PRODUCT", "customer_id_present": "MISSING_CUSTOMER_ID",
        "order_id_present": "MISSING_ORDER_ID",
    }
    recorded = ctx["quality_checks"]
    discrepancies = []
    seen = set()
    for check in recorded:
        name = check["rule_name"].casefold()
        try:
            code = known_checks[name]
            expected_failed = counts[code]
            if (name in seen or int(check["checked_count"]) != len(rows)
                    or int(check["failed_count"]) != expected_failed
                    or check["status"].upper() != ("FAIL" if expected_failed else "PASS")):
                discrepancies.append(name)
        except (ValueError, KeyError, TypeError):
            discrepancies.append(name)
        seen.add(name)
    if "positive_quantity" not in seen:
        discrepancies.append("positive_quantity missing")
    metrics["recorded_quality_disagreements"] = discrepancies
    if discrepancies:
        investigate(result, "Recorded quality checks disagree with or do not corroborate recalculated rule counts/status.")
    return result, details


def analyze(input_dir="input"):
    snapshot_error = None
    try:
        root = InputSnapshot(Path(input_dir))
    except EVIDENCE_ERRORS as exc:
        snapshot_error = exc
        root = None
    result = []
    evidence = {}
    rule_fns = (
        (partial, "missing_orders"), (duplicates, "duplicate_orders"),
        (payment_rule, "payment_reconciliation"), (schema_rule, "schema_differences"),
        (late_rule, "late_records"), (quality_rule, "quality_failed_rows"),
    )
    for no, (fn, name) in enumerate(rule_fns, 1):
        ctx = {}
        try:
            if snapshot_error is not None:
                raise snapshot_error
            ctx = context(root, no)
            if no in (5, 6):
                cfg = read_json(root, "pipeline_config.json")
                if not isinstance(cfg, dict):
                    raise ValueError("pipeline configuration must be an object")
                row, data = fn(root, ctx, cfg)
            else:
                row, data = fn(root, ctx)
        except EVIDENCE_ERRORS as exc:
            row = incident(no, ctx, "Medium", False, None, {},
                           f"Evidence unavailable or invalid: {exc}", [],
                           "Inspect input evidence before assigning confirmed impact.",
                           status="NEEDS_INVESTIGATION")
            data = []
        result.append(row)
        evidence[name] = data
    ranked = sorted(result, key=lambda r: (-LEVEL[r["severity"]], -(r["affected_records"] or 0),
                                          -rendered_cents(r["financial_impact_magnitude"] or "0.00"), r["incident_id"]))
    for i, row in enumerate(ranked, 1):
        row["rank"] = i
    return {"batch_id": "B26", "scenario_scope": "Independent scenario snapshots; do not sum incident impacts",
            "ranking": "Severity, affected-record count, known absolute financial exposure, incident ID",
            "incident_count": sum(r["triggered"] for r in result),
            "needs_investigation_count": sum(r["status"]=="NEEDS_INVESTIGATION" for r in result),
            "incidents": ranked, "evidence_tables": evidence}


EVIDENCE_COLUMNS = {
    "missing_orders": ["order_id","product_id","missing_order_value"],
    "duplicate_orders": ["order_id","occurrences","extra_rows","identical_payloads","matches_source","confirmed_extra_value"],
    "payment_reconciliation": ["order_id","expected","received","successful_payment_count","variance","payment_ids","issues"],
    "schema_differences": ["field","expected_type","received_type","difference"],
    "late_records": ["order_id","order_date","product_id","watermark","order_value"],
    "quality_failed_rows": ["csv_line",*ORDER_COLUMNS,"failed_rules"],
}


def spreadsheet_cell(value):
    if not isinstance(value, str):
        return value
    stripped = value
    while stripped and (stripped[0].isspace() or unicodedata.category(stripped[0]) in {"Cc", "Cf"}):
        stripped = stripped[1:]
    # Numeric negatives are data, not formulas. Require an entire simple
    # numeric literal; arbitrary strings such as -1+CMD are escaped.
    if re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value):
        return value
    if (stripped[:1] in {"=", "+", "-", "@"}
            or (value and unicodedata.category(value[0]) in {"Cc", "Cf"})):
        return "'" + value
    return value


def write_csv(path, rows, columns):
    # Exclusive creation within a private staging directory.
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows({k: spreadsheet_cell(v) for k, v in row.items()} for row in rows)


def reject_links(path):
    # Covers symlinks and Windows reparse points (junctions).
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        ):
            raise ValueError(f"refusing linked report destination: {part}")


def write_reports(result, output_dir="reliability_outputs", *, input_dir=None):
    """Publish an immutable, complete generation and return its directory.

    A unique run directory per invocation avoids any shared mutable latest
    pointer, overwrite race, or mixed report set. The output root is a
    container; consumers must use the returned run path or analyze() API.
    """
    root = Path(os.path.abspath(output_dir))
    reject_links(root)
    if input_dir is not None:
        src = Path(input_dir).resolve()
        if root.resolve() == src or src in root.resolve().parents:
            raise ValueError("report output must be outside the raw input directory")
    root.mkdir(parents=True, exist_ok=True)
    reject_links(root)
    filenames = ("incident_report.json", "incident_summary.csv", *(name+".csv" for name in EVIDENCE_COLUMNS))
    for name in filenames:
        reject_links(root/name)
    stage = Path(tempfile.mkdtemp(prefix=".staging-", dir=root))
    published = root / ("run-" + uuid4().hex)
    try:
        summary = {k: v for k, v in result.items() if k != "evidence_tables"}
        with (stage/"incident_report.json").open("x", encoding="utf-8") as stream:
            json.dump(summary, stream, indent=2)
        cols = ["rank","incident_id","title","run_id","severity","status","triggered",
                "affected_records","financial_impact_magnitude","evidence","recommended_disposition"]
        write_csv(stage/"incident_summary.csv", [{k:r[k] for k in cols} for r in result["incidents"]], cols)
        for name, columns in EVIDENCE_COLUMNS.items():
            write_csv(stage/(name+".csv"), result["evidence_tables"][name], columns)
        # Same-volume directory rename publishes all eight at once. No
        # published generation is reused or overwritten by concurrent writers.
        stage.rename(published)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return published


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="input")
    parser.add_argument("--output", default="reliability_outputs")
    parser.add_argument("--incident", choices=[f"INC-{n:02}" for n in NAMES],
                        help="print a compact evidence view for one incident")
    args = parser.parse_args()
    src, dest = Path(args.input).resolve(), Path(args.output).absolute()
    if dest.resolve() == src or src in dest.resolve().parents:
        parser.error("report output must be outside the raw input directory")
    result = analyze(src)
    try:
        root = write_reports(result, dest, input_dir=src)
    except (OSError, ValueError) as exc:
        parser.error(terminal_text(exc))
    print("NORTHSTAR | DAY 06 | DETERMINISTIC RELIABILITY ENGINE")
    print(f"Triggered incidents: {result['incident_count']} / 6 | Needs investigation: {result['needs_investigation_count']}")
    for r in result["incidents"]:
        print(f"{r['incident_id']} | {r['severity']} | {r['status']} | {r['title']}\n  {terminal_text(r['evidence'])}")
    if args.incident:
        row = next(r for r in result["incidents"] if r["incident_id"] == args.incident)
        print("\nDETAIL |", row["incident_id"], row["title"])
        for key, value in row["metrics"].items():
            if isinstance(value, list) and len(value) > 12:
                print(f"  {terminal_text(key)}: {terminal_text(value[:12])} ... ({len(value)} total; see CSV/JSON)")
            else:
                print(f"  {terminal_text(key)}: {terminal_text(value)}")
        for log in row["run_evidence"].get("logs", []):
            print("  log: " + " | ".join(terminal_text(log[k]) for k in ("error_code", "stage", "message")))
        for reason in row.get("investigation_reasons", []):
            print("  Investigation:", terminal_text(reason))
        for key, error in row["run_evidence"].get("evidence_errors", {}).items():
            print("  Evidence unavailable:", terminal_text(key), terminal_text(error))
        print("  Disposition:", terminal_text(row["recommended_disposition"]))
    print("Reports:", terminal_text(root))
    print("Raw input unchanged by this read-only engine; no recovery executed.")
    return 1 if result["needs_investigation_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

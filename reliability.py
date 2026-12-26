"""NorthStar deterministic incident engine (Day 06, Reliability Engineer).

Read-only inputs; writes new report files only. No AI or recovery execution.
The six scenarios are independent views of the same B26 source batch.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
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
CENT = Decimal("0.01")


def dec(v):
    d = Decimal(str(v).strip())
    if not d.is_finite():
        raise ValueError("nonfinite numeric value")
    return d


def amount(v):
    d = dec(v)
    if d != d.quantize(CENT):
        raise ValueError(f"monetary value has sub-cent precision: {v}")
    return d.quantize(CENT)


def money(v):
    return format(v.quantize(CENT), ".2f")


def line_value(row):
    q = dec(row["quantity"])
    if q <= 0 or q != q.to_integral_value():
        raise ValueError("invalid order quantity")
    price, discount = amount(row["unit_price"]), amount(row["discount"])
    if price < 0 or discount < 0 or discount > q * price:
        raise ValueError("invalid order price or discount")
    return q * price - discount


def sorted_ids(keys):
    return sorted(keys, key=lambda x: (0, int(x)) if x.isdigit() else (1, x))


def read_rows(root, filename, required=()):
    with (root / filename).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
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
    # NorthStar's fixed fixture binding: run 1–6 correspond to INC-01–06.
    _, runs = read_rows(root, "pipeline_runs.csv", (
        "run_id", "pipeline_name", "status", "source_count", "loaded_count",
    ))
    matched = [r for r in runs if r["run_id"] == str(no)]
    if len(matched) != 1:
        raise ValueError(f"expected exactly one run_id={no} metadata row")
    _, tasks = read_rows(root, "pipeline_tasks.csv", ("run_id", "task_name", "task_status", "rows_read", "rows_written"))
    _, logs = read_rows(root, "pipeline_logs.csv", ("run_id", "stage", "error_code", "message"))
    _, dq = read_rows(root, "data_quality_results.csv", ("run_id", "rule_name", "checked_count", "failed_count", "status"))
    return {
        "run": matched[0],
        "tasks": [r for r in tasks if r["run_id"] == str(no)],
        "logs": [r for r in logs if r["run_id"] == str(no)],
        "quality_checks": [r for r in dq if r["run_id"] == str(no)],
    }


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
    mismatch = sorted_ids({r["order_id"] for r in target if r["order_id"] in o and r != o[r["order_id"]]})
    missing_value = sum((line_value(o[k]) for k in missing), Decimal(0))
    run = ctx["run"]
    metadata_agrees = int(run["source_count"]) == len(o) and int(run["loaded_count"]) == len(target)
    failed_load = run["status"].upper() == "FAILED" and any(
        t["task_name"].lower() == "load" and t["task_status"].upper() == "FAILED" for t in ctx["tasks"]
    )
    affected_products = sorted_ids({o[k]["product_id"] for k in missing})
    triggered = bool(missing or unexpected or extra or mismatch)
    severity = ("Critical" if failed_load and missing or mismatch else "High") if triggered else "Low"
    metrics = dict(source_rows=len(o), target_rows=len(target), missing_order_count=len(missing),
                   duplicate_order_rows=extra, unexpected_order_count=len(unexpected),
                   mismatched_payload_count=len(mismatch), metadata_matches_snapshot=metadata_agrees,
                   confirmed_failed_load=failed_load, affected_product_count=len(affected_products),
                   missing_order_value=money(missing_value), missing_order_ids=missing,
                   unexpected_order_ids=unexpected, mismatched_order_ids=mismatch,
                   affected_product_ids=affected_products)
    result = incident(1, ctx, severity, triggered, len(missing),
                      metrics, f"{len(target)}/{len(o)} rows stored; {len(missing)} source IDs absent; "
                      f"missing-order value {money(missing_value)}; metadata agrees={metadata_agrees}.",
                      ["orders_batch.csv", "partial.csv", "pipeline_runs.csv:run_id=1",
                       "pipeline_tasks.csv:run_id=1", "pipeline_logs.csv:run_id=1"],
                      "Preserve target snapshot; verify keys and replay only missing IDs after approval."
                      if triggered else "No missing source keys or unexpected target changes.", missing_value)
    if not metadata_agrees or (missing and not failed_load):
        result["status"] = "NEEDS_INVESTIGATION"
    return result, [{"order_id": k, "product_id": o[k]["product_id"],
                     "missing_order_value": money(line_value(o[k]))} for k in missing]


def duplicates(root, ctx):
    o = source(root)
    _, target = read_rows(root, "retry.csv", ORDER_COLUMNS)
    grouped = defaultdict(list)
    for row in target:
        grouped[row["order_id"]].append(row)
    details, conflicting = [], []
    inflation = Decimal(0)
    for key in sorted_ids(grouped):
        group = grouped[key]
        if len(group) > 1:
            same = all(r == group[0] for r in group)
            if not same:
                conflicting.append(key)
            # Only quantify inflation for identical payloads matching trusted source.
            verified = same and key in o and group[0] == o[key]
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
    success = [r for r in payments if r["payment_status"].lower() == "success"]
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
    for key in sorted_ids(set(o) | set(by_order)):
        entries = by_order[key]
        expected = line_value(o[key]) if key in o else Decimal(0)
        received = sum((v for _, v in entries), Decimal(0))
        flags = []
        if key not in o:
            flags.append("ORPHAN_PAYMENT")
        elif not entries:
            flags.append("MISSING_SUCCESS")
        if len(entries) > 1:
            flags.append("MULTIPLE_SUCCESSFUL_CAPTURES")
        if any(refs[r["payment_id"]] > 1 for r, _ in entries):
            flags.append("REPEATED_PAYMENT_ID")
        if key in o and entries and received != expected:
            flags.append("AMOUNT_MISMATCH")
        rows.append(dict(order_id=key, expected=money(expected), received=money(received),
                         successful_payment_count=len(entries), variance=money(expected-received),
                         payment_ids=";".join(r["payment_id"] for r, _ in entries),
                         issues=";".join(flags) or "MATCHED"))
    return rows, refs, len(success), len(payments)


def payment_rule(root, ctx):
    ledger, refs, successful_count, all_count = payment_reconciliation(root)
    def ids(flag):
        return [r["order_id"] for r in ledger if flag in r["issues"].split(";")]
    missing, multiple, mismatch, orphan = [ids(f) for f in (
        "MISSING_SUCCESS", "MULTIPLE_SUCCESSFUL_CAPTURES", "AMOUNT_MISMATCH", "ORPHAN_PAYMENT")]
    repeated = sorted_ids([k for k, v in refs.items() if v > 1])
    affected = [r for r in ledger if r["issues"] != "MATCHED"]
    total_e = sum((dec(r["expected"]) for r in ledger), Decimal(0))
    total_r = sum((dec(r["received"]) for r in ledger), Decimal(0))
    short = sum((max(dec(r["variance"]), Decimal(0)) for r in ledger), Decimal(0))
    over = sum((max(-dec(r["variance"]), Decimal(0)) for r in ledger), Decimal(0))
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
                   expected_total=money(total_e), received_total=money(total_r),
                   positive_shortfall=money(short), excess_received=money(over), expected_minus_received=money(gap))
    result = incident(3, ctx, "High" if affected else "Low", bool(affected), len(affected), metrics,
                      f"Expected {money(total_e)}, received {money(total_r)}, net variance {money(gap)}; "
                      f"{len(missing)} missing orders, {len(multiple)} multiple-capture orders, "
                      f"{len(mismatch)} amount mismatches, {len(repeated)} repeated payment IDs.",
                      ["orders_batch.csv", "payments_batch.csv", "pipeline_logs.csv:run_id=3"],
                      "Hold disputed settlements for finance review; do not refund or modify payments automatically."
                      if affected else "All assumed-paid source orders reconcile.", short+over)
    return result, ledger


def infer_type(values):
    vals = [v for v in values if v != ""]
    if not vals:
        return "unknown"
    if all(v.lower() in ("true", "false") for v in vals):
        return "bool"
    try:
        for v in vals:
            int(v)
        return "int64"
    except ValueError:
        pass
    try:
        for v in vals:
            dec(v)
        return "float64"
    except (InvalidOperation, ValueError):
        return "object"


def schema_rule(root, ctx):
    expected = json.loads((root/"schema.json").read_text())
    if not isinstance(expected, dict) or not expected:
        raise ValueError("invalid schema contract")
    columns, rows = read_rows(root, "drift.csv")
    actual = {k: infer_type([r[k] for r in rows]) for k in columns}
    removed = sorted(set(expected)-set(actual))
    added = sorted(set(actual)-set(expected))
    changed = sorted(k for k in set(expected)&set(actual) if actual[k] not in (expected[k], "unknown"))
    unknown = sorted(k for k in set(expected)&set(actual) if actual[k]=="unknown")
    candidate = None
    if len(removed)==len(added)==1 and expected[removed[0]] == actual[added[0]]:
        candidate = f"{removed[0]} -> {added[0]}"
    details = ([dict(field=k, expected_type=expected[k], received_type="", difference="REMOVED") for k in removed] +
               [dict(field=k, expected_type="", received_type=actual[k], difference="ADDED") for k in added] +
               [dict(field=k, expected_type=expected[k], received_type=actual[k], difference="TYPE_CHANGED") for k in changed] +
               [dict(field=k, expected_type=expected[k], received_type="unknown", difference="TYPE_UNVERIFIED") for k in unknown])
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
    if unknown and not count:
        result["status"] = "NEEDS_INVESTIGATION"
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
    value = sum((dec(r["order_value"]) for r in late), Decimal(0))
    metrics = dict(watermark=boundary.isoformat(), comparison="order_date < watermark",
                   source_rows=len(o), late_record_count=len(late), late_order_ids=[r["order_id"] for r in late],
                   invalid_event_date_count=len(invalid), invalid_event_date_ids=invalid,
                   projected_on_time_rows=len(o)-len(late)-len(invalid),
                   metadata_loaded_count=int(ctx["run"]["loaded_count"]),
                   affected_product_count=len({r["product_id"] for r in late}), late_order_value_at_risk=money(value))
    result = incident(5, ctx, "Medium" if late else "Low", bool(late), len(late), metrics,
                      f"{len(late)} events before {boundary}; {money(value)} order value at risk; "
                      f"run reports {ctx['run']['loaded_count']} loaded.",
                      ["orders_batch.csv:order_date", "pipeline_config.json:watermark", "pipeline_runs.csv:run_id=5"],
                      "Verify whether keys are missing from target; perform approved idempotent backfill "
                      "only for absent IDs prior to watermark. Do not advance watermark for older records."
                      if late else "No valid event date earlier than the watermark.", value)
    if invalid or metrics["projected_on_time_rows"] != metrics["metadata_loaded_count"]:
        result["status"] = "NEEDS_INVESTIGATION"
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
    breach = Decimal(n) > threshold*len(rows)
    rate = Decimal(n)/len(rows)
    metrics = dict(checked_rows=len(rows), failed_rows=n, accepted_candidate_rows=len(rows)-n,
                   failure_rate_pct=format(rate*100, ".4f"), threshold_pct=format(threshold*100, ".4f"),
                   breach_percentage_points=format((rate-threshold)*100, ".4f"),
                   threshold_breached=breach, failed_rules=dict(counts),
                   affected_product_count=len({r["product_id"] for r in details if r["product_id"]}),
                   missing_customer_check="Presence only: customer master not supplied.",
                   disposition="HOLD_BATCH" if breach else "QUARANTINE_INVALID_ROWS" if n else "ACCEPT")
    return incident(6, ctx, "High" if breach else "Low", breach, n, metrics,
                    f"{n}/{len(rows)} distinct invalid rows ({metrics['failure_rate_pct']}%); "
                    f"configured limit {metrics['threshold_pct']}%; {metrics['disposition']}.",
                    ["quality.csv", "inventory_snapshot.csv", "pipeline_config.json:threshold",
                     "data_quality_results.csv:run_id=6"],
                    "Hold batch publication; review then quarantine invalid rows in approved staging."
                    if breach else "Keep invalid rows out of accepted data; no threshold breach."), details


def analyze(input_dir="input"):
    root = Path(input_dir)
    cfg = json.loads((root/"pipeline_config.json").read_text())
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
            ctx = context(root, no)
            row, data = fn(root, ctx, cfg) if no in (5, 6) else fn(root, ctx)
        except (OSError, ValueError, KeyError, TypeError, InvalidOperation, csv.Error) as exc:
            row = incident(no, ctx, "Medium", False, None, {},
                           f"Evidence unavailable or invalid: {exc}", [],
                           "Inspect input evidence before assigning confirmed impact.",
                           status="NEEDS_INVESTIGATION")
            data = []
        result.append(row)
        evidence[name] = data
    ranked = sorted(result, key=lambda r: (-LEVEL[r["severity"]], -(r["affected_records"] or 0),
                                          -Decimal(r["financial_impact_magnitude"] or "0"), r["incident_id"]))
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


def write_csv(path, rows, columns):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def write_reports(result, output_dir="reliability_outputs"):
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    incidents = result["incidents"]
    summary = {k: v for k,v in result.items() if k != "evidence_tables"}
    (root/"incident_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    cols = ["rank","incident_id","title","run_id","severity","status","triggered",
            "affected_records","financial_impact_magnitude","evidence","recommended_disposition"]
    write_csv(root/"incident_summary.csv", [{k:r[k] for k in cols} for r in incidents], cols)
    for name, rows in result["evidence_tables"].items():
        write_csv(root/(name+".csv"), rows, EVIDENCE_COLUMNS[name])
    return root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="input")
    parser.add_argument("--output", default="reliability_outputs")
    parser.add_argument("--incident", choices=[f"INC-{n:02}" for n in NAMES],
                        help="print a compact evidence view for one incident")
    args = parser.parse_args()
    src, dest = Path(args.input).resolve(), Path(args.output).resolve()
    if dest == src or src in dest.parents:
        parser.error("report output must be outside the raw input directory")
    result = analyze(src)
    root = write_reports(result, dest)
    print("NORTHSTAR | DAY 06 | DETERMINISTIC RELIABILITY ENGINE")
    print(f"Triggered incidents: {result['incident_count']} / 6 | Needs investigation: {result['needs_investigation_count']}")
    for r in result["incidents"]:
        print(f"{r['incident_id']} | {r['severity']} | {r['status']} | {r['title']}\n  {r['evidence']}")
    if args.incident:
        row = next(r for r in result["incidents"] if r["incident_id"] == args.incident)
        print("\nDETAIL |", row["incident_id"], row["title"])
        for key, value in row["metrics"].items():
            if isinstance(value, list) and len(value) > 12:
                print(f"  {key}: {value[:12]} ... ({len(value)} total; see CSV/JSON)")
            else:
                print(f"  {key}: {value}")
        for log in row["run_evidence"].get("logs", []):
            print(f"  log: {log['error_code']} | {log['stage']} | {log['message']}")
        print("  Disposition:", row["recommended_disposition"])
    print("Reports:", root)
    print("Raw input unchanged by this read-only engine; no recovery executed.")
    return 1 if result["needs_investigation_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

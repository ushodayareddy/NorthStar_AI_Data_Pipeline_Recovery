"""Independent executable acceptance tests for Jyothsna's module.

Uses disposable copies for modified scenarios. Never modifies shared inputs.
Run from NorthStar: python -m unittest -v test_reliability
"""
import csv
import io
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from unittest.mock import patch
import hashlib
import json
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import reliability as r

INPUT = Path(__file__).resolve().parent / "input"


def digest_tree(root):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.iterdir() if p.is_file()}


def csv_data(path):
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)


def rewrite(path, change):
    cols, rows = csv_data(path)
    cols, rows = change(cols, rows)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        writer.writerows(rows)


def by_id(result, no):
    return next(x for x in result["incidents"] if x["incident_id"] == f"INC-{no:02}")


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)/"input"
        shutil.copytree(INPUT, self.root)

    def analyze(self):
        return r.analyze(self.root)

    def test_01_all_six_and_severity(self):
        out = self.analyze()
        self.assertEqual(out["incident_count"], 6)
        self.assertEqual(out["needs_investigation_count"], 0)
        self.assertEqual([by_id(out,i)["severity"] for i in range(1,7)],
                         ["Critical","High","High","Critical","Medium","High"])
        self.assertTrue(all(x["evidence_refs"] and x["run_evidence"]["logs"] for x in out["incidents"]))
        self.assertEqual(out["incidents"][0]["incident_id"],"INC-04")
        self.assertEqual([x["rank"] for x in out["incidents"]], list(range(1,7)))

    def test_02_partial_exact_keys_and_impact(self):
        x = by_id(self.analyze(),1)["metrics"]
        self.assertEqual((x["source_rows"],x["target_rows"],x["missing_order_count"]), (500,320,180))
        self.assertEqual(x["missing_order_ids"], [str(i) for i in range(321,501)])
        self.assertEqual((x["affected_product_count"],x["missing_order_value"]), (10,"18000.00"))
        self.assertTrue(x["metadata_matches_snapshot"])

    def test_03_retry_exact_dups_and_financial(self):
        x = by_id(self.analyze(),2)["metrics"]
        self.assertEqual((x["target_rows"],x["distinct_target_keys"],x["duplicate_order_count"],x["duplicate_extra_rows"]),
                         (1000,500,500,500))
        self.assertEqual(x["confirmed_extra_sales_value"],"50000.00")
        self.assertTrue(x["all_duplicate_values_confirmed"])

    def test_04_payment_exact_totals_and_references(self):
        out=self.analyze()
        x=by_id(out,3)["metrics"]
        self.assertEqual((x["assumed_paid_orders"],x["successful_payment_rows"],x["distinct_orders_with_success"]),
                         (500,491,490))
        self.assertEqual((x["expected_total"],x["received_total"],x["expected_minus_received"]),
                         ("50000.00","49080.00","920.00"))
        self.assertEqual((x["positive_shortfall"],x["excess_received"]),("1020.00","100.00"))
        self.assertEqual(x["missing_order_ids"],[str(i) for i in range(491,501)])
        self.assertEqual(x["multiple_capture_order_ids"],["490"])
        self.assertEqual(x["repeated_payment_id_count"],0)
        self.assertEqual(x["single_capture_amount_mismatch_order_ids"],["1"])
        self.assertEqual(x["affected_orders"],12)
        ledger=out["evidence_tables"]["payment_reconciliation"]
        self.assertEqual(len(ledger),500)
        self.assertEqual(sum(Decimal(z["variance"]) for z in ledger),Decimal("920.00"))

    def test_05_schema_rename_candidate(self):
        x=by_id(self.analyze(),4)["metrics"]
        self.assertEqual((x["missing_columns"],x["added_columns"],x["possible_rename"],x["schema_difference_count"]),
                         (["quantity"],["qty"],"quantity -> qty",2))
        self.assertEqual(x["rows_at_risk"],500)

    def test_06_late_watermark_boundary(self):
        x=by_id(self.analyze(),5)["metrics"]
        self.assertEqual(x["late_order_ids"],["1","2","3","4","5"])
        self.assertEqual(x["late_order_value_at_risk"],"500.00")
        self.assertEqual(x["projected_on_time_rows"],495)
        def change(c,rows):
            rows[0]["order_date"]="2026-12-24"  # equality is not strictly older
            return c,rows
        rewrite(self.root/"orders_batch.csv",change)
        x=by_id(self.analyze(),5)["metrics"]
        self.assertEqual(x["late_record_count"],4)

    def test_07_quality_union_and_breach(self):
        x=by_id(self.analyze(),6)["metrics"]
        self.assertEqual((x["checked_rows"],x["failed_rows"],x["accepted_candidate_rows"]),(500,15,485))
        self.assertEqual((x["failure_rate_pct"],x["threshold_pct"],x["breach_percentage_points"]),
                         ("3.0000","2.0000","1.0000"))
        self.assertTrue(x["threshold_breached"])
        self.assertEqual(x["disposition"],"HOLD_BATCH")
        def change(c,rows):
            rows[0]["product_id"]="999"  # same invalid row: count once
            rows[0]["order_date"]="not-a-date"
            rows[20]["customer_id"]=""    # different invalid row
            return c,rows
        rewrite(self.root/"quality.csv",change)
        x=by_id(self.analyze(),6)["metrics"]
        self.assertEqual(x["failed_rows"],16)
        self.assertEqual(x["failed_rules"]["MISSING_OR_UNKNOWN_PRODUCT"],1)
        self.assertEqual(x["failed_rules"]["INVALID_DATE"],1)
        self.assertEqual(x["failed_rules"]["MISSING_CUSTOMER_ID"],1)

    def test_08_threshold_equal_and_change(self):
        cfg=self.root/"pipeline_config.json"
        vals=json.loads(cfg.read_text())
        vals["threshold"]=0.03
        cfg.write_text(json.dumps(vals))
        result=by_id(self.analyze(),6)
        self.assertFalse(result["triggered"])
        self.assertEqual(result["metrics"]["disposition"],"QUARANTINE_INVALID_ROWS")
        vals["threshold"]=0.029
        cfg.write_text(json.dumps(vals))
        self.assertTrue(by_id(self.analyze(),6)["triggered"])

    def test_09_no_duplicate_after_dedup(self):
        shutil.copyfile(self.root/"orders_batch.csv",self.root/"retry.csv")
        x=by_id(self.analyze(),2)
        self.assertFalse(x["triggered"])
        self.assertEqual(x["metrics"]["duplicate_extra_rows"],0)
        self.assertEqual(x["severity"],"Low")

    def test_10_conflicting_duplicate_not_valued(self):
        def change(c,rows):
            rows[500]["unit_price"]="200"
            return c,rows
        rewrite(self.root/"retry.csv",change)
        x=by_id(self.analyze(),2)
        self.assertEqual(x["severity"],"Critical")
        self.assertEqual(x["metrics"]["conflicting_order_ids"],["1"])
        self.assertEqual(x["metrics"]["confirmed_extra_sales_value"],"49900.00")
        self.assertFalse(x["metrics"]["all_duplicate_values_confirmed"])

    def test_11_partial_recovered_clear(self):
        shutil.copyfile(self.root/"orders_batch.csv",self.root/"partial.csv")
        def change(c,rows):
            rows[0]["loaded_count"]="500"; rows[0]["status"]="SUCCESS"
            return c,rows
        rewrite(self.root/"pipeline_runs.csv",change)
        x=by_id(self.analyze(),1)
        self.assertFalse(x["triggered"])
        self.assertEqual(x["metrics"]["missing_order_count"],0)
        self.assertEqual(x["severity"],"Low")

    def test_12_type_change_and_add_only(self):
        shutil.copyfile(self.root/"orders_batch.csv",self.root/"drift.csv")
        def change(c,rows):
            rows[0]["quantity"]="bad"
            return c,rows
        rewrite(self.root/"drift.csv",change)
        x=by_id(self.analyze(),4)
        self.assertEqual(x["metrics"]["type_changed_columns"],["quantity"])
        self.assertEqual(x["severity"],"Critical")
        shutil.copyfile(self.root/"orders_batch.csv",self.root/"drift.csv")
        def extra(c,rows):
            for row in rows: row["region"]="south"
            return c+["region"],rows
        rewrite(self.root/"drift.csv",extra)
        x=by_id(self.analyze(),4)
        self.assertEqual(x["metrics"]["added_columns"],["region"])
        self.assertEqual(x["severity"],"Medium")

    def test_13_payment_exact_cents_and_orphan_and_reused_id(self):
        def change(c,rows):
            rows[0]["amount"]="80.01"
            rows.append(dict(payment_id="1",order_id="9999",amount="0.03",payment_status="success",
                             payment_time="2026-12-26"))
            rows.append(dict(payment_id="new",order_id="491",amount="100",payment_status="failed",
                             payment_time="2026-12-26"))
            return c,rows
        rewrite(self.root/"payments_batch.csv",change)
        x=by_id(self.analyze(),3)["metrics"]
        self.assertEqual(x["expected_minus_received"],"919.96")
        self.assertEqual(x["orphan_order_ids"],["9999"])
        self.assertEqual(x["repeated_payment_ids"],["1"])
        self.assertIn("491",x["missing_order_ids"])

    def test_14_payment_balanced_clear(self):
        def change(c,rows):
            return c,[dict(payment_id=str(i),order_id=str(i),amount="100",payment_status="success",
                           payment_time="2026-12-26") for i in range(1,501)]
        rewrite(self.root/"payments_batch.csv",change)
        x=by_id(self.analyze(),3)
        self.assertFalse(x["triggered"])
        self.assertEqual(x["metrics"]["expected_minus_received"],"0.00")

    def test_15_missing_evidence_is_not_fabricated(self):
        (self.root/"partial.csv").unlink()
        out=self.analyze()
        x=by_id(out,1)
        self.assertEqual(x["status"],"NEEDS_INVESTIGATION")
        self.assertIsNone(x["affected_records"])
        self.assertEqual(out["incident_count"],5)

    def test_16_metadata_disagreement_flagged(self):
        def change(c,rows):
            rows[0]["loaded_count"]="400"
            return c,rows
        rewrite(self.root/"pipeline_runs.csv",change)
        x=by_id(self.analyze(),1)
        self.assertFalse(x["metrics"]["metadata_matches_snapshot"])
        self.assertEqual(x["status"],"NEEDS_INVESTIGATION")

    def test_17_raw_unchanged_and_reports(self):
        before=digest_tree(self.root)
        out=self.analyze()
        folder=Path(self.tmp.name)/"reports"
        folder = r.write_reports(out,folder, input_dir=self.root)
        self.assertEqual(before,digest_tree(self.root))
        self.assertEqual(len(list(folder.iterdir())),8)
        self.assertEqual(json.loads((folder/"incident_report.json").read_text())["incident_count"],6)
        with (folder/"payment_reconciliation.csv").open(newline="") as f:
            self.assertEqual(len(list(csv.DictReader(f))),500)

    def test_18_schema_valid_clear(self):
        shutil.copyfile(self.root/"orders_batch.csv",self.root/"drift.csv")
        x=by_id(self.analyze(),4)
        self.assertFalse(x["triggered"])
        self.assertEqual(x["metrics"]["schema_difference_count"],0)


    # Regression tests for all 14 Sourcery findings.
    def test_19_missing_malformed_config_isolated(self):
        cfg=self.root/"pipeline_config.json"
        cfg.unlink()
        for content in (None,"{broken","[]"):
            if content is not None:
                cfg.write_text(content)
            out=self.analyze()
            self.assertEqual(out["incident_count"],4)
            self.assertEqual(out["needs_investigation_count"],2)
            self.assertEqual(by_id(out,1)["metrics"]["missing_order_count"],180)

    def test_20_sidecar_failures_preserve_independent_findings(self):
        for file in ("pipeline_tasks.csv","pipeline_logs.csv","data_quality_results.csv"):
            (self.root/file).unlink()
        out=self.analyze()
        self.assertEqual(out["incident_count"],6)
        self.assertEqual(out["needs_investigation_count"],2)
        self.assertIn("logs",by_id(out,3)["run_evidence"]["evidence_errors"])
        self.assertEqual(by_id(out,3)["metrics"]["expected_minus_received"],"920.00")
        self.assertEqual(by_id(out,1)["status"],"NEEDS_INVESTIGATION")
        self.assertEqual(by_id(out,6)["status"],"NEEDS_INVESTIGATION")

    def test_21_contradictory_task_and_quality_evidence(self):
        def task(c,rows):
            rows[0]["task_status"]="SUCCESS"
            return c,rows
        def quality(c,rows):
            rows[-1]["failed_count"]="0"
            rows[-1]["status"]="PASS"
            return c,rows
        rewrite(self.root/"pipeline_tasks.csv",task)
        rewrite(self.root/"data_quality_results.csv",quality)
        out=self.analyze()
        self.assertFalse(by_id(out,1)["metrics"]["task_matches_snapshot"])
        self.assertEqual(by_id(out,1)["status"],"NEEDS_INVESTIGATION")
        self.assertEqual(by_id(out,6)["metrics"]["failed_rows"],15)
        self.assertEqual(by_id(out,6)["status"],"NEEDS_INVESTIGATION")

    def test_22_nonmissing_partial_affected_union(self):
        shutil.copyfile(self.root/"orders_batch.csv",self.root/"partial.csv")
        def change(c,rows):
            rows[0]["unit_price"]="101"
            rows.append(dict(rows[1]))
            rows.append(dict(rows[2],order_id="9999"))
            return c,rows
        rewrite(self.root/"partial.csv",change)
        x=by_id(self.analyze(),1)
        self.assertEqual(x["metrics"]["missing_order_count"],0)
        self.assertEqual(x["affected_records"],3)

    def test_23_partial_report_write_preserves_prior_generation(self):
        out=self.analyze()
        folder=Path(self.tmp.name)/"reports"
        previous=r.write_reports(out,folder,input_dir=self.root)
        before=digest_tree(previous)
        actual=r.write_csv
        def fail(path,rows,columns):
            if path.name=="payment_reconciliation.csv":
                raise OSError("simulated failure")
            return actual(path,rows,columns)
        with patch.object(r,"write_csv",side_effect=fail):
            with self.assertRaises(OSError):
                r.write_reports(out,folder,input_dir=self.root)
        self.assertEqual(list(folder.iterdir()),[previous])
        self.assertEqual(digest_tree(previous),before)

    def test_24_concurrent_report_generations(self):
        first=self.analyze()
        second=json.loads(json.dumps(first))
        first["batch_id"]="first"
        second["batch_id"]="second"
        folder=Path(self.tmp.name)/"reports"
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(r.write_reports,x,folder,input_dir=self.root) for x in (first,second)]
            runs=[f.result() for f in futures]
        self.assertNotEqual(*runs)
        for run,label in zip(runs,("first","second")):
            self.assertEqual(len(list(run.iterdir())),8)
            self.assertEqual(json.loads((run/"incident_report.json").read_text())["batch_id"],label)

    def test_25_frozen_snapshot_between_rules(self):
        original=r.partial
        def mutate(root,ctx):
            out=original(root,ctx)
            def change(c,rows):
                rows[0]["unit_price"]="999"
                return c,rows
            rewrite(self.root/"orders_batch.csv",change)
            return out
        with patch.object(r,"partial",side_effect=mutate):
            out=self.analyze()
        self.assertEqual(by_id(out,2)["metrics"]["confirmed_extra_sales_value"],"50000.00")
        self.assertEqual(by_id(out,3)["metrics"]["expected_total"],"50000.00")

    def test_26_detect_change_while_capturing(self):
        original=Path.read_bytes
        reads=0
        def changing(path):
            nonlocal reads
            value=original(path)
            if path == self.root/"orders_batch.csv":
                reads+=1
                if reads==2:
                    return value+b"changed"
            return value
        with patch.object(Path,"read_bytes",changing):
            out=self.analyze()
        self.assertEqual(out["needs_investigation_count"],6)
        self.assertEqual(out["incident_count"],0)

    def test_27_schema_range_and_precision(self):
        self.assertEqual(r.infer_type(["9223372036854775807"]),"int64")
        self.assertNotEqual(r.infer_type(["9223372036854775808"]),"int64")
        self.assertNotEqual(r.infer_type(["1e999"]),"float64")
        self.assertNotEqual(r.infer_type(["1e-999"]),"float64")
        self.assertNotEqual(r.infer_type(["1.234567890123456789"]),"float64")
        self.assertEqual(r.infer_type(["0.1","1.25"]),"float64")
        shutil.copyfile(self.root/"orders_batch.csv",self.root/"drift.csv")
        def change(c,rows):
            rows[0]["quantity"]="9223372036854775808"
            return c,rows
        rewrite(self.root/"drift.csv",change)
        self.assertIn("quantity",by_id(self.analyze(),4)["metrics"]["type_changed_columns"])

    def test_28_spreadsheet_formula_neutralized(self):
        def change(c,rows):
            rows[0]["source_system"]="=1+1"
            return c,rows
        rewrite(self.root/"quality.csv",change)
        out=self.analyze()
        folder=r.write_reports(out,Path(self.tmp.name)/"reports")
        _,rows=csv_data(folder/"quality_failed_rows.csv")
        self.assertEqual(rows[0]["source_system"],"'=1+1")
        self.assertEqual(out["evidence_tables"]["quality_failed_rows"][0]["source_system"],"=1+1")
        for value in ("+1+2","-1+2","@SUM(A1)","  =1+1","\t=1+1","\ufeff=1+1"):
            self.assertEqual(r.spreadsheet_cell(value),"'"+value)
        self.assertEqual(r.spreadsheet_cell("-1"),"-1")

    def test_29_symlink_protects_raw_input(self):
        folder=Path(self.tmp.name)/"reports"
        folder.mkdir()
        target=self.root/"orders_batch.csv"
        before=target.read_bytes()
        link=folder/"incident_report.json"
        try:
            link.symlink_to(target)
        except (OSError,NotImplementedError):
            self.skipTest("OS disallows symlinks (may require Windows Developer Mode/admin)")
        with self.assertRaises(ValueError):
            r.write_reports(self.analyze(),folder,input_dir=self.root)
        self.assertEqual(target.read_bytes(),before)
        self.assertTrue(link.is_symlink())

    def test_30_unknown_payment_status_not_confirmed_missing(self):
        def change(c,rows):
            rows[0]["payment_status"]="settled"
            return c,rows
        rewrite(self.root/"payments_batch.csv",change)
        out=self.analyze()
        x=by_id(out,3)
        self.assertEqual(x["status"],"NEEDS_INVESTIGATION")
        self.assertIsNone(x["financial_impact_magnitude"])
        self.assertTrue(x["metrics"]["totals_provisional"])
        self.assertNotIn("1",x["metrics"]["missing_order_ids"])
        self.assertEqual(x["metrics"]["unrecognized_status_order_ids"],["1"])

    def test_31_large_monetary_values_exact(self):
        price="123456789012345678901234567890123456789.12"
        cents=int(price.replace(".",""))
        row=dict(quantity="12345678901234567890",unit_price=price,discount="0.01")
        exact=cents*int(row["quantity"])-1
        self.assertEqual(r.line_value(row),exact)
        self.assertEqual(r.rendered_cents(r.money(exact)),exact)
        def change(c,rows):
            rows[0]["unit_price"]=price
            return c,rows
        rewrite(self.root/"orders_batch.csv",change)
        x=by_id(self.analyze(),3)
        self.assertEqual(r.rendered_cents(x["metrics"]["expected_total"]),cents+499*10000)
        self.assertEqual(r.rendered_cents(x["metrics"]["expected_minus_received"]),cents+499*10000-4908000)

    def test_32_unknown_schema_type_alongside_drift(self):
        def change(c,rows):
            for row in rows: row["unit_price"]=""
            return c,rows
        rewrite(self.root/"drift.csv",change)
        x=by_id(self.analyze(),4)
        self.assertTrue(x["triggered"])
        self.assertEqual(x["status"],"NEEDS_INVESTIGATION")
        self.assertIn("unit_price",x["metrics"]["unverified_type_columns"])

    def test_33_extra_payload_columns_do_not_mimic_drift(self):
        for file in ("partial.csv","retry.csv"):
            def extra(c,rows):
                for i,row in enumerate(rows): row["trace_id"]=str(i)
                return c+["trace_id"],rows
            rewrite(self.root/file,extra)
        out=self.analyze()
        self.assertEqual(by_id(out,1)["metrics"]["mismatched_payload_count"],0)
        self.assertEqual(by_id(out,2)["metrics"]["conflicting_duplicate_keys"],0)
        self.assertEqual(by_id(out,2)["metrics"]["confirmed_extra_sales_value"],"50000.00")

    def test_34_terminal_controls_visible_not_executable(self):
        def change(c,rows):
            rows[0]["message"]="hello\x1b[2J\x1b]0;fake\x07\nspoof"
            return c,rows
        rewrite(self.root/"pipeline_logs.csv",change)
        stdout=io.StringIO()
        with patch.object(sys,"argv",["reliability.py","--input",str(self.root),"--output",
                                      str(Path(self.tmp.name)/"reports"),"--incident","INC-01"]):
            with redirect_stdout(stdout):
                self.assertEqual(r.main(),0)
        out=stdout.getvalue()
        self.assertNotIn("\x1b",out)
        self.assertNotIn("\x07",out)
        self.assertNotIn("\nspoof",out)
        self.assertIn(r"\u001b",out)

    def test_35_malformed_sidecar_and_input_path_guard(self):
        (self.root/"pipeline_tasks.csv").write_text("run_id,task_name\n1,load\n")
        out=self.analyze()
        self.assertEqual(out["incident_count"],6)
        self.assertEqual(by_id(out,1)["status"],"NEEDS_INVESTIGATION")
        before=digest_tree(self.root)
        with self.assertRaises(ValueError):
            r.write_reports(out,self.root/"reports",input_dir=self.root)
        self.assertEqual(before,digest_tree(self.root))


if __name__=="__main__":
    unittest.main(verbosity=2)

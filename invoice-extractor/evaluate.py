"""
Evaluate the invoice extraction + validation pipeline across all 15 sample invoices
in sample_invoices/ against ground_truth.json and write evaluation_report.json.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

from extractor import InvoiceData, extract_invoice, resolve_api_key
from validator import validate_invoice

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_DIR = BASE_DIR / "sample_invoices"
GROUND_TRUTH_PATH = SAMPLE_DIR / "ground_truth.json"
REPORT_PATH = BASE_DIR / "evaluation_report.json"


def _norm_str(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val)).strip().lower()


def _num_match(a: Any, b: Any, tol: float = 0.01) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) <= tol


def _line_items_match(pred: InvoiceData, gt_items: List[Dict[str, Any]]) -> bool:
    if len(pred.line_items) != len(gt_items):
        return False
    for p_item, g_item in zip(pred.line_items, gt_items):
        if _norm_str(p_item.description) != _norm_str(g_item["description"]):
            return False
        if not _num_match(p_item.quantity, g_item["quantity"], tol=0.01):
            return False
        if not _num_match(p_item.amount, g_item["amount"], tol=0.01):
            return False
    return True


def run_evaluation() -> Dict[str, Any]:
    manifest = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    samples = manifest["samples"]
    api_key = resolve_api_key()
    mode_expected = "gemini" if api_key else "fallback"

    layout_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"matched": 0, "total": 0, "invoices": 0})
    per_sample_results: List[Dict[str, Any]] = []

    total_fields_matched = 0
    total_fields_evaluated = 0
    mismatch_tp = 0
    mismatch_fp = 0
    mismatch_fn = 0
    mismatch_tn = 0

    for sample in samples:
        file_path = SAMPLE_DIR / sample["file"]
        file_bytes = file_path.read_bytes()
        outcome = extract_invoice(file_bytes=file_bytes, filename=sample["file"])
        pred = outcome.data
        val = validate_invoice(pred)
        gt = sample["ground_truth"]

        field_checks = {
            "vendor": _norm_str(pred.vendor) == _norm_str(gt["vendor"]),
            "invoice_number": _norm_str(pred.invoice_number) == _norm_str(gt["invoice_number"]),
            "date": _norm_str(pred.date) == _norm_str(gt["date"]),
            "line_items": _line_items_match(pred, gt["line_items"]),
            "tax": _num_match(pred.tax, gt["tax"]),
            "total": _num_match(pred.total, gt["total"]),
        }

        matched_count = sum(1 for ok in field_checks.values() if ok)
        total_count = len(field_checks)
        total_fields_matched += matched_count
        total_fields_evaluated += total_count

        layout = sample["layout"]
        layout_stats[layout]["matched"] += matched_count
        layout_stats[layout]["total"] += total_count
        layout_stats[layout]["invoices"] += 1

        expected_mismatch = bool(sample["math_mismatch"])
        detected_mismatch = not val.sum_check_passed
        if expected_mismatch and detected_mismatch:
            mismatch_tp += 1
        elif not expected_mismatch and detected_mismatch:
            mismatch_fp += 1
        elif expected_mismatch and not detected_mismatch:
            mismatch_fn += 1
        else:
            mismatch_tn += 1

        per_sample_results.append(
            {
                "id": sample["id"],
                "file": sample["file"],
                "layout": layout,
                "parser_used": outcome.parse_result.parser_used,
                "mode_used": outcome.mode_used,
                "fields_matched": matched_count,
                "fields_total": total_count,
                "accuracy_pct": round(100.0 * matched_count / total_count, 2),
                "field_checks": field_checks,
                "expected_math_mismatch": expected_mismatch,
                "detected_math_mismatch": detected_mismatch,
                "confidence": val.confidence,
                "validation_warnings": val.warnings,
                "extracted": pred.model_dump(),
            }
        )

    # Also verify Sample 1 companion PNG if present
    companion_check: Dict[str, Any] = {}
    first_sample = samples[0]
    if first_sample.get("companion_png"):
        png_name = first_sample["companion_png"]
        png_outcome = extract_invoice(
            file_bytes=(SAMPLE_DIR / png_name).read_bytes(),
            filename=png_name,
        )
        png_val = validate_invoice(png_outcome.data)
        gt0 = first_sample["ground_truth"]
        companion_check = {
            "file": png_name,
            "parser_used": png_outcome.parse_result.parser_used,
            "mode_used": png_outcome.mode_used,
            "detected_math_mismatch": not png_val.sum_check_passed,
            "confidence": png_val.confidence,
            "vendor_match": _norm_str(png_outcome.data.vendor) == _norm_str(gt0["vendor"]),
            "total_match": _num_match(png_outcome.data.total, gt0["total"]),
        }

    overall_accuracy = round(100.0 * total_fields_matched / total_fields_evaluated, 2)
    per_layout_summary = {
        layout: {
            "invoices": stats["invoices"],
            "fields_matched": stats["matched"],
            "fields_total": stats["total"],
            "accuracy_pct": round(100.0 * stats["matched"] / stats["total"], 2),
        }
        for layout, stats in layout_stats.items()
    }

    report = {
        "mode": mode_expected,
        "total_invoices": len(samples),
        "total_layouts": len(per_layout_summary),
        "overall_field_accuracy_pct": overall_accuracy,
        "total_fields_matched": total_fields_matched,
        "total_fields_evaluated": total_fields_evaluated,
        "math_mismatch_detection": {
            "true_positives": mismatch_tp,
            "false_positives": mismatch_fp,
            "false_negatives": mismatch_fn,
            "true_negatives": mismatch_tn,
            "accuracy_pct": round(
                100.0 * (mismatch_tp + mismatch_tn) / len(samples), 2
            ),
        },
        "per_layout_accuracy": per_layout_summary,
        "companion_png_check": companion_check,
        "results": per_sample_results,
    }

    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    report = run_evaluation()
    print(f"Extraction Mode: {report['mode']}")
    print(
        f"Overall Field-Level Accuracy: {report['overall_field_accuracy_pct']}% "
        f"({report['total_fields_matched']}/{report['total_fields_evaluated']} fields across "
        f"{report['total_invoices']} invoices / {report['total_layouts']} layouts)"
    )
    print(
        f"Math Mismatch Flagging Accuracy: "
        f"{report['math_mismatch_detection']['accuracy_pct']}% "
        f"(TP={report['math_mismatch_detection']['true_positives']}, "
        f"FP={report['math_mismatch_detection']['false_positives']}, "
        f"FN={report['math_mismatch_detection']['false_negatives']}, "
        f"TN={report['math_mismatch_detection']['true_negatives']})"
    )
    print("\nPer-Layout Accuracy:")
    for layout, stats in report["per_layout_accuracy"].items():
        print(
            f"  - {layout}: {stats['accuracy_pct']}% "
            f"({stats['fields_matched']}/{stats['fields_total']})"
        )
    print("\nPer-Sample Summary:")
    for r in report["results"]:
        failed = [k for k, v in r["field_checks"].items() if not v]
        status = "OK" if not failed else f"FAIL({','.join(failed)})"
        print(
            f"  - {r['file']}: {r['accuracy_pct']}% | {status} | "
            f"mismatch_expected={r['expected_math_mismatch']} detected={r['detected_math_mismatch']} | "
            f"confidence={r['confidence']}"
        )
    print(f"\nSaved report to {REPORT_PATH}")

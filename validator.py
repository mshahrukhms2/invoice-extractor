"""
Rule-Based Validation Layer for Extracted Invoice Data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Literal, Optional

from extractor import InvoiceData

ConfidenceLevel = Literal["HIGH", "MEDIUM", "LOW (Needs Review)"]


@dataclass
class ValidationResult:
    is_valid: bool
    confidence: ConfidenceLevel
    calculated_total: float
    extracted_total: Optional[float]
    discrepancy: Optional[float]
    sum_check_passed: bool
    date_check_passed: bool
    missing_fields: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    checks_passed: int = 0
    checks_total: int = 3


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_valid_iso_date(date_str: Optional[str]) -> bool:
    if not date_str or not _DATE_RE.match(date_str.strip()):
        return False
    try:
        datetime.strptime(date_str.strip(), "%Y-%m-%d")
        return True
    except ValueError:
        return False


def validate_invoice(invoice: InvoiceData, tolerance: float = 0.01) -> ValidationResult:
    """
    Validate extracted InvoiceData against deterministic accounting & completeness rules:
      1. Sum Check: sum(line_items.amount) + tax == total (within tolerance)
      2. Date Format Check: YYYY-MM-DD valid calendar date
      3. Missing Fields Check: vendor, invoice_number, date, line_items, total
      4. Confidence Flag: HIGH, MEDIUM, or LOW (Needs Review)
    """
    warnings: List[str] = []

    items_sum = sum(item.amount for item in invoice.line_items)
    calculated_total = round(items_sum + (invoice.tax or 0.0), 2)

    # 1. Sum Check
    if invoice.total is None:
        sum_check_passed = False
        discrepancy = None
        warnings.append(
            f"Total is missing (items plus tax = {calculated_total:.2f}) — Flagged for human review before export"
        )
    else:
        discrepancy = round(invoice.total - calculated_total, 2)
        if abs(discrepancy) > tolerance:
            sum_check_passed = False
            warnings.append(
                f"Mismatch: items plus tax = {calculated_total:.2f}, "
                f"total reads {invoice.total:.2f} — Flagged for human review before export"
            )
        else:
            sum_check_passed = True

    # 2. Date Format Check
    date_check_passed = _is_valid_iso_date(invoice.date)
    if not invoice.date:
        warnings.append("Missing invoice date (expected YYYY-MM-DD format)")
    elif not date_check_passed:
        warnings.append(
            f"Invalid date format '{invoice.date}' — expected valid YYYY-MM-DD"
        )

    # 3. Missing Fields Check
    missing_fields: List[str] = []
    if not invoice.vendor or not invoice.vendor.strip():
        missing_fields.append("vendor")
    if not invoice.invoice_number or not invoice.invoice_number.strip():
        missing_fields.append("invoice_number")
    if not invoice.date or not invoice.date.strip():
        missing_fields.append("date")
    if not invoice.line_items:
        missing_fields.append("line_items")
    if invoice.total is None:
        missing_fields.append("total")

    if missing_fields:
        warnings.append(f"Missing required field(s): {', '.join(missing_fields)}")

    missing_check_passed = len(missing_fields) == 0

    checks_passed = int(sum_check_passed) + int(date_check_passed) + int(missing_check_passed)
    checks_total = 3

    # 4. Confidence Flag
    if (
        not sum_check_passed
        or invoice.total is None
        or not invoice.line_items
        or checks_passed <= 1
    ):
        confidence: ConfidenceLevel = "LOW (Needs Review)"
    elif checks_passed == checks_total:
        confidence = "HIGH"
    else:
        confidence = "MEDIUM"

    return ValidationResult(
        is_valid=(checks_passed == checks_total),
        confidence=confidence,
        calculated_total=calculated_total,
        extracted_total=invoice.total,
        discrepancy=discrepancy,
        sum_check_passed=sum_check_passed,
        date_check_passed=date_check_passed,
        missing_fields=missing_fields,
        warnings=warnings,
        checks_passed=checks_passed,
        checks_total=checks_total,
    )

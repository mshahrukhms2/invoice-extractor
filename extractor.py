"""
Invoice & Receipt Local Parsing + Structured Extraction (Gemini & Smart Fallback).
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, List, Literal, Optional, Tuple

from dotenv import load_dotenv
from PIL import Image
from pydantic import BaseModel, Field, field_validator

load_dotenv()


# ---------------------------------------------------------------------------
# Pydantic Schema (Strict JSON Output)
# ---------------------------------------------------------------------------

def _coerce_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        cleaned = re.sub(r"^[$€£₹]\s*", "", cleaned)
        if not cleaned:
            return default
        return float(cleaned)
    raise ValueError(f"Cannot parse float from {value!r}")


class LineItem(BaseModel):
    description: str = Field(..., description="Item or service description")
    quantity: float = Field(default=1.0, description="Quantity of items or hours")
    unit_price: Optional[float] = Field(default=None, description="Price per unit, if available")
    amount: float = Field(..., description="Line total amount")

    @field_validator("description", mode="before")
    @classmethod
    def _clean_description(cls, v: Any) -> str:
        if v is None:
            raise ValueError("LineItem description cannot be None")
        text = re.sub(r"\s+", " ", str(v)).strip(" -•*\t")
        if not text:
            raise ValueError("LineItem description cannot be empty")
        return text

    @field_validator("quantity", mode="before")
    @classmethod
    def _parse_quantity(cls, v: Any) -> float:
        res = _coerce_float(v, default=1.0)
        return res if res is not None and res > 0 else 1.0

    @field_validator("unit_price", mode="before")
    @classmethod
    def _parse_unit_price(cls, v: Any) -> Optional[float]:
        return _coerce_float(v, default=None)

    @field_validator("amount", mode="before")
    @classmethod
    def _parse_amount(cls, v: Any) -> float:
        res = _coerce_float(v, default=None)
        if res is None:
            raise ValueError("LineItem amount is required")
        return round(res, 2)


class InvoiceData(BaseModel):
    vendor: Optional[str] = Field(default=None, description="Vendor or merchant name")
    invoice_number: Optional[str] = Field(default=None, description="Invoice or receipt identifier")
    date: Optional[str] = Field(default=None, description="Invoice date in YYYY-MM-DD format")
    line_items: List[LineItem] = Field(default_factory=list, description="Extracted line items")
    tax: float = Field(default=0.0, description="Total tax amount")
    total: Optional[float] = Field(default=None, description="Grand total printed on invoice")

    @field_validator("vendor", "invoice_number", "date", mode="before")
    @classmethod
    def _clean_optional_str(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        s = re.sub(r"\s+", " ", str(v)).strip()
        return s if s else None

    @field_validator("tax", mode="before")
    @classmethod
    def _parse_tax(cls, v: Any) -> float:
        res = _coerce_float(v, default=0.0)
        val = round(res if res is not None else 0.0, 2)
        if val < 0:
            raise ValueError("Tax cannot be negative")
        return val

    @field_validator("total", mode="before")
    @classmethod
    def _parse_total(cls, v: Any) -> Optional[float]:
        res = _coerce_float(v, default=None)
        return round(res, 2) if res is not None else None


# ---------------------------------------------------------------------------
# Local File Parsing (PDF, Image, Text)
# ---------------------------------------------------------------------------

@dataclass
class LocalParseResult:
    raw_text: str
    source_type: Literal["text", "pdf", "image"]
    parser_used: str
    warnings: List[str] = field(default_factory=list)
    image_bytes: Optional[bytes] = None
    mime_type: Optional[str] = None


def _extract_text_from_pdf(file_bytes: bytes) -> Tuple[str, str, List[str]]:
    warnings: List[str] = []

    # Primary: pdfplumber
    try:
        import pdfplumber

        pages_text: List[str] = []
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                if text.strip():
                    pages_text.append(text)
        combined = "\n".join(pages_text).strip()
        if combined:
            return combined, "pdfplumber", warnings
    except Exception as exc:
        warnings.append(f"pdfplumber warning: {exc}")

    # Secondary: pypdf
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(file_bytes))
        pages_text = [(page.extract_text() or "") for page in reader.pages]
        combined = "\n".join(t for t in pages_text if t.strip()).strip()
        if combined:
            return combined, "pypdf", warnings
    except Exception as exc:
        warnings.append(f"pypdf warning: {exc}")

    warnings.append("Could not extract embedded text from PDF (may be a scanned image PDF).")
    return "", "pdf_empty", warnings


def _is_tesseract_available() -> bool:
    if shutil.which("tesseract"):
        return True
    common_paths = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    return any(os.path.exists(p) for p in common_paths)


def _extract_text_from_image(file_bytes: bytes) -> Tuple[str, str, List[str]]:
    warnings: List[str] = []
    img = Image.open(io.BytesIO(file_bytes))

    # Primary: pytesseract if binary is installed
    try:
        import pytesseract

        if not shutil.which("tesseract"):
            for candidate in (
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            ):
                if os.path.exists(candidate):
                    pytesseract.pytesseract.tesseract_cmd = candidate
                    break

        if _is_tesseract_available():
            ocr_text = pytesseract.image_to_string(img)
            if ocr_text and ocr_text.strip():
                return ocr_text.strip(), "pytesseract", warnings
    except Exception as exc:
        warnings.append(f"Tesseract OCR unavailable ({exc}); switching to safe image fallback.")

    # Safe fallback when Tesseract binary is not installed on Windows:
    # Check standard PNG text chunks / metadata (Description, invoice_text, Comment)
    for key in ("invoice_text", "Description", "description", "Comment", "comment"):
        meta_val = img.info.get(key)
        if isinstance(meta_val, str) and meta_val.strip():
            warnings.append(
                "Tesseract binary not found; extracted embedded image text metadata via Pillow fallback."
            )
            return meta_val.strip(), "pillow_metadata_fallback", warnings

    warnings.append(
        "Tesseract OCR binary is not installed on this system. "
        "Enter a Gemini API key in the sidebar for multimodal image extraction, or paste the invoice text."
    )
    return "", "pillow_no_ocr", warnings


def parse_local_input(
    *,
    file_bytes: Optional[bytes] = None,
    filename: Optional[str] = None,
    raw_text: Optional[str] = None,
) -> LocalParseResult:
    """Parse uploaded PDF/image/text or pasted text locally before LLM/heuristic extraction."""
    if raw_text is not None and file_bytes is None:
        return LocalParseResult(
            raw_text=raw_text.strip(),
            source_type="text",
            parser_used="plain_text",
        )

    if file_bytes is None:
        return LocalParseResult(raw_text="", source_type="text", parser_used="empty")

    ext = os.path.splitext(filename or "")[1].lower()
    if ext == ".pdf":
        text, parser, warnings = _extract_text_from_pdf(file_bytes)
        return LocalParseResult(
            raw_text=text,
            source_type="pdf",
            parser_used=parser,
            warnings=warnings,
        )

    if ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
        mime = "image/png" if ext == ".png" else "image/jpeg"
        text, parser, warnings = _extract_text_from_image(file_bytes)
        return LocalParseResult(
            raw_text=text,
            source_type="image",
            parser_used=parser,
            warnings=warnings,
            image_bytes=file_bytes,
            mime_type=mime,
        )

    # Default to UTF-8 text file (.txt, .csv, etc.)
    decoded = file_bytes.decode("utf-8", errors="replace").strip()
    return LocalParseResult(
        raw_text=decoded,
        source_type="text",
        parser_used="text_file",
    )


# ---------------------------------------------------------------------------
# Date Normalization Helper
# ---------------------------------------------------------------------------

_MONTH_PATTERN = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)


def _normalize_date_str(candidate: str) -> str:
    s = candidate.strip().rstrip(".,;")
    # Already YYYY-MM-DD or YYYY/MM/DD
    m = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return datetime(y, mo, d).strftime("%Y-%m-%d")
        except ValueError:
            return s  # Preserve invalid date so validator flags it

    # Try common formats
    for fmt in (
        "%m/%d/%Y",
        "%m-%d-%Y",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%b %d %Y",
        "%B %d %Y",
        "%d %b %Y",
        "%d %B %Y",
    ):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return s


# ---------------------------------------------------------------------------
# Built-in Smart Offline Heuristic / Regex Parser
# ---------------------------------------------------------------------------

_MONEY_RE = r"[$€£₹]?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"

_SKIP_VENDOR_PATTERNS = re.compile(
    r"^(?:invoice|tax\s+invoice|receipt|sales\s+receipt|bill|statement|"
    r"payment\s+receipt|official\s+receipt|original|copy|page\s+\d+|[-=_*]{3,})$",
    re.IGNORECASE,
)

_SUMMARY_LINE_RE = re.compile(
    r"^(?:sub\s*-?\s*total|subtotal|tax(?:es)?|sales\s+tax|state\s+tax|city\s+tax|"
    r"local\s+tax|vat|gst|cgst|sgst|hst|total\s+tax|grand\s+total|total\s+due|"
    r"amount\s+due|balance\s+due|total\s+billed|total|payment|paid|change|balance|"
    r"discount|notes?|terms?|thank\s+you|bill\s+to|ship\s+to|sold\s+to)\b",
    re.IGNORECASE,
)


def _to_float(num_str: str) -> float:
    return round(float(num_str.replace(",", "").strip()), 2)


def _extract_vendor(lines: List[str], full_text: str) -> Optional[str]:
    # 1. Explicit label
    labeled = re.search(
        r"(?im)^(?:vendor|from|billed\s+by|merchant|company|supplier|seller|issued\s+by)\s*[:\-]\s*(.+)$",
        full_text,
    )
    if labeled:
        val = labeled.group(1).strip()
        # Strip trailing metadata if on same line
        val = re.split(r"\s{2,}|\s*\|\s*|(?:\s+(?:Invoice|Inv|Receipt|Date)\b)", val, maxsplit=1)[0]
        if val:
            return val.strip(" .,-")

    # 2. Informal prose: "invoice from X", "receipt from X", "billed by X", "from X ("
    prose = re.search(
        r"(?i)\b(?:invoice|receipt|bill|statement|order)\s+(?:from|by)\s+"
        r"([A-Z][A-Za-z0-9&.,' \-]{2,50}?)(?=\s*(?:\(|ref\b|#|inv\b|dated\b|on\s+\d|,|\.\s|$))",
        full_text,
    )
    if prose:
        return prose.group(1).strip(" .,-")

    # 3. Top header heuristic
    for line in lines[:8]:
        cleaned = line.strip()
        if not cleaned or _SKIP_VENDOR_PATTERNS.match(cleaned):
            continue
        if re.match(r"^(?:invoice|inv|receipt|bill|date|to|bill\s+to|attn)\s*[:#]", cleaned, re.I):
            continue
        if re.match(r"^\d{1,5}\s+[A-Za-z]", cleaned):  # Street address
            continue
        if re.match(r"^[\d\s\-()+]{7,}$", cleaned):  # Phone number
            continue
        # Remove trailing "INVOICE" tag if formatted like "Apex Cloud Solutions   INVOICE"
        cleaned = re.sub(r"\s{2,}(?:TAX\s+)?(?:INVOICE|RECEIPT|BILL)\s*$", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*[-|]\s*(?:TAX\s+)?(?:INVOICE|RECEIPT|BILL)\s*$", "", cleaned, flags=re.I)
        if cleaned and not _SKIP_VENDOR_PATTERNS.match(cleaned):
            return cleaned.strip(" |:-")
    return None


def _extract_invoice_number(full_text: str) -> Optional[str]:
    patterns = [
        r"(?i)\b(?:invoice|inv|receipt|rcpt|bill|statement|order)\s*(?:no\.?|number|num|id|#)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-_/]{1,25})",
        r"(?i)\b(?:invoice|inv|receipt|bill)\s*[:#]\s*([A-Z0-9][A-Z0-9\-_/]{1,25})",
        r"(?i)\bref(?:erence)?\s*(?:no\.?|#|:)?\s*([A-Z]{1,6}-\d{2,10}|[A-Z0-9]{2,}-\d{2,})",
        r"\b((?:INV|RCPT|BILL|ORD|REF|DOC)-[A-Z0-9\-]{2,20})\b",
    ]
    for pat in patterns:
        m = re.search(pat, full_text)
        if m:
            val = m.group(1).strip(" .,:;)")
            if val.lower() not in {"date", "total", "number", "no", "invoice"}:
                return val
    return None


def _extract_date(full_text: str) -> Optional[str]:
    date_token = (
        rf"(?:\d{{4}}[-/]\d{{1,2}}[-/]\d{{1,2}}|"
        rf"\d{{1,2}}[-/]\d{{1,2}}[-/]\d{{4}}|"
        rf"{_MONTH_PATTERN}\s+\d{{1,2}},?\s+\d{{4}}|"
        rf"\d{{1,2}}\s+{_MONTH_PATTERN}\s+\d{{4}})"
    )
    # 1. Labeled date
    labeled = re.search(
        rf"(?i)\b(?:invoice\s+date|statement\s+date|billing\s+date|date|dated|issued(?:\s+on)?)\s*[:\-]?\s*({date_token})",
        full_text,
    )
    if labeled:
        return _normalize_date_str(labeled.group(1))

    # 2. Any invalid or unusual labeled date (so validator can flag bad format)
    labeled_any = re.search(
        r"(?im)^(?:invoice\s+date|statement\s+date|date)\s*[:\-]\s*([^\n|]+)$",
        full_text,
    )
    if labeled_any:
        raw_d = labeled_any.group(1).strip()
        if raw_d:
            return _normalize_date_str(raw_d)

    # 3. First date token anywhere
    unlabeled = re.search(rf"\b({date_token})\b", full_text)
    if unlabeled:
        return _normalize_date_str(unlabeled.group(1))
    return None


def _extract_tax(lines: List[str], full_text: str) -> float:
    # 1. Explicit Total Tax summary line takes precedence over individual tax components
    for line in reversed(lines):
        m = re.search(
            rf"(?i)\b(?:total\s+tax(?:es)?|combined\s+tax|tax\s+total)\b[^$\d\n]*?{_MONEY_RE}\s*$",
            line.strip(),
        )
        if m:
            return _to_float(m.group(1))

    # 2. Collect individual tax lines (supports multi-tax invoices)
    tax_sum = 0.0
    found_tax_line = False
    tax_line_re = re.compile(
        rf"(?i)^(?:sales\s+tax|state\s+tax|city\s+tax|local\s+tax|county\s+tax|"
        rf"federal\s+tax|municipal\s+tax|vat|gst|cgst|sgst|igst|hst|tax)"
        rf"(?:\s*\([^)]*\))?\s*[:\-]?\s*{_MONEY_RE}\s*$"
    )
    for line in lines:
        cleaned = line.strip()
        m = tax_line_re.match(cleaned)
        if m:
            tax_sum += _to_float(m.group(1))
            found_tax_line = True
            continue
        # Also match two-column or inline tax labels like "State Tax (6.0%)    $12.00"
        m2 = re.search(
            rf"(?i)\b(?:sales\s+tax|state\s+tax|city\s+tax|local\s+tax|county\s+tax|"
            rf"vat|gst|cgst|sgst|hst|tax)\b(?:\s*\([^)]*\))?\s*[:\-]?\s*{_MONEY_RE}\s*$",
            cleaned,
        )
        if m2 and not re.search(r"(?i)\b(?:before\s+tax|pre-?tax|subtotal|taxable)\b", cleaned):
            tax_sum += _to_float(m2.group(1))
            found_tax_line = True

    if found_tax_line:
        return round(tax_sum, 2)

    # 3. Prose fallback: "tax came to $32.40", "tax of $5.50", "tax: 5.50"
    prose_taxes = re.findall(
        rf"(?i)\b(?:sales\s+tax|state\s+tax|local\s+tax|vat|gst|tax)\b\s*(?:came\s+to|was|is|of|:|=)?\s*{_MONEY_RE}",
        full_text,
    )
    if prose_taxes:
        return round(sum(_to_float(val) for val in prose_taxes), 2)

    return 0.0


def _extract_total(lines: List[str], full_text: str) -> Optional[float]:
    total_line_re = re.compile(
        rf"(?i)^(?:grand\s+total|total\s+due|amount\s+due|balance\s+due|total\s+amount|"
        rf"invoice\s+total|total\s+payable|total)\b(?:\s*\([^)]*\))?\s*[:\-]?\s*{_MONEY_RE}\s*$"
    )
    for line in reversed(lines):
        cleaned = line.strip()
        if re.search(r"(?i)\b(?:sub\s*-?\s*total|subtotal|total\s+tax|total\s+qty|total\s+items)\b", cleaned):
            continue
        m = total_line_re.match(cleaned)
        if m:
            return _to_float(m.group(1))

    # End-of-line total match
    for line in reversed(lines):
        cleaned = line.strip()
        if re.search(r"(?i)\b(?:sub\s*-?\s*total|subtotal|total\s+tax|tax\s+total)\b", cleaned):
            continue
        m = re.search(
            rf"(?i)\b(?:grand\s+total|total\s+due|amount\s+due|balance\s+due|total\s+billed|total)\b[^$\d\n]{{0,20}}{_MONEY_RE}\s*$",
            cleaned,
        )
        if m:
            return _to_float(m.group(1))

    # Prose fallback: "total billed is $437.40" or "total came to 62.00"
    prose = re.search(
        rf"(?i)\b(?:grand\s+total|total\s+due|total\s+billed|total\s+reads|total)\b\s*(?:is|was|came\s+to|reads|:|=)?\s*{_MONEY_RE}",
        full_text,
    )
    if prose:
        return _to_float(prose.group(1))
    return None


def _parse_line_item_candidate(line: str) -> Optional[LineItem]:
    s = line.strip()
    if not s or _SUMMARY_LINE_RE.match(s):
        return None
    if re.match(r"^(?:description|item|service|qty|quantity|hours|rate|price|amount)\b", s, re.I):
        return None
    if re.match(r"^[-=_*|+\s]+$", s):
        return None

    # Pattern A: Pipe-separated table row: "Desc | 4 | 10.00 | 40.00" or "Desc | 40.00"
    if "|" in s:
        parts = [p.strip() for p in s.split("|") if p.strip()]
        if len(parts) >= 2:
            amt_m = re.fullmatch(_MONEY_RE, parts[-1])
            if amt_m:
                amount = _to_float(amt_m.group(1))
                desc = parts[0]
                qty = 1.0
                unit_price: Optional[float] = None
                if len(parts) >= 4:
                    q_m = re.fullmatch(r"(\d+(?:\.\d+)?)", parts[1])
                    u_m = re.fullmatch(_MONEY_RE, parts[2])
                    if q_m:
                        qty = float(q_m.group(1))
                    if u_m:
                        unit_price = _to_float(u_m.group(1))
                elif len(parts) == 3:
                    q_m = re.fullmatch(r"(\d+(?:\.\d+)?)", parts[1])
                    if q_m:
                        qty = float(q_m.group(1))
                return LineItem(description=desc, quantity=qty, unit_price=unit_price, amount=amount)

    # Pattern B: "Widgets x 4 (40.00)" or "Widgets x 4   $40.00" or "Widgets x 4 @ $10.00 = $40.00"
    m_x = re.match(
        rf"^[-•*\s]*([A-Za-z0-9][A-Za-z0-9 &/'(),.-]{{1,60}}?)\s+[xX×]\s*(\d+(?:\.\d+)?)\s*"
        rf"(?:@\s*{_MONEY_RE}\s*(?:=|:|-)?\s*)?(?:\(\s*{_MONEY_RE}\s*\)|[:\-=]?\s*{_MONEY_RE})\s*$",
        s,
    )
    if m_x:
        desc = m_x.group(1).strip()
        qty = float(m_x.group(2))
        unit_price = _to_float(m_x.group(3)) if m_x.group(3) else None
        amt_raw = m_x.group(4) or m_x.group(5)
        amount = _to_float(amt_raw)
        if unit_price is None and qty > 0:
            unit_price = round(amount / qty, 2)
        return LineItem(description=desc, quantity=qty, unit_price=unit_price, amount=amount)

    # Pattern C: "4 x Widgets   $40.00" or "2x Espresso @ $4.50   $9.00"
    m_prefix_x = re.match(
        rf"^[-•*\s]*(\d+(?:\.\d+)?)\s*[xX×]\s+([A-Za-z0-9][A-Za-z0-9 &/'(),.-]{{1,60}}?)"
        rf"(?:\s+@\s*{_MONEY_RE})?\s*[:\-=]?\s*{_MONEY_RE}\s*$",
        s,
    )
    if m_prefix_x:
        qty = float(m_prefix_x.group(1))
        desc = m_prefix_x.group(2).strip()
        unit_price = _to_float(m_prefix_x.group(3)) if m_prefix_x.group(3) else None
        amount = _to_float(m_prefix_x.group(4))
        if unit_price is None and qty > 0:
            unit_price = round(amount / qty, 2)
        return LineItem(description=desc, quantity=qty, unit_price=unit_price, amount=amount)

    # Pattern D: Tabular columns: "Description   Qty   UnitPrice   Amount"
    m_col3 = re.match(
        rf"^[-•*\s]*(.+?)\s{{2,}}(\d+(?:\.\d+)?)\s+{_MONEY_RE}\s+{_MONEY_RE}\s*$",
        s,
    )
    if not m_col3:
        m_col3 = re.match(
            rf"^[-•*\s]*(.+?)\s+(\d+(?:\.\d+)?)\s+{_MONEY_RE}\s+{_MONEY_RE}\s*$",
            s,
        )
    if m_col3 and not _SUMMARY_LINE_RE.match(m_col3.group(1).strip()):
        desc = m_col3.group(1).strip()
        qty = float(m_col3.group(2))
        unit_price = _to_float(m_col3.group(3))
        amount = _to_float(m_col3.group(4))
        if not re.search(r"(?i)\b(?:invoice|date|phone|zip|page|tax|total)\b", desc):
            return LineItem(description=desc, quantity=qty, unit_price=unit_price, amount=amount)

    # Pattern E: Parenthesized qty/rate: "Security Audit (5 hrs @ $120.00): $600.00"
    m_paren = re.match(
        rf"^[-•*\s]*([A-Za-z0-9][A-Za-z0-9 &/'.,-]{{1,60}}?)\s*"
        rf"\(\s*(\d+(?:\.\d+)?)\s*(?:hrs?|hours?|units?|pcs?|days?|months?)?\s*@\s*{_MONEY_RE}\s*(?:/\w+)?\)\s*[:\-]?\s*{_MONEY_RE}\s*$",
        s,
        re.IGNORECASE,
    )
    if m_paren:
        desc = m_paren.group(1).strip()
        qty = float(m_paren.group(2))
        unit_price = _to_float(m_paren.group(3))
        amount = _to_float(m_paren.group(4))
        return LineItem(description=desc, quantity=qty, unit_price=unit_price, amount=amount)

    # Pattern F: Simple "Description .... $Amount" or "- Description: $Amount"
    m_simple = re.match(
        rf"^[-•*\s]*([A-Za-z][A-Za-z0-9 &/'(),.-]{{2,65}}?)(?:\s{{2,}}|\s*[:\-]\s*|\s+)\s*{_MONEY_RE}\s*$",
        s,
    )
    if m_simple:
        desc = m_simple.group(1).strip(" .:-")
        if _SUMMARY_LINE_RE.match(desc):
            return None
        if re.search(r"(?i)\b(?:invoice|receipt|bill|date|phone|fax|zip|account|po\s+box|ref)\b", desc):
            return None
        # Require explicit currency sign or >=2 spaces separator or decimal amount to avoid matching street numbers/years
        raw_num = m_simple.group(2)
        has_currency_or_decimal = ("$" in s or "€" in s or "£" in s or "." in raw_num)
        if has_currency_or_decimal:
            amount = _to_float(raw_num)
            return LineItem(description=desc, quantity=1.0, unit_price=amount, amount=amount)

    return None


def _extract_prose_line_items(full_text: str) -> List[LineItem]:
    """Handle messy unstructured prose sentences describing items and prices."""
    items: List[LineItem] = []

    # Pattern 1: "3 pallets of packaging ($120.00 each, $360.00)" or "3 x Widget ($10.00 each, total $30.00)"
    p1 = re.finditer(
        rf"\b(\d+(?:\.\d+)?)\s+([A-Za-z][A-Za-z0-9 &/'-]{{2,45}}?)\s*\(\s*{_MONEY_RE}\s*(?:each|ea|apiece|per\s+\w+)\s*[,;]\s*(?:total\s*)?{_MONEY_RE}\s*\)",
        full_text,
        re.IGNORECASE,
    )
    for m in p1:
        qty = float(m.group(1))
        desc = m.group(2).strip()
        unit_price = _to_float(m.group(3))
        amount = _to_float(m.group(4))
        items.append(LineItem(description=desc, quantity=qty, unit_price=unit_price, amount=amount))

    # Pattern 2: "1 express surcharge ($45.00)" or "express surcharge ($45.00)"
    p2 = re.finditer(
        rf"(?:^|[,;\n]|\band\b)\s*(?:(\d+(?:\.\d+)?)\s+)?([A-Za-z][A-Za-z0-9 &/'-]{{2,45}}?)\s*\(\s*{_MONEY_RE}\s*\)",
        full_text,
        re.IGNORECASE,
    )
    existing_descs = {i.description.lower() for i in items}
    for m in p2:
        desc = m.group(2).strip()
        if desc.lower() in existing_descs or _SUMMARY_LINE_RE.match(desc):
            continue
        if re.search(r"(?i)\b(?:tax|total|subtotal|invoice|date|ref)\b", desc):
            continue
        qty = float(m.group(1)) if m.group(1) else 1.0
        amount = _to_float(m.group(3))
        unit_price = round(amount / qty, 2) if qty > 0 else None
        items.append(LineItem(description=desc, quantity=qty, unit_price=unit_price, amount=amount))

    # Pattern 3: Comma-separated inline items like "Widgets x 4 (40.00), Cables x 2 (15.00)"
    p3 = re.finditer(
        rf"([A-Za-z][A-Za-z0-9 &/'-]{{1,45}}?)\s+[xX×]\s*(\d+(?:\.\d+)?)\s*(?:\(\s*{_MONEY_RE}\s*\)|[:\-]\s*{_MONEY_RE})",
        full_text,
    )
    existing_descs = {i.description.lower() for i in items}
    for m in p3:
        desc = m.group(1).strip()
        if desc.lower() in existing_descs or _SUMMARY_LINE_RE.match(desc):
            continue
        qty = float(m.group(2))
        amount = _to_float(m.group(3) or m.group(4))
        unit_price = round(amount / qty, 2) if qty > 0 else None
        items.append(LineItem(description=desc, quantity=qty, unit_price=unit_price, amount=amount))

    return items


def parse_invoice_heuristic(raw_text: str) -> InvoiceData:
    """Built-in offline regex/heuristic extractor for invoices and receipts."""
    lines = [ln.rstrip() for ln in raw_text.splitlines() if ln.strip()]
    vendor = _extract_vendor(lines, raw_text)
    invoice_number = _extract_invoice_number(raw_text)
    date = _extract_date(raw_text)
    tax = _extract_tax(lines, raw_text)
    total = _extract_total(lines, raw_text)

    line_items: List[LineItem] = []
    for line in lines:
        item = _parse_line_item_candidate(line)
        if item is not None:
            line_items.append(item)

    if not line_items:
        line_items = _extract_prose_line_items(raw_text)

    return InvoiceData(
        vendor=vendor,
        invoice_number=invoice_number,
        date=date,
        line_items=line_items,
        tax=tax,
        total=total,
    )


# ---------------------------------------------------------------------------
# Gemini LLM Structured Extraction
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """You are an expert invoice and receipt data extraction engine.
Extract the structured fields strictly adhering to the requested JSON schema:
- vendor: The seller/merchant/company name (null if absent).
- invoice_number: The invoice, receipt, or bill reference ID (null if absent).
- date: Normalized to YYYY-MM-DD if possible (or the raw date string if invalid, null if absent).
- line_items: List of items/services with description, quantity (default 1.0), unit_price (nullable), and amount.
  Do NOT include Subtotal, Tax, or Grand Total as line items.
- tax: Total tax amount as a float (sum multiple tax lines like state + local tax if present; 0.0 if none).
- total: The grand total / total due printed on the document (do NOT recalculate or fix math errors—extract the printed total literally).
"""


def extract_with_gemini(
    *,
    api_key: str,
    raw_text: str,
    image_bytes: Optional[bytes] = None,
    mime_type: Optional[str] = None,
    model_name: str = "gemini-3.5-flash-lite",
) -> InvoiceData:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    contents: List[Any] = []

    if image_bytes and mime_type:
        contents.append(types.Part.from_bytes(data=image_bytes, mime_type=mime_type))
        prompt = "Extract all invoice or receipt fields from this image."
        if raw_text.strip():
            prompt += f"\n\nSupplemental local text:\n{raw_text}"
        contents.append(prompt)
    else:
        contents.append(f"Extract all invoice or receipt fields from this document:\n\n{raw_text}")

    response = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=InvoiceData,
            temperature=0.0,
        ),
    )

    if response.parsed is not None and isinstance(response.parsed, InvoiceData):
        return response.parsed

    payload = response.text or "{}"
    return InvoiceData.model_validate_json(payload)


# ---------------------------------------------------------------------------
# Unified Extraction Entrypoint
# ---------------------------------------------------------------------------

@dataclass
class ExtractionOutcome:
    data: InvoiceData
    parse_result: LocalParseResult
    mode_used: str  # "gemini" | "fallback"
    warnings: List[str] = field(default_factory=list)


def resolve_api_key(ui_api_key: Optional[str] = None) -> Optional[str]:
    if ui_api_key and ui_api_key.strip():
        return ui_api_key.strip()
    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    return env_key or None


def extract_invoice(
    *,
    file_bytes: Optional[bytes] = None,
    filename: Optional[str] = None,
    raw_text: Optional[str] = None,
    api_key: Optional[str] = None,
    prefer_fallback: bool = False,
) -> ExtractionOutcome:
    """
    1. Parse uploaded file or text locally.
    2. Run Gemini structured extraction if API key is provided (unless prefer_fallback=True).
    3. Otherwise run the built-in smart fallback parser.
    """
    parse_result = parse_local_input(
        file_bytes=file_bytes,
        filename=filename,
        raw_text=raw_text,
    )
    warnings = list(parse_result.warnings)
    effective_key = None if prefer_fallback else resolve_api_key(api_key)

    if effective_key:
        try:
            data = extract_with_gemini(
                api_key=effective_key,
                raw_text=parse_result.raw_text,
                image_bytes=parse_result.image_bytes,
                mime_type=parse_result.mime_type,
            )
            return ExtractionOutcome(
                data=data,
                parse_result=parse_result,
                mode_used="gemini",
                warnings=warnings,
            )
        except Exception as exc:
            warnings.append(
                f"Gemini API call failed ({exc}); fell back to built-in offline parser."
            )

    if not parse_result.raw_text.strip():
        return ExtractionOutcome(
            data=InvoiceData(),
            parse_result=parse_result,
            mode_used="fallback",
            warnings=warnings,
        )

    data = parse_invoice_heuristic(parse_result.raw_text)
    return ExtractionOutcome(
        data=data,
        parse_result=parse_result,
        mode_used="fallback",
        warnings=warnings,
    )

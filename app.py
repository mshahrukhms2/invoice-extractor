"""
Invoice & Receipt Data Extraction Web Application (Streamlit).
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from extractor import (
    InvoiceData,
    LineItem,
    extract_invoice,
    resolve_api_key,
)
from validator import ValidationResult, validate_invoice

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_DIR = BASE_DIR / "sample_invoices"
GROUND_TRUTH_PATH = SAMPLE_DIR / "ground_truth.json"

DEFAULT_PLACEHOLDER_TEXT = """ACME Supplies
1200 Industrial Way, Chicago, IL 60607
INVOICE

Invoice: INV-2041
Date: 2026-11-18

Line Items:
Widgets x 4                                              $40.00
Cables x 2                                               $15.00
---------------------------------------------------------------
Subtotal                                                 $55.00
Tax                                                       $5.50
Total                                                    $62.00"""


st.set_page_config(
    page_title="Invoice Data Extractor",
    page_icon="🧾",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle styling for badges and cards
st.markdown(
    """
    <style>
    .confidence-badge {
        display: inline-block;
        padding: 0.35rem 0.85rem;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.85rem;
        letter-spacing: 0.03em;
    }
    .badge-high {
        background-color: #dcfce7;
        color: #166534;
        border: 1px solid #86efac;
    }
    .badge-medium {
        background-color: #fef3c7;
        color: #92400e;
        border: 1px solid #fcd34d;
    }
    .badge-low {
        background-color: #fee2e2;
        color: #991b1b;
        border: 1px solid #fca5a5;
    }
    .metric-card {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 0.6rem;
        padding: 0.75rem 1rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _load_sample_catalog() -> List[Dict[str, Any]]:
    options: List[Dict[str, Any]] = []
    if GROUND_TRUTH_PATH.exists():
        data = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
        for item in data.get("samples", []):
            options.append(
                {
                    "label": f"{item['file']}  [{item['layout'].replace('_', ' ').title()}]"
                    + (" ⚠️ Math Mismatch" if item.get("math_mismatch") else ""),
                    "filename": item["file"],
                    "path": SAMPLE_DIR / item["file"],
                    "layout": item["layout"],
                }
            )
            if item.get("companion_png"):
                options.append(
                    {
                        "label": f"{item['companion_png']}  [Standard Corporate PNG] ⚠️ Math Mismatch",
                        "filename": item["companion_png"],
                        "path": SAMPLE_DIR / item["companion_png"],
                        "layout": item["layout"],
                    }
                )
    return options


def _render_pdf_preview_images(pdf_bytes: bytes) -> List[bytes]:
    """Render PDF pages to PNG bytes for visual preview using pypdfium2 if available."""
    images: List[bytes] = []
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(pdf_bytes)
        for i in range(min(len(doc), 3)):
            page = doc[i]
            bitmap = page.render(scale=1.6)
            pil_image = bitmap.to_pil()
            buf = io.BytesIO()
            pil_image.save(buf, format="PNG")
            images.append(buf.getvalue())
    except Exception:
        pass
    return images


def _invoice_to_csv_bytes(invoice: InvoiceData, validation: ValidationResult) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "vendor",
            "invoice_number",
            "date",
            "item_description",
            "quantity",
            "unit_price",
            "amount",
            "tax",
            "total",
            "calculated_total",
            "confidence",
        ]
    )
    items = invoice.line_items or [
        LineItem(description="(none)", quantity=1.0, unit_price=None, amount=0.0)
    ]
    for item in items:
        writer.writerow(
            [
                invoice.vendor or "",
                invoice.invoice_number or "",
                invoice.date or "",
                item.description,
                item.quantity,
                "" if item.unit_price is None else f"{item.unit_price:.2f}",
                f"{item.amount:.2f}",
                f"{invoice.tax:.2f}",
                "" if invoice.total is None else f"{invoice.total:.2f}",
                f"{validation.calculated_total:.2f}",
                validation.confidence,
            ]
        )
    return buf.getvalue().encode("utf-8")


def _confidence_badge_html(confidence: str) -> str:
    if confidence == "HIGH":
        cls = "badge-high"
    elif confidence == "MEDIUM":
        cls = "badge-medium"
    else:
        cls = "badge-low"
    return f'<span class="confidence-badge {cls}">Confidence: {confidence}</span>'


def _init_session_state() -> None:
    defaults = {
        "step": "input",  # "input" | "review"
        "invoice_data": None,
        "raw_text": "",
        "source_bytes": None,
        "source_filename": None,
        "source_type": "text",
        "parser_used": "",
        "mode_used": "",
        "extraction_warnings": [],
        "edit_mode": False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


_init_session_state()

# ---------------------------------------------------------------------------
# Sidebar: Configuration & API Key Handling
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ Extraction Settings")
    ui_api_key = st.text_input(
        "Gemini API Key",
        type="password",
        placeholder="Paste GEMINI_API_KEY (optional)",
        help="Reads GEMINI_API_KEY from .env / environment automatically, or paste a key here.",
    )
    force_fallback = st.checkbox(
        "Use offline fallback parser only",
        value=False,
        help="Force the built-in heuristic/regex parser without calling Gemini.",
    )

    resolved_key = resolve_api_key(ui_api_key)
    if force_fallback or not resolved_key:
        st.info(
            "**Mode: Offline Smart Fallback**\n\n"
            "No Gemini API key active (or offline mode selected). "
            "Extraction & validation run 100% locally using regex/heuristic parsing."
        )
    else:
        source_label = "sidebar input" if ui_api_key.strip() else "environment / .env"
        st.success(f"**Mode: gemini-3.5-flash-lite**\n\nAPI key loaded from {source_label}.")

    st.divider()
    st.markdown(
        "**Validation Rules**\n"
        "- **Sum Check**: `sum(items) + tax == total` (±0.01)\n"
        "- **Date Format**: Valid `YYYY-MM-DD`\n"
        "- **Completeness**: Vendor, Invoice No., Date, Line Items, Total\n"
        "- **Confidence**: `HIGH`, `MEDIUM`, or `LOW (Needs Review)`"
    )


# ---------------------------------------------------------------------------
# Step 1: Input View ("Invoice Data Extractor")
# ---------------------------------------------------------------------------
def render_input_view() -> None:
    st.title("Invoice Data Extractor")
    st.markdown(
        "Upload an invoice or receipt (`PDF`, `PNG`, `JPG`, `TXT`), load a sample, "
        "or paste raw invoice text below."
    )

    sample_catalog = _load_sample_catalog()
    sample_labels = ["— None (use upload or pasted text) —"] + [s["label"] for s in sample_catalog]

    col_left, col_right = st.columns(2, gap="large")

    selected_sample: Optional[Dict[str, Any]] = None
    with col_left:
        st.subheader("Upload File or Load Sample")
        uploaded_file = st.file_uploader(
            "Upload invoice (PDF, PNG, JPG, or TXT)",
            type=["pdf", "png", "jpg", "jpeg", "txt"],
            accept_multiple_files=False,
        )
        chosen_label = st.selectbox(
            "Quick-load a sample invoice (15 test cases)",
            options=sample_labels,
            index=0,
        )
        if chosen_label != sample_labels[0]:
            idx = sample_labels.index(chosen_label) - 1
            selected_sample = sample_catalog[idx]
            st.caption(f"Loaded sample: `{selected_sample['filename']}`")

    with col_right:
        st.subheader("Or paste invoice text")
        pasted_text = st.text_area(
            "Or paste invoice text",
            value=DEFAULT_PLACEHOLDER_TEXT,
            height=265,
            label_visibility="collapsed",
        )

    st.caption("The file is parsed locally first, then sent to the LLM")

    extract_clicked = st.button("Extract data", type="primary", width="content")

    if extract_clicked:
        file_bytes: Optional[bytes] = None
        filename: Optional[str] = None
        raw_input_text: Optional[str] = None

        if uploaded_file is not None:
            file_bytes = uploaded_file.getvalue()
            filename = uploaded_file.name
        elif selected_sample is not None:
            file_bytes = selected_sample["path"].read_bytes()
            filename = selected_sample["filename"]
        else:
            raw_input_text = pasted_text

        if file_bytes is None and not (raw_input_text and raw_input_text.strip()):
            st.error("Please upload a file, select a sample invoice, or paste invoice text.")
            return

        with st.spinner("Parsing locally and extracting structured fields..."):
            outcome = extract_invoice(
                file_bytes=file_bytes,
                filename=filename,
                raw_text=raw_input_text,
                api_key=ui_api_key,
                prefer_fallback=force_fallback,
            )

        st.session_state.invoice_data = outcome.data
        st.session_state.raw_text = outcome.parse_result.raw_text
        st.session_state.source_bytes = file_bytes
        st.session_state.source_filename = filename or "pasted_text.txt"
        st.session_state.source_type = outcome.parse_result.source_type
        st.session_state.parser_used = outcome.parse_result.parser_used
        st.session_state.mode_used = outcome.mode_used
        st.session_state.extraction_warnings = outcome.warnings
        st.session_state.edit_mode = False
        st.session_state.step = "review"
        st.rerun()


# ---------------------------------------------------------------------------
# Step 2: Review View ("Invoice Data Extractor - Review")
# ---------------------------------------------------------------------------
def render_review_view() -> None:
    top_left, top_right = st.columns([4, 1])
    with top_left:
        st.title("Invoice Data Extractor - Review")
    with top_right:
        st.write("")
        if st.button("← Back to Input", width="stretch"):
            st.session_state.step = "input"
            st.rerun()

    invoice: InvoiceData = st.session_state.invoice_data
    validation = validate_invoice(invoice)

    # Validation Alert Box (prominent banner when any rule fails)
    if validation.warnings:
        for warn in validation.warnings:
            if "Mismatch:" in warn or "Flagged for human review" in warn:
                st.error(f"🚨 **Validation Alert:** {warn}")
            else:
                st.warning(f"⚠️ **Validation Warning:** {warn}")
    else:
        st.success(
            f"✅ All validation checks passed ({validation.checks_passed}/{validation.checks_total}) — Ready for export."
        )

    for ext_warn in st.session_state.extraction_warnings:
        st.info(f"ℹ️ {ext_warn}")

    left_panel, right_panel = st.columns([1, 1.25], gap="large")

    # Left Panel: Original invoice
    with left_panel:
        st.subheader("Original invoice")
        st.caption(
            f"Source: `{st.session_state.source_filename}` | "
            f"Local parser: `{st.session_state.parser_used}` | "
            f"Extractor: `{st.session_state.mode_used}`"
        )

        src_bytes = st.session_state.source_bytes
        src_type = st.session_state.source_type

        if src_type == "image" and src_bytes:
            st.image(src_bytes, width="stretch")
            if st.session_state.raw_text:
                with st.expander("View extracted local OCR / metadata text", expanded=False):
                    st.code(st.session_state.raw_text, language="text")
        elif src_type == "pdf" and src_bytes:
            pdf_pages = _render_pdf_preview_images(src_bytes)
            if pdf_pages:
                for idx, page_png in enumerate(pdf_pages, start=1):
                    st.image(page_png, caption=f"Page {idx}", width="stretch")
            with st.expander("View locally parsed PDF text", expanded=not bool(pdf_pages)):
                st.code(st.session_state.raw_text or "(No text extracted)", language="text")
        else:
            st.text_area(
                "Raw invoice text",
                value=st.session_state.raw_text or "(Empty)",
                height=420,
                disabled=True,
                label_visibility="collapsed",
            )

    # Right Panel: Extracted fields + Edit & Export
    with right_panel:
        hdr_col, toggle_col = st.columns([2, 1])
        with hdr_col:
            st.subheader("Extracted fields")
        with toggle_col:
            edit_mode = st.toggle("Edit fields", value=st.session_state.edit_mode)
            st.session_state.edit_mode = edit_mode

        st.markdown(_confidence_badge_html(validation.confidence), unsafe_allow_html=True)
        st.write("")

        if edit_mode:
            # Editable mode: live field & table editing
            c1, c2, c3 = st.columns(3)
            new_vendor = c1.text_input("Vendor", value=invoice.vendor or "")
            new_inv_no = c2.text_input("Invoice no.", value=invoice.invoice_number or "")
            new_date = c3.text_input("Date (YYYY-MM-DD)", value=invoice.date or "")

            items_df = pd.DataFrame(
                [
                    {
                        "description": item.description,
                        "quantity": float(item.quantity),
                        "unit_price": item.unit_price,
                        "amount": float(item.amount),
                    }
                    for item in invoice.line_items
                ]
                if invoice.line_items
                else [{"description": "", "quantity": 1.0, "unit_price": 0.0, "amount": 0.0}]
            )
            st.markdown("**Line items**")
            edited_df = st.data_editor(
                items_df,
                num_rows="dynamic",
                width="stretch",
                column_config={
                    "description": st.column_config.TextColumn("Description", required=True),
                    "quantity": st.column_config.NumberColumn("Qty", min_value=0.01, step=1.0),
                    "unit_price": st.column_config.NumberColumn("Unit Price", format="%.2f"),
                    "amount": st.column_config.NumberColumn("Amount", format="%.2f", required=True),
                },
                key="line_items_editor",
            )

            t1, t2 = st.columns(2)
            new_tax = t1.number_input("Tax", value=float(invoice.tax), min_value=0.0, step=0.5, format="%.2f")
            new_total = t2.number_input(
                "Total",
                value=float(invoice.total) if invoice.total is not None else 0.0,
                min_value=0.0,
                step=0.5,
                format="%.2f",
            )

            if st.button("Apply edits & re-validate", type="primary"):
                rebuilt_items: List[LineItem] = []
                for _, row in edited_df.iterrows():
                    desc = str(row.get("description") or "").strip()
                    if not desc:
                        continue
                    qty_val = float(row["quantity"]) if pd.notna(row.get("quantity")) else 1.0
                    up_val = float(row["unit_price"]) if pd.notna(row.get("unit_price")) else None
                    amt_val = float(row["amount"]) if pd.notna(row.get("amount")) else 0.0
                    rebuilt_items.append(
                        LineItem(
                            description=desc,
                            quantity=qty_val if qty_val > 0 else 1.0,
                            unit_price=up_val,
                            amount=amt_val,
                        )
                    )

                st.session_state.invoice_data = InvoiceData(
                    vendor=new_vendor or None,
                    invoice_number=new_inv_no or None,
                    date=new_date or None,
                    line_items=rebuilt_items,
                    tax=float(new_tax),
                    total=float(new_total),
                )
                st.rerun()
        else:
            # Read-only structured display
            m1, m2, m3 = st.columns(3)
            m1.metric("Vendor", invoice.vendor or "—")
            m2.metric("Invoice no.", invoice.invoice_number or "—")
            m3.metric("Date", invoice.date or "—")

            st.markdown("**Line items**")
            if invoice.line_items:
                display_df = pd.DataFrame(
                    [
                        {
                            "Description": item.description,
                            "Qty": item.quantity,
                            "Unit Price": f"${item.unit_price:.2f}" if item.unit_price is not None else "—",
                            "Amount": f"${item.amount:.2f}",
                        }
                        for item in invoice.line_items
                    ]
                )
                st.dataframe(display_df, width="stretch", hide_index=True)
            else:
                st.info("No line items extracted.")

            s1, s2, s3 = st.columns(3)
            s1.metric("Tax", f"${invoice.tax:.2f}")
            s2.metric(
                "Total",
                f"${invoice.total:.2f}" if invoice.total is not None else "Missing",
            )
            delta_str = (
                f"{validation.discrepancy:+.2f}"
                if validation.discrepancy is not None and not validation.sum_check_passed
                else None
            )
            s3.metric(
                "Calculated (Items + Tax)",
                f"${validation.calculated_total:.2f}",
                delta=delta_str,
                delta_color="inverse" if delta_str else "off",
            )

        # Validated JSON view
        with st.expander("Validated JSON output", expanded=True):
            validated_payload = {
                **invoice.model_dump(),
                "validation": {
                    "confidence": validation.confidence,
                    "sum_check_passed": validation.sum_check_passed,
                    "date_check_passed": validation.date_check_passed,
                    "missing_fields": validation.missing_fields,
                    "calculated_total": validation.calculated_total,
                    "warnings": validation.warnings,
                },
            }
            st.json(validated_payload)

        # Export buttons
        exp1, exp2 = st.columns(2)
        base_name = Path(st.session_state.source_filename or "invoice").stem
        exp1.download_button(
            label="Export CSV",
            data=_invoice_to_csv_bytes(invoice, validation),
            file_name=f"{base_name}_extracted.csv",
            mime="text/csv",
            width="stretch",
        )
        exp2.download_button(
            label="Export JSON",
            data=json.dumps(validated_payload, indent=2).encode("utf-8"),
            file_name=f"{base_name}_extracted.json",
            mime="application/json",
            width="stretch",
        )


if st.session_state.step == "review" and st.session_state.invoice_data is not None:
    render_review_view()
else:
    render_input_view()

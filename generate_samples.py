"""
Generate 15 varied sample invoices (.txt, .pdf, .png) across 5 distinct layouts
plus ground_truth.json inside sample_invoices/.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_DIR = BASE_DIR / "sample_invoices"


def _get_mono_font(size: int = 18) -> ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\cour.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _write_txt(path: Path, text: str) -> None:
    path.write_text(text.strip() + "\n", encoding="utf-8")


def _write_png(path: Path, text: str, title: str = "INVOICE") -> None:
    lines = text.strip().splitlines()
    font = _get_mono_font(17)
    header_font = _get_mono_font(22)

    padding_x = 40
    padding_y = 36
    line_height = 26
    width = 900
    height = max(520, padding_y * 2 + 50 + len(lines) * line_height)

    img = Image.new("RGB", (width, height), color=(250, 251, 253))
    draw = ImageDraw.Draw(img)

    # Subtle border & header bar
    draw.rectangle([16, 16, width - 16, height - 16], outline=(210, 218, 226), width=2)
    draw.rectangle([16, 16, width - 16, 68], fill=(28, 52, 94))
    draw.text((padding_x, 30), title, fill=(255, 255, 255), font=header_font)

    y = 90
    for ln in lines:
        draw.text((padding_x, y), ln, fill=(24, 32, 44), font=font)
        y += line_height

    # Embed standard PNG Description metadata as a lossless fallback when Tesseract isn't installed
    meta = PngInfo()
    meta.add_text("Description", text.strip())
    img.save(path, format="PNG", pnginfo=meta)


def _write_pdf(path: Path, text: str) -> None:
    c = canvas.Canvas(str(path), pagesize=letter)
    page_width, page_height = letter
    c.setFont("Courier", 10.5)

    y = page_height - 56
    for ln in text.strip().splitlines():
        if y < 56:
            c.showPage()
            c.setFont("Courier", 10.5)
            y = page_height - 56
        c.drawString(50, y, ln)
        y -= 15
    c.save()


def build_samples() -> List[Dict[str, Any]]:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)

    # 15 varied invoice definitions across 5 distinct layouts
    samples: List[Dict[str, Any]] = [
        # --- Layout 1: Standard Corporate ---
        {
            "id": "sample_01_acme",
            "layout": "standard_corporate",
            "file": "sample_01_acme.txt",
            "companion_png": "sample_01_acme.png",
            "math_mismatch": True,
            "text": (
                "ACME Supplies\n"
                "1200 Industrial Way, Chicago, IL 60607\n"
                "INVOICE\n\n"
                "Invoice: INV-2041\n"
                "Date: 2026-11-18\n\n"
                "Line Items:\n"
                "Widgets x 4                                              $40.00\n"
                "Cables x 2                                               $15.00\n"
                "---------------------------------------------------------------\n"
                "Subtotal                                                 $55.00\n"
                "Tax                                                       $5.50\n"
                "Total                                                    $62.00\n"
            ),
            "ground_truth": {
                "vendor": "ACME Supplies",
                "invoice_number": "INV-2041",
                "date": "2026-11-18",
                "line_items": [
                    {"description": "Widgets", "quantity": 4.0, "unit_price": 10.0, "amount": 40.0},
                    {"description": "Cables", "quantity": 2.0, "unit_price": 7.5, "amount": 15.0},
                ],
                "tax": 5.50,
                "total": 62.00,
            },
        },
        {
            "id": "sample_02_nexus_corp",
            "layout": "standard_corporate",
            "file": "sample_02_nexus_corp.pdf",
            "math_mismatch": False,
            "text": (
                "Nexus Office Systems\n"
                "450 Market Street, Suite 900, San Francisco, CA 94105\n"
                "INVOICE\n\n"
                "Invoice Number: INV-8820\n"
                "Invoice Date: 2026-10-14\n\n"
                "Description                          Qty    Unit Price    Amount\n"
                "-----------------------------------------------------------------\n"
                "Ergonomic Chairs                       3       $240.00    $720.00\n"
                "Standing Desk Converters               2       $185.00    $370.00\n"
                "USB-C Docking Stations                 4        $95.00    $380.00\n"
                "-----------------------------------------------------------------\n"
                "Subtotal                                                 $1,470.00\n"
                "Sales Tax                                                  $117.60\n"
                "Grand Total                                              $1,587.60\n"
            ),
            "ground_truth": {
                "vendor": "Nexus Office Systems",
                "invoice_number": "INV-8820",
                "date": "2026-10-14",
                "line_items": [
                    {"description": "Ergonomic Chairs", "quantity": 3.0, "unit_price": 240.0, "amount": 720.0},
                    {"description": "Standing Desk Converters", "quantity": 2.0, "unit_price": 185.0, "amount": 370.0},
                    {"description": "USB-C Docking Stations", "quantity": 4.0, "unit_price": 95.0, "amount": 380.0},
                ],
                "tax": 117.60,
                "total": 1587.60,
            },
        },
        {
            "id": "sample_03_vertex_hardware",
            "layout": "standard_corporate",
            "file": "sample_03_vertex_hardware.pdf",
            "math_mismatch": False,
            "text": (
                "Vertex Industrial Supply\n"
                "88 Foundry Blvd, Detroit, MI 48201\n"
                "INVOICE\n\n"
                "Invoice No: INV-3391\n"
                "Date: 2026-11-02\n\n"
                "Description                          Qty    Unit Price    Amount\n"
                "-----------------------------------------------------------------\n"
                "Steel Fastener Kits                   10        $22.50    $225.00\n"
                "Safety Goggles                         6        $14.00     $84.00\n"
                "Heavy Duty Gloves                     12         $8.50    $102.00\n"
                "-----------------------------------------------------------------\n"
                "Subtotal                                                   $411.00\n"
                "Tax                                                         $32.88\n"
                "Total Due                                                  $443.88\n"
            ),
            "ground_truth": {
                "vendor": "Vertex Industrial Supply",
                "invoice_number": "INV-3391",
                "date": "2026-11-02",
                "line_items": [
                    {"description": "Steel Fastener Kits", "quantity": 10.0, "unit_price": 22.5, "amount": 225.0},
                    {"description": "Safety Goggles", "quantity": 6.0, "unit_price": 14.0, "amount": 84.0},
                    {"description": "Heavy Duty Gloves", "quantity": 12.0, "unit_price": 8.5, "amount": 102.0},
                ],
                "tax": 32.88,
                "total": 443.88,
            },
        },
        # --- Layout 2: Minimalist Receipt ---
        {
            "id": "sample_04_bean_roasters",
            "layout": "minimalist_receipt",
            "file": "sample_04_bean_roasters.png",
            "math_mismatch": False,
            "text": (
                "Blue Bottle Roasters\n"
                "Receipt #RCPT-4410\n"
                "Date: 11/05/2026\n"
                "------------------------------\n"
                "2x Espresso Roast @ $16.50  $33.00\n"
                "1x Oat Milk Latte @ $5.75    $5.75\n"
                "3x Almond Croissant @ $4.50 $13.50\n"
                "------------------------------\n"
                "Tax: $4.18\n"
                "Total: $56.43\n"
            ),
            "ground_truth": {
                "vendor": "Blue Bottle Roasters",
                "invoice_number": "RCPT-4410",
                "date": "2026-11-05",
                "line_items": [
                    {"description": "Espresso Roast", "quantity": 2.0, "unit_price": 16.5, "amount": 33.0},
                    {"description": "Oat Milk Latte", "quantity": 1.0, "unit_price": 5.75, "amount": 5.75},
                    {"description": "Almond Croissant", "quantity": 3.0, "unit_price": 4.5, "amount": 13.5},
                ],
                "tax": 4.18,
                "total": 56.43,
            },
        },
        {
            "id": "sample_05_metro_pharmacy",
            "layout": "minimalist_receipt",
            "file": "sample_05_metro_pharmacy.txt",
            "math_mismatch": True,
            "text": (
                "Metro Corner Pharmacy\n"
                "Receipt No: RCPT-7709\n"
                "Date: 2026-11-09\n"
                "------------------------------\n"
                "Vitamin D3 x 2   $28.00\n"
                "Digital Thermometer x 1   $19.50\n"
                "Bandage Pack x 3   $12.00\n"
                "------------------------------\n"
                "Tax: $4.76\n"
                "Total: $68.00\n"
            ),
            "ground_truth": {
                "vendor": "Metro Corner Pharmacy",
                "invoice_number": "RCPT-7709",
                "date": "2026-11-09",
                "line_items": [
                    {"description": "Vitamin D3", "quantity": 2.0, "unit_price": 14.0, "amount": 28.0},
                    {"description": "Digital Thermometer", "quantity": 1.0, "unit_price": 19.5, "amount": 19.5},
                    {"description": "Bandage Pack", "quantity": 3.0, "unit_price": 4.0, "amount": 12.0},
                ],
                "tax": 4.76,
                "total": 68.00,
            },
        },
        {
            "id": "sample_06_city_parking",
            "layout": "minimalist_receipt",
            "file": "sample_06_city_parking.png",
            "math_mismatch": False,
            "text": (
                "Downtown Garage & Transit\n"
                "Receipt: RCPT-1028\n"
                "Date: 2026-10-29\n"
                "------------------------------\n"
                "All-Day Parking Pass x 1   $24.00\n"
                "EV Charging Session x 1    $11.50\n"
                "------------------------------\n"
                "Tax: $2.84\n"
                "Total: $38.34\n"
            ),
            "ground_truth": {
                "vendor": "Downtown Garage & Transit",
                "invoice_number": "RCPT-1028",
                "date": "2026-10-29",
                "line_items": [
                    {"description": "All-Day Parking Pass", "quantity": 1.0, "unit_price": 24.0, "amount": 24.0},
                    {"description": "EV Charging Session", "quantity": 1.0, "unit_price": 11.5, "amount": 11.5},
                ],
                "tax": 2.84,
                "total": 38.34,
            },
        },
        # --- Layout 3: Itemized Service Bill ---
        {
            "id": "sample_07_apex_cloud",
            "layout": "itemized_service_bill",
            "file": "sample_07_apex_cloud.pdf",
            "math_mismatch": False,
            "text": (
                "Billed By: Apex Cloud Consulting\n"
                "Bill Number: BILL-5012\n"
                "Statement Date: 2026-10-21\n\n"
                "Services Rendered:\n"
                "- Cloud Architecture Review (6 hrs @ $150.00/hr): $900.00\n"
                "- Kubernetes Migration (10 hrs @ $140.00/hr): $1,400.00\n"
                "- Monitoring Setup (2 hrs @ $125.00/hr): $250.00\n\n"
                "Subtotal: $2,550.00\n"
                "Tax: $204.00\n"
                "Total Due: $2,754.00\n"
            ),
            "ground_truth": {
                "vendor": "Apex Cloud Consulting",
                "invoice_number": "BILL-5012",
                "date": "2026-10-21",
                "line_items": [
                    {"description": "Cloud Architecture Review", "quantity": 6.0, "unit_price": 150.0, "amount": 900.0},
                    {"description": "Kubernetes Migration", "quantity": 10.0, "unit_price": 140.0, "amount": 1400.0},
                    {"description": "Monitoring Setup", "quantity": 2.0, "unit_price": 125.0, "amount": 250.0},
                ],
                "tax": 204.00,
                "total": 2754.00,
            },
        },
        {
            "id": "sample_08_bright_legal",
            "layout": "itemized_service_bill",
            "file": "sample_08_bright_legal.pdf",
            "math_mismatch": False,
            "text": (
                "From: Brightstone Legal LLP\n"
                "Bill Number: BILL-2094\n"
                "Statement Date: Nov 11, 2026\n\n"
                "Professional Fees:\n"
                "- Contract Drafting (4 hrs @ $275.00/hr): $1,100.00\n"
                "- IP Filing Advisory (2 hrs @ $300.00/hr): $600.00\n\n"
                "Subtotal: $1,700.00\n"
                "Tax: $0.00\n"
                "Total Due: $1,700.00\n"
            ),
            "ground_truth": {
                "vendor": "Brightstone Legal LLP",
                "invoice_number": "BILL-2094",
                "date": "2026-11-11",
                "line_items": [
                    {"description": "Contract Drafting", "quantity": 4.0, "unit_price": 275.0, "amount": 1100.0},
                    {"description": "IP Filing Advisory", "quantity": 2.0, "unit_price": 300.0, "amount": 600.0},
                ],
                "tax": 0.00,
                "total": 1700.00,
            },
        },
        {
            "id": "sample_09_pixel_studio",
            "layout": "itemized_service_bill",
            "file": "sample_09_pixel_studio.txt",
            "math_mismatch": True,
            "text": (
                "Billed By: PixelCraft Design Studio\n"
                "Bill Number: BILL-6183\n"
                "Statement Date: 2026-11-15\n\n"
                "Creative Deliverables:\n"
                "- Brand Identity Kit (1 units @ $1,200.00): $1,200.00\n"
                "- Landing Page UI Mockups (8 hrs @ $110.00/hr): $880.00\n"
                "- SVG Icon Pack (1 units @ $240.00): $240.00\n\n"
                "Subtotal: $2,320.00\n"
                "Tax: $185.60\n"
                "Total Due: $2,450.00\n"
            ),
            "ground_truth": {
                "vendor": "PixelCraft Design Studio",
                "invoice_number": "BILL-6183",
                "date": "2026-11-15",
                "line_items": [
                    {"description": "Brand Identity Kit", "quantity": 1.0, "unit_price": 1200.0, "amount": 1200.0},
                    {"description": "Landing Page UI Mockups", "quantity": 8.0, "unit_price": 110.0, "amount": 880.0},
                    {"description": "SVG Icon Pack", "quantity": 1.0, "unit_price": 240.0, "amount": 240.0},
                ],
                "tax": 185.60,
                "total": 2450.00,
            },
        },
        # --- Layout 4: Multi-Tax Invoice ---
        {
            "id": "sample_10_pacific_freight",
            "layout": "multi_tax_invoice",
            "file": "sample_10_pacific_freight.pdf",
            "math_mismatch": False,
            "text": (
                "Pacific Freight & Cargo\n"
                "TAX INVOICE\n"
                "Invoice No: INV-7741\n"
                "Date: 2026-10-08\n\n"
                "Item                         Qty   Unit Price    Amount\n"
                "-------------------------------------------------------\n"
                "Air Freight Container          2      $450.00   $900.00\n"
                "Customs Clearance Fee          1      $125.00   $125.00\n"
                "-------------------------------------------------------\n"
                "Subtotal                                      $1,025.00\n"
                "State Tax (5.0%)                                 $51.25\n"
                "Local Tax (2.5%)                                 $25.63\n"
                "Grand Total                                   $1,101.88\n"
            ),
            "ground_truth": {
                "vendor": "Pacific Freight & Cargo",
                "invoice_number": "INV-7741",
                "date": "2026-10-08",
                "line_items": [
                    {"description": "Air Freight Container", "quantity": 2.0, "unit_price": 450.0, "amount": 900.0},
                    {"description": "Customs Clearance Fee", "quantity": 1.0, "unit_price": 125.0, "amount": 125.0},
                ],
                "tax": 76.88,
                "total": 1101.88,
            },
        },
        {
            "id": "sample_11_summit_energy",
            "layout": "multi_tax_invoice",
            "file": "sample_11_summit_energy.png",
            "math_mismatch": False,
            "text": (
                "Summit Commercial Utilities\n"
                "TAX INVOICE\n"
                "Invoice #: INV-9032\n"
                "Date: 2026-11-01\n\n"
                "Service                      Qty   Unit Price    Amount\n"
                "-------------------------------------------------------\n"
                "Electricity Tier A             1      $640.00   $640.00\n"
                "Natural Gas Usage              1      $210.00   $210.00\n"
                "Grid Maintenance Fee           1       $45.00    $45.00\n"
                "-------------------------------------------------------\n"
                "Subtotal                                        $895.00\n"
                "State Tax (4.0%)                                 $35.80\n"
                "Municipal Tax (1.5%)                             $13.43\n"
                "Total Amount                                    $944.23\n"
            ),
            "ground_truth": {
                "vendor": "Summit Commercial Utilities",
                "invoice_number": "INV-9032",
                "date": "2026-11-01",
                "line_items": [
                    {"description": "Electricity Tier A", "quantity": 1.0, "unit_price": 640.0, "amount": 640.0},
                    {"description": "Natural Gas Usage", "quantity": 1.0, "unit_price": 210.0, "amount": 210.0},
                    {"description": "Grid Maintenance Fee", "quantity": 1.0, "unit_price": 45.0, "amount": 45.0},
                ],
                "tax": 49.23,
                "total": 944.23,
            },
        },
        {
            "id": "sample_12_horizon_med",
            "layout": "multi_tax_invoice",
            "file": "sample_12_horizon_med.pdf",
            "math_mismatch": True,
            "text": (
                "Horizon Medical Lab\n"
                "TAX INVOICE\n"
                "Invoice No: INV-4519\n"
                "Date: 2026-11-14\n\n"
                "Item                         Qty   Unit Price    Amount\n"
                "-------------------------------------------------------\n"
                "Diagnostic Reagents            5       $80.00   $400.00\n"
                "Calibration Standards          2      $115.00   $230.00\n"
                "-------------------------------------------------------\n"
                "Subtotal                                        $630.00\n"
                "State Tax (6.0%)                                 $37.80\n"
                "County Tax (1.0%)                                 $6.30\n"
                "Grand Total                                     $699.10\n"
            ),
            "ground_truth": {
                "vendor": "Horizon Medical Lab",
                "invoice_number": "INV-4519",
                "date": "2026-11-14",
                "line_items": [
                    {"description": "Diagnostic Reagents", "quantity": 5.0, "unit_price": 80.0, "amount": 400.0},
                    {"description": "Calibration Standards", "quantity": 2.0, "unit_price": 115.0, "amount": 230.0},
                ],
                "tax": 44.10,
                "total": 699.10,
            },
        },
        # --- Layout 5: Messy Unstructured Text ---
        {
            "id": "sample_13_bluepeak_email",
            "layout": "messy_unstructured_text",
            "file": "sample_13_bluepeak_email.txt",
            "math_mismatch": False,
            "text": (
                "Hi Accounting,\n"
                "Please find the invoice from BluePeak Logistics (ref BP-904) dated 2026-10-05.\n"
                "We delivered 3 pallets of packaging ($120.00 each, $360.00) and 1 express surcharge ($45.00).\n"
                "Tax came to $32.40 and total billed is $437.40.\n"
                "Thanks!\n"
            ),
            "ground_truth": {
                "vendor": "BluePeak Logistics",
                "invoice_number": "BP-904",
                "date": "2026-10-05",
                "line_items": [
                    {"description": "pallets of packaging", "quantity": 3.0, "unit_price": 120.0, "amount": 360.0},
                    {"description": "express surcharge", "quantity": 1.0, "unit_price": 45.0, "amount": 45.0},
                ],
                "tax": 32.40,
                "total": 437.40,
            },
        },
        {
            "id": "sample_14_quickfix_note",
            "layout": "messy_unstructured_text",
            "file": "sample_14_quickfix_note.txt",
            "math_mismatch": True,
            "text": (
                "From: QuickFix HVAC Services\n"
                "Bill #QF-312 | Date: 2026-11-16\n"
                "Work completed: 2 compressor filter kits ($75.00 each, $150.00) and "
                "3 labor hours ($95.00 each, $285.00).\n"
                "Sales tax was $34.80 and grand total reads $489.80.\n"
            ),
            "ground_truth": {
                "vendor": "QuickFix HVAC Services",
                "invoice_number": "QF-312",
                "date": "2026-11-16",
                "line_items": [
                    {"description": "compressor filter kits", "quantity": 2.0, "unit_price": 75.0, "amount": 150.0},
                    {"description": "labor hours", "quantity": 3.0, "unit_price": 95.0, "amount": 285.0},
                ],
                "tax": 34.80,
                "total": 489.80,
            },
        },
        {
            "id": "sample_15_greenleaf_catering",
            "layout": "messy_unstructured_text",
            "file": "sample_15_greenleaf_catering.txt",
            "math_mismatch": False,
            "text": (
                "Invoice from GreenLeaf Catering (Ref GL-558), issued on November 12, 2026.\n"
                "Items: 4 lunch platters ($55.00 each, $220.00), 2 beverage dispensers ($30.00 each, $60.00).\n"
                "Sales tax is $22.40. Total due is $302.40.\n"
            ),
            "ground_truth": {
                "vendor": "GreenLeaf Catering",
                "invoice_number": "GL-558",
                "date": "2026-11-12",
                "line_items": [
                    {"description": "lunch platters", "quantity": 4.0, "unit_price": 55.0, "amount": 220.0},
                    {"description": "beverage dispensers", "quantity": 2.0, "unit_price": 30.0, "amount": 60.0},
                ],
                "tax": 22.40,
                "total": 302.40,
            },
        },
    ]

    manifest: Dict[str, Any] = {"samples": []}

    for s in samples:
        target_path = SAMPLE_DIR / s["file"]
        ext = target_path.suffix.lower()
        if ext == ".txt":
            _write_txt(target_path, s["text"])
        elif ext == ".png":
            _write_png(target_path, s["text"], title=s["ground_truth"]["vendor"])
        elif ext == ".pdf":
            _write_pdf(target_path, s["text"])

        if "companion_png" in s:
            _write_png(
                SAMPLE_DIR / s["companion_png"],
                s["text"],
                title=s["ground_truth"]["vendor"],
            )

        manifest["samples"].append(
            {
                "id": s["id"],
                "file": s["file"],
                "companion_png": s.get("companion_png"),
                "layout": s["layout"],
                "math_mismatch": s["math_mismatch"],
                "ground_truth": s["ground_truth"],
            }
        )

    gt_path = SAMPLE_DIR / "ground_truth.json"
    gt_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest["samples"]


if __name__ == "__main__":
    created = build_samples()
    print(f"Generated {len(created)} sample invoices in {SAMPLE_DIR}")

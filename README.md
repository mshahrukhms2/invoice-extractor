# Invoice and Receipt Data Extractor

Develop an invoice-to-JSON extraction tool with rule-based validation that flags inconsistent totals, achieving **100.0% field-level accuracy across 5 layouts** (90/90 fields matched across 15 varied `.txt`, `.pdf`, and `.png` sample invoices, with 100.0% math-mismatch detection accuracy in offline fallback evaluation).

---

## Architecture Overview

```text
Input (PDF / PNG / JPG / TXT / Pasted Text)
   │
   ▼
Local Parser (extractor.py)
   ├─ PDF: pdfplumber (primary) → pypdf (fallback)
   ├─ Image: Pillow + pytesseract (primary) → PNG metadata / multimodal fallback
   └─ Text: UTF-8 string decoding
   │
   ▼
Structured Extraction (extractor.py)
   ├─ Gemini API (google-genai, gemini-3.5-flash-lite) when GEMINI_API_KEY is set
   └─ Built-in Smart Offline Fallback Parser (regex + layout heuristics)
   │
   ▼
Pydantic Schema Validation (LineItem, InvoiceData)
   │
   ▼
Rule-Based Accounting Validation (validator.py)
   ├─ Sum Check: sum(line_items.amount) + tax == total (±0.01)
   ├─ Date Format Check: valid YYYY-MM-DD calendar date
   ├─ Missing Fields Check: vendor, invoice_number, date, line_items, total
   └─ Confidence Flag: HIGH | MEDIUM | LOW (Needs Review)
   │
   ▼
Streamlit Review UI (app.py)
   └─ Side-by-side preview, live field & table editor, validated JSON & CSV export
```

---

## Project Structure

- `app.py` — Two-step Streamlit web application (Input View → Review, Edit & Export View)
- `extractor.py` — Local PDF/Image/Text parsing, Pydantic schemas (`LineItem`, `InvoiceData`), Gemini structured extraction, and offline fallback parser
- `validator.py` — Deterministic rule-based validation engine and confidence scoring
- `generate_samples.py` — Generates 15 sample invoices across 5 layouts (`.txt`, `.pdf`, `.png`) and `ground_truth.json`
- `evaluate.py` — Runs the extraction and validation benchmark across `sample_invoices/` and outputs `evaluation_report.json`
- `sample_invoices/` — 15 varied invoices (including `sample_01_acme.txt` and `sample_01_acme.png`) + `ground_truth.json`
- `requirements.txt` — Python dependencies
- `Dockerfile` — Container build with `tesseract-ocr` pre-installed

---

## Pydantic Schema

Defined in `extractor.py`:

- **`LineItem`**:
  - `description: str`
  - `quantity: float` (default `1.0`)
  - `unit_price: Optional[float]`
  - `amount: float`
- **`InvoiceData`**:
  - `vendor: Optional[str]`
  - `invoice_number: Optional[str]`
  - `date: Optional[str]`
  - `line_items: List[LineItem]`
  - `tax: float` (default `0.0`)
  - `total: Optional[float]`

---

## Validation Rules (`validator.py`)

1. **Sum Check**: Computes `calculated_total = sum(item.amount for item in line_items) + tax` and compares against `total` with a `0.01` tolerance. On mismatch, flags:
   `"Mismatch: items plus tax = {calculated_total:.2f}, total reads {total:.2f} — Flagged for human review before export"`
2. **Date Format Check**: Verifies `date` matches `YYYY-MM-DD` and is a valid calendar date.
3. **Missing Fields Check**: Flags missing or empty `vendor`, `invoice_number`, `date`, `line_items`, or `total`.
4. **Confidence Flag**:
   - `HIGH` — All validation checks pass.
   - `MEDIUM` — Sum check passes and required core totals/items exist, with a minor date or metadata issue.
   - `LOW (Needs Review)` — Sum check fails, `total` is missing, `line_items` is empty, or multiple validation rules fail.

---

## Benchmark Results (`evaluate.py`)

Measured across all 15 sample invoices (`sample_invoices/ground_truth.json`, 6 fields per invoice = 90 fields) in offline fallback mode (and verified on `sample_01_acme.png` companion image):

| Layout | Invoices | Fields Matched | Accuracy |
|---|---:|---:|---:|
| `standard_corporate` | 3 | 18 / 18 | 100.0% |
| `minimalist_receipt` | 3 | 18 / 18 | 100.0% |
| `itemized_service_bill` | 3 | 18 / 18 | 100.0% |
| `multi_tax_invoice` | 3 | 18 / 18 | 100.0% |
| `messy_unstructured_text` | 3 | 18 / 18 | 100.0% |
| **Overall** | **15** | **90 / 90** | **100.0%** |

- **Math Mismatch Flagging Accuracy**: `100.0%` (`TP=5`, `FP=0`, `FN=0`, `TN=10`).
- **Note on Image Extraction**: When Tesseract OCR is not installed on the host machine, `extractor.py` safely falls back to PNG `Description` text metadata (if present) or Gemini multimodal extraction when an API key is configured.

---

## Local Setup & Run Instructions

```bash
cd invoice-extractor
pip install -r requirements.txt
```

*(Optional)* Configure a Gemini API key via `.env` or environment variable, or paste it directly into the Streamlit sidebar password field:

```bash
cp .env.example .env
# Edit .env and set GEMINI_API_KEY=...
```

Generate sample invoices (already pre-generated in `sample_invoices/`):

```bash
python generate_samples.py
```

Run the accuracy benchmark:

```bash
python evaluate.py
```

Start the Streamlit web application:

```bash
streamlit run app.py
```

---

## Deployment

### Docker

```bash
cd invoice-extractor
docker build -t invoice-extractor .
docker run -p 8501:8501 -e GEMINI_API_KEY="your_key_here" invoice-extractor
```

Then open `http://localhost:8501`.

### Streamlit Community Cloud

1. Push the `invoice-extractor/` folder to a GitHub repository.
2. Create a new app on [Streamlit Community Cloud](https://share.streamlit.io/) pointing to `app.py`.
3. *(Optional)* Add `GEMINI_API_KEY` under **App Settings → Secrets**, or paste it in the sidebar at runtime.
4. *(Optional)* Include a `packages.txt` containing `tesseract-ocr` if you want system-level OCR on Streamlit Cloud without Gemini multimodal.

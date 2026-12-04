import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
import io
import json
from pathlib import Path
import re

from app.integrations.llm.provider import ExtractionOutput, ExtractionProvider
from app.schemas.invoice import ExtractedInvoiceSchema, InvoiceLineItem
from app.services.ocr_service import OCRResult


GSTIN_RE = re.compile(r"\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z])\b")
INVALID_GSTIN_CANDIDATE_RE = re.compile(r"\bGSTIN\s*[:\-]?\s*([A-Z0-9]{10,18})\b", re.IGNORECASE)
INV_NO_RE = re.compile(
    r"(?:Invoice\s*(?:No|Number|#)|Bill\s*No|Inv\s*No)\s*[:\-]?\s*([A-Z0-9][A-Z0-9/\-]{1,40})",
    re.IGNORECASE,
)
DATE_RE = re.compile(
    r"(?:Invoice\s*Date|Bill\s*Date|Date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{2}[/-]\d{2}[/-]\d{4})",
    re.IGNORECASE,
)
DUE_DATE_RE = re.compile(
    r"(?:Due\s*Date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{2}[/-]\d{2}[/-]\d{4})",
    re.IGNORECASE,
)
SUPPLIER_RE = re.compile(r"(?:Supplier|Vendor|From|Billed\s*By|Seller)\s*[:\-]\s*(.+)", re.IGNORECASE)
BUYER_RE = re.compile(r"(?:Buyer|Billed\s*To|Bill\s*To|Customer)\s*[:\-]\s*(.+)", re.IGNORECASE)
POS_RE = re.compile(r"(?:Place\s*of\s*Supply|State)\s*[:\-]\s*(.+)", re.IGNORECASE)

MONEY_CAPTURE = r"(?:INR|Rs\.?|₹)?\s*([0-9,]+(?:\.[0-9]{1,2})?)"
TAXABLE_RE = re.compile(rf"(?:Taxable\s*(?:Value|Amount)|Sub\s*Total|Subtotal)\s*[:\-]?\s*{MONEY_CAPTURE}", re.IGNORECASE)
CGST_RE = re.compile(rf"CGST(?:\s*@?\s*\d+(?:\.\d+)?%?)?\s*[:\-]?\s*{MONEY_CAPTURE}", re.IGNORECASE)
SGST_RE = re.compile(rf"SGST(?:\s*@?\s*\d+(?:\.\d+)?%?)?\s*[:\-]?\s*{MONEY_CAPTURE}", re.IGNORECASE)
IGST_RE = re.compile(rf"IGST(?:\s*@?\s*\d+(?:\.\d+)?%?)?\s*[:\-]?\s*{MONEY_CAPTURE}", re.IGNORECASE)
CESS_RE = re.compile(rf"CESS\s*[:\-]?\s*{MONEY_CAPTURE}", re.IGNORECASE)
TOTAL_RE = re.compile(
    rf"(?:Grand\s*Total|Invoice\s*Total|Total\s*(?:Amount|Payable|Value)?)\s*[:\-]?\s*{MONEY_CAPTURE}",
    re.IGNORECASE,
)
LINE_ITEM_RE = re.compile(
    r"^\s*(?:\d+[.)]\s*)?(.+?)\s*\|\s*HSN[:\s]*([0-9]{4,8})?\s*\|\s*Qty[:\s]*([0-9.]+)\s*\|\s*Rate[:\s]*([0-9.,]+)\s*\|\s*Amt[:\s]*([0-9.,]+)(?:\s*\|\s*GST[:\s]*([0-9.]+)%?)?",
    re.IGNORECASE,
)


def _normalize_date(raw: str) -> str:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return raw


def _parse_money(raw: str | None) -> Decimal:
    if not raw:
        return Decimal("0.00")
    try:
        return Decimal(raw.replace(",", "").replace("₹", "").strip()).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return Decimal("0.00")


class DeterministicIndianInvoiceProvider(ExtractionProvider):
    """Rule-based Indian Tax Invoice parser with line/page source lineage."""

    def extract(self, ocr: OCRResult, file_path: Path, mime_type: str) -> ExtractionOutput:
        ext = file_path.suffix.lower()
        if ext == ".json":
            try:
                raw_obj = json.loads(file_path.read_text(encoding="utf-8"))
                if isinstance(raw_obj, dict):
                    schema = ExtractedInvoiceSchema.model_validate(raw_obj)
                    return ExtractionOutput(
                        schema=schema,
                        provider_name="structured-json-adapter",
                        model_version="schema-v1",
                        prompt_version="direct-json",
                    )
            except (json.JSONDecodeError, ValueError):
                pass

        if ext == ".csv" and "invoice_number" in ocr.full_text.lower():
            reader = csv.DictReader(io.StringIO(ocr.full_text))
            row = next(reader, None)
            if row:
                schema = ExtractedInvoiceSchema(
                    invoice_number=row.get("invoice_number", "").strip(),
                    invoice_date=_normalize_date(row.get("invoice_date", "")),
                    due_date=_normalize_date(row.get("due_date", "")),
                    supplier_name=row.get("supplier_name", "").strip(),
                    supplier_gstin=row.get("supplier_gstin", "").strip().upper(),
                    buyer_name=row.get("buyer_name", "").strip(),
                    buyer_gstin=row.get("buyer_gstin", "").strip().upper(),
                    place_of_supply=row.get("place_of_supply", "").strip(),
                    taxable_value=_parse_money(row.get("taxable_value")),
                    cgst_amount=_parse_money(row.get("cgst_amount")),
                    sgst_amount=_parse_money(row.get("sgst_amount")),
                    igst_amount=_parse_money(row.get("igst_amount")),
                    cess_amount=_parse_money(row.get("cess_amount")),
                    total_amount=_parse_money(row.get("total_amount")),
                    confidence=0.96,
                    field_confidences={"invoice_number": 0.98, "total_amount": 0.98, "supplier_gstin": 0.96},
                    source_references={"invoice_number": {"page": 1, "line": 2, "snippet": row.get("invoice_number", "")}},
                )
                return ExtractionOutput(
                    schema=schema,
                    provider_name="structured-csv-adapter",
                    model_version="csv-v1",
                    prompt_version="direct-csv",
                )

        return self._parse_ocr_lines(ocr)

    def _parse_ocr_lines(self, ocr: OCRResult) -> ExtractionOutput:
        source_refs: dict[str, dict] = {}
        field_confs: dict[str, float] = {}

        invoice_number = ""
        invoice_date = ""
        due_date = ""
        supplier_name = ""
        supplier_gstin = ""
        buyer_name = ""
        buyer_gstin = ""
        place_of_supply = ""
        taxable_value = Decimal("0.00")
        cgst_amount = Decimal("0.00")
        sgst_amount = Decimal("0.00")
        igst_amount = Decimal("0.00")
        cess_amount = Decimal("0.00")
        total_amount = Decimal("0.00")
        line_items: list[InvoiceLineItem] = []

        all_numbered_lines: list[tuple[int, int, str]] = []
        for page in ocr.pages:
            for idx, line in enumerate(page.lines, start=1):
                all_numbered_lines.append((page.page_number, idx, line))

        gstins_found: list[tuple[int, int, str, str]] = []
        for page_no, line_no, line in all_numbered_lines:
            if not supplier_name:
                m_sup = SUPPLIER_RE.search(line)
                if m_sup:
                    supplier_name = m_sup.group(1).strip()
                    source_refs["supplier_name"] = {"page": page_no, "line": line_no, "snippet": line}
                    field_confs["supplier_name"] = 0.94

            if not buyer_name:
                m_buy = BUYER_RE.search(line)
                if m_buy:
                    buyer_name = m_buy.group(1).strip()
                    source_refs["buyer_name"] = {"page": page_no, "line": line_no, "snippet": line}
                    field_confs["buyer_name"] = 0.92

            if not invoice_number:
                m_inv = INV_NO_RE.search(line)
                if m_inv:
                    invoice_number = m_inv.group(1).strip()
                    source_refs["invoice_number"] = {"page": page_no, "line": line_no, "snippet": line}
                    field_confs["invoice_number"] = 0.95

            if not invoice_date:
                m_dt = DATE_RE.search(line)
                if m_dt:
                    invoice_date = _normalize_date(m_dt.group(1))
                    source_refs["invoice_date"] = {"page": page_no, "line": line_no, "snippet": line}
                    field_confs["invoice_date"] = 0.94

            if not due_date:
                m_due = DUE_DATE_RE.search(line)
                if m_due:
                    due_date = _normalize_date(m_due.group(1))
                    source_refs["due_date"] = {"page": page_no, "line": line_no, "snippet": line}

            if not place_of_supply:
                m_pos = POS_RE.search(line)
                if m_pos:
                    place_of_supply = m_pos.group(1).strip()
                    source_refs["place_of_supply"] = {"page": page_no, "line": line_no, "snippet": line}

            for m_gstin in GSTIN_RE.finditer(line.upper()):
                gstins_found.append((page_no, line_no, m_gstin.group(1), line))
            if not gstins_found:
                m_bad_gstin = INVALID_GSTIN_CANDIDATE_RE.search(line.upper())
                if m_bad_gstin and not supplier_gstin:
                    supplier_gstin = m_bad_gstin.group(1).strip()
                    source_refs["supplier_gstin"] = {"page": page_no, "line": line_no, "snippet": line}
                    field_confs["supplier_gstin"] = 0.62

            m_tax = TAXABLE_RE.search(line)
            if m_tax:
                taxable_value = _parse_money(m_tax.group(1))
                source_refs["taxable_value"] = {"page": page_no, "line": line_no, "snippet": line}
                field_confs["taxable_value"] = 0.94

            m_cgst = CGST_RE.search(line)
            if m_cgst:
                cgst_amount = _parse_money(m_cgst.group(1))
                source_refs["cgst_amount"] = {"page": page_no, "line": line_no, "snippet": line}
                field_confs["cgst_amount"] = 0.94

            m_sgst = SGST_RE.search(line)
            if m_sgst:
                sgst_amount = _parse_money(m_sgst.group(1))
                source_refs["sgst_amount"] = {"page": page_no, "line": line_no, "snippet": line}
                field_confs["sgst_amount"] = 0.94

            m_igst = IGST_RE.search(line)
            if m_igst:
                igst_amount = _parse_money(m_igst.group(1))
                source_refs["igst_amount"] = {"page": page_no, "line": line_no, "snippet": line}
                field_confs["igst_amount"] = 0.94

            m_cess = CESS_RE.search(line)
            if m_cess:
                cess_amount = _parse_money(m_cess.group(1))
                source_refs["cess_amount"] = {"page": page_no, "line": line_no, "snippet": line}

            m_total = TOTAL_RE.search(line)
            if m_total and "sub" not in line.lower():
                total_amount = _parse_money(m_total.group(1))
                source_refs["total_amount"] = {"page": page_no, "line": line_no, "snippet": line}
                field_confs["total_amount"] = 0.95

            m_item = LINE_ITEM_RE.match(line)
            if m_item:
                qty = _parse_money(m_item.group(3))
                rate = _parse_money(m_item.group(4))
                amt = _parse_money(m_item.group(5))
                gst_pct = _parse_money(m_item.group(6) or "18")
                line_items.append(
                    InvoiceLineItem(
                        description=m_item.group(1).strip(),
                        hsn_sac=(m_item.group(2) or "").strip(),
                        quantity=qty,
                        rate=rate,
                        taxable_amount=amt,
                        gst_rate_pct=gst_pct,
                    )
                )

        # Assign supplier GSTIN (first GSTIN or explicitly labeled) & buyer GSTIN (second)
        for pno, lno, g_val, snip in gstins_found:
            if "buyer" in snip.lower() or "bill to" in snip.lower() or "recipient" in snip.lower():
                if not buyer_gstin:
                    buyer_gstin = g_val
                    source_refs["buyer_gstin"] = {"page": pno, "line": lno, "snippet": snip}
                    field_confs["buyer_gstin"] = 0.95
            elif not supplier_gstin:
                supplier_gstin = g_val
                source_refs["supplier_gstin"] = {"page": pno, "line": lno, "snippet": snip}
                field_confs["supplier_gstin"] = 0.96
            elif not buyer_gstin and g_val != supplier_gstin:
                buyer_gstin = g_val
                source_refs["buyer_gstin"] = {"page": pno, "line": lno, "snippet": snip}
                field_confs["buyer_gstin"] = 0.92

        # Infer supplier_name from top lines if not prefixed with "Supplier:"
        if not supplier_name and all_numbered_lines:
            for pno, lno, line in all_numbered_lines[:5]:
                low = line.lower()
                if "tax invoice" not in low and "invoice" not in low and len(line) > 3:
                    supplier_name = line.strip()
                    source_refs["supplier_name"] = {"page": pno, "line": lno, "snippet": line}
                    field_confs["supplier_name"] = 0.78
                    break

        # Confidence aggregation
        if not ocr.full_text.strip():
            overall_conf = ocr.ocr_confidence
        else:
            key_fields_present = sum(
                1
                for val in (
                    invoice_number,
                    invoice_date,
                    supplier_name,
                    supplier_gstin,
                    taxable_value > Decimal("0.00"),
                    total_amount > Decimal("0.00"),
                )
                if val
            )
            base_score = 0.45 + (key_fields_present / 6.0) * 0.50
            if ocr.quality_warnings:
                base_score = min(base_score, 0.72)
            overall_conf = round(min(ocr.ocr_confidence, base_score), 2)

        for key in ("invoice_number", "invoice_date", "supplier_name", "supplier_gstin", "taxable_value", "total_amount"):
            field_confs.setdefault(key, 0.30 if overall_conf < 0.6 else 0.75)

        schema = ExtractedInvoiceSchema(
            invoice_number=invoice_number,
            invoice_date=invoice_date,
            due_date=due_date,
            supplier_name=supplier_name,
            supplier_gstin=supplier_gstin,
            buyer_name=buyer_name,
            buyer_gstin=buyer_gstin,
            place_of_supply=place_of_supply,
            taxable_value=taxable_value,
            cgst_amount=cgst_amount,
            sgst_amount=sgst_amount,
            igst_amount=igst_amount,
            cess_amount=cess_amount,
            total_amount=total_amount,
            line_items=line_items,
            confidence=overall_conf,
            field_confidences=field_confs,
            source_references=source_refs,
        )
        return ExtractionOutput(
            schema=schema,
            provider_name="deterministic-indian-ocr",
            model_version="indian-invoice-rules-v1",
            prompt_version="schema-v1",
        )

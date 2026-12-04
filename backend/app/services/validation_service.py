from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.client import Client
from app.models.document import Document
from app.models.firm import Firm
from app.models.invoice import ExtractedInvoice, ValidationResult


GSTIN_FORMAT_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
VALID_STATE_CODES = {f"{i:02d}" for i in range(1, 39)} | {"97", "99"}
STANDARD_GST_SLABS = [Decimal("0"), Decimal("3"), Decimal("5"), Decimal("12"), Decimal("18"), Decimal("28")]


def _d(val: object) -> Decimal:
    if isinstance(val, Decimal):
        return val
    try:
        return Decimal(str(val or "0.00")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return Decimal("0.00")


def run_deterministic_validation(
    db: Session,
    *,
    firm: Firm,
    client: Client,
    document: Document,
    invoice: ExtractedInvoice,
) -> list[ValidationResult]:
    """Execute deterministic Python + Decimal validation rules and persist results."""
    db.query(ValidationResult).filter(
        ValidationResult.document_id == document.id,
        ValidationResult.firm_id == firm.id,
    ).delete()

    results: list[ValidationResult] = []
    firm_settings = firm.settings or {}
    conf_threshold = float(firm_settings.get("confidence_threshold", 0.85))
    high_value_limit = _d(firm_settings.get("high_value_approval_limit", "100000.00"))

    def add_rule(rule_id: str, rule_name: str, status: str, severity: str, explanation: str, evidence: dict) -> None:
        res = ValidationResult(
            firm_id=firm.id,
            document_id=document.id,
            rule_id=rule_id,
            rule_name=rule_name,
            status=status,
            severity=severity,
            explanation=explanation,
            evidence=evidence,
        )
        db.add(res)
        results.append(res)

    # VAL-001: Required invoice fields
    missing_fields = []
    if not invoice.invoice_number.strip():
        missing_fields.append("invoice_number")
    if not invoice.invoice_date.strip():
        missing_fields.append("invoice_date")
    if not invoice.supplier_name.strip():
        missing_fields.append("supplier_name")
    if _d(invoice.total_amount) <= Decimal("0.00"):
        missing_fields.append("total_amount")

    if missing_fields:
        add_rule(
            "VAL-001",
            "Required Invoice Fields",
            "fail",
            "high",
            f"Missing mandatory fields: {', '.join(missing_fields)}.",
            {"missing_fields": missing_fields},
        )
    else:
        add_rule(
            "VAL-001",
            "Required Invoice Fields",
            "pass",
            "low",
            "All mandatory invoice fields (number, date, supplier, total) are present.",
            {"invoice_number": invoice.invoice_number, "total_amount": str(invoice.total_amount)},
        )

    # VAL-002: Indian GSTIN format & buyer GSTIN match
    sup_gstin = invoice.supplier_gstin.strip().upper()
    if not sup_gstin:
        add_rule(
            "VAL-002",
            "Supplier GSTIN Validation",
            "warning",
            "medium",
            "Supplier GSTIN is blank; confirm whether supplier is unregistered under GST.",
            {"supplier_gstin": ""},
        )
    elif not GSTIN_FORMAT_RE.match(sup_gstin) or sup_gstin[:2] not in VALID_STATE_CODES:
        add_rule(
            "VAL-002",
            "Supplier GSTIN Validation",
            "fail",
            "high",
            f"Invalid Indian GSTIN '{sup_gstin}'. Expected 15-character PAN-based GSTIN with valid state code.",
            {"supplier_gstin": sup_gstin, "state_code": sup_gstin[:2]},
        )
    else:
        buyer_gstin = invoice.buyer_gstin.strip().upper()
        client_gstin = (client.gstin or "").strip().upper()
        if buyer_gstin and client_gstin and buyer_gstin != client_gstin:
            add_rule(
                "VAL-002",
                "Supplier & Buyer GSTIN Validation",
                "warning",
                "medium",
                f"Buyer GSTIN '{buyer_gstin}' differs from client GSTIN '{client_gstin}'. Verify correct client workspace.",
                {"supplier_gstin": sup_gstin, "buyer_gstin": buyer_gstin, "client_gstin": client_gstin},
            )
        else:
            add_rule(
                "VAL-002",
                "Supplier GSTIN Validation",
                "pass",
                "low",
                f"Valid Indian GSTIN '{sup_gstin}' (State Code {sup_gstin[:2]}).",
                {"supplier_gstin": sup_gstin, "state_code": sup_gstin[:2]},
            )

    # VAL-003: GST & Total Arithmetic (Decimal exact)
    taxable = _d(invoice.taxable_value)
    cgst = _d(invoice.cgst_amount)
    sgst = _d(invoice.sgst_amount)
    igst = _d(invoice.igst_amount)
    cess = _d(invoice.cess_amount)
    total = _d(invoice.total_amount)
    computed_total = (taxable + cgst + sgst + igst + cess).quantize(Decimal("0.01"))
    diff = abs(computed_total - total)

    tax_struct_errors: list[str] = []
    if (cgst > Decimal("0.00") or sgst > Decimal("0.00")) and igst > Decimal("0.00"):
        tax_struct_errors.append("Both CGST/SGST and IGST are non-zero on the same invoice.")
    if abs(cgst - sgst) > Decimal("0.05"):
        tax_struct_errors.append(f"CGST (₹{cgst}) and SGST (₹{sgst}) must match for intra-state supply.")
    if sup_gstin and len(sup_gstin) >= 2 and client.state_code:
        sup_state = sup_gstin[:2]
        if sup_state == client.state_code and igst > Decimal("0.00"):
            tax_struct_errors.append(f"Intra-state supplier ({sup_state}) billed IGST instead of CGST+SGST.")
        if sup_state != client.state_code and (cgst > Decimal("0.00") or sgst > Decimal("0.00")):
            tax_struct_errors.append(f"Inter-state supplier ({sup_state} -> {client.state_code}) billed CGST/SGST instead of IGST.")

    if diff > Decimal("1.00") or tax_struct_errors:
        detail_parts = []
        if diff > Decimal("1.00"):
            detail_parts.append(f"Taxable ({taxable}) + Taxes ({cgst + sgst + igst + cess}) = {computed_total}, but Invoice Total is {total} (diff ₹{diff}).")
        detail_parts.extend(tax_struct_errors)
        add_rule(
            "VAL-003",
            "GST & Total Arithmetic",
            "fail",
            "high",
            " ".join(detail_parts),
            {
                "taxable_value": str(taxable),
                "cgst": str(cgst),
                "sgst": str(sgst),
                "igst": str(igst),
                "cess": str(cess),
                "computed_total": str(computed_total),
                "extracted_total": str(total),
                "difference": str(diff),
            },
        )
    elif diff > Decimal("0.00"):
        add_rule(
            "VAL-003",
            "GST & Total Arithmetic",
            "warning",
            "low",
            f"Minor rounding difference of ₹{diff} between computed total (₹{computed_total}) and invoice total (₹{total}).",
            {"computed_total": str(computed_total), "extracted_total": str(total), "difference": str(diff)},
        )
    else:
        add_rule(
            "VAL-003",
            "GST & Total Arithmetic",
            "pass",
            "low",
            f"Exact Decimal arithmetic verified: ₹{taxable} + taxes ₹{cgst + sgst + igst + cess} = ₹{total}.",
            {"computed_total": str(computed_total), "extracted_total": str(total)},
        )

    # VAL-004: Line-item reconciliation
    if invoice.line_items:
        line_sum = sum((_d(item.get("taxable_amount")) for item in invoice.line_items), Decimal("0.00")).quantize(Decimal("0.01"))
        line_diff = abs(line_sum - taxable)
        if line_diff > Decimal("0.50"):
            add_rule(
                "VAL-004",
                "Line-Item Sum Check",
                "fail",
                "medium",
                f"Sum of {len(invoice.line_items)} line items (₹{line_sum}) does not match Taxable Value (₹{taxable}).",
                {"line_sum": str(line_sum), "taxable_value": str(taxable), "difference": str(line_diff)},
            )
        else:
            add_rule(
                "VAL-004",
                "Line-Item Sum Check",
                "pass",
                "low",
                f"Sum of {len(invoice.line_items)} line items (₹{line_sum}) matches Taxable Value.",
                {"line_sum": str(line_sum), "line_count": len(invoice.line_items)},
            )

    # VAL-005: Effective GST slab check
    total_gst = (cgst + sgst + igst).quantize(Decimal("0.01"))
    if taxable > Decimal("0.00"):
        effective_rate = ((total_gst / taxable) * Decimal("100")).quantize(Decimal("0.01"))
        nearest_slab = min(STANDARD_GST_SLABS, key=lambda s: abs(effective_rate - s))
        if abs(effective_rate - nearest_slab) > Decimal("0.75"):
            add_rule(
                "VAL-005",
                "GST Slab Rate Check",
                "warning",
                "medium",
                f"Effective GST rate {effective_rate}% does not match standard Indian GST slabs (0/5/12/18/28%).",
                {"effective_rate_pct": str(effective_rate), "nearest_slab_pct": str(nearest_slab)},
            )
        else:
            add_rule(
                "VAL-005",
                "GST Slab Rate Check",
                "pass",
                "low",
                f"Effective GST rate {effective_rate}% aligns with {nearest_slab}% GST slab.",
                {"effective_rate_pct": str(effective_rate), "matched_slab_pct": str(nearest_slab)},
            )

    # VAL-006: Date format & filing period consistency
    inv_date_str = invoice.invoice_date.strip()
    if inv_date_str:
        try:
            parsed_dt = datetime.strptime(inv_date_str, "%Y-%m-%d").date()
            if parsed_dt > date.today():
                add_rule(
                    "VAL-006",
                    "Invoice Date & Period",
                    "warning",
                    "medium",
                    f"Invoice date {inv_date_str} is in the future relative to today ({date.today().isoformat()}).",
                    {"invoice_date": inv_date_str, "period": document.period},
                )
            elif document.period and len(document.period) == 7 and inv_date_str[:7] != document.period:
                add_rule(
                    "VAL-006",
                    "Invoice Date & Period",
                    "warning",
                    "medium",
                    f"Invoice date {inv_date_str} falls outside selected filing period {document.period}. Verify ITC cutoff.",
                    {"invoice_date": inv_date_str, "period": document.period},
                )
            else:
                add_rule(
                    "VAL-006",
                    "Invoice Date & Period",
                    "pass",
                    "low",
                    f"Invoice date {inv_date_str} is valid and matches filing period {document.period}.",
                    {"invoice_date": inv_date_str, "period": document.period},
                )
        except ValueError:
            add_rule(
                "VAL-006",
                "Invoice Date & Period",
                "fail",
                "high",
                f"Unrecognized invoice date '{inv_date_str}'. Expected YYYY-MM-DD.",
                {"invoice_date": inv_date_str},
            )

    # VAL-007: Duplicate candidate detection (same firm + client)
    norm_inv_no = re.sub(r"[^A-Z0-9]", "", invoice.invoice_number.upper())
    dup_checksum_docs = db.scalars(
        select(Document).where(
            Document.firm_id == firm.id,
            Document.client_id == client.id,
            Document.checksum == document.checksum,
            Document.id != document.id,
        )
    ).all()

    dup_invoice_docs: list[dict] = []
    if norm_inv_no:
        candidate_invoices = db.scalars(
            select(ExtractedInvoice).where(
                ExtractedInvoice.firm_id == firm.id,
                ExtractedInvoice.client_id == client.id,
                ExtractedInvoice.document_id != document.id,
            )
        ).all()
        for other in candidate_invoices:
            other_norm = re.sub(r"[^A-Z0-9]", "", other.invoice_number.upper())
            if other_norm and other_norm == norm_inv_no:
                same_supplier = (
                    (sup_gstin and other.supplier_gstin.upper() == sup_gstin)
                    or (invoice.supplier_name.strip().lower() == other.supplier_name.strip().lower())
                    or (_d(other.total_amount) == total)
                )
                if same_supplier:
                    dup_invoice_docs.append(
                        {
                            "document_id": other.document_id,
                            "invoice_number": other.invoice_number,
                            "supplier_name": other.supplier_name,
                            "total_amount": str(other.total_amount),
                        }
                    )

    if dup_checksum_docs or dup_invoice_docs:
        add_rule(
            "VAL-007",
            "Duplicate Invoice Check",
            "fail",
            "high",
            "Potential duplicate detected within this client workspace (matching invoice number/supplier or identical file checksum).",
            {
                "matching_checksum_doc_ids": [d.id for d in dup_checksum_docs],
                "matching_invoices": dup_invoice_docs,
            },
        )
    else:
        add_rule(
            "VAL-007",
            "Duplicate Invoice Check",
            "pass",
            "low",
            "No duplicate invoice number or file checksum found in this client workspace.",
            {"checked_invoice_number": invoice.invoice_number},
        )

    # VAL-008: OCR confidence & high-value threshold
    if invoice.confidence < conf_threshold:
        add_rule(
            "VAL-008",
            "Confidence & Materiality Gate",
            "warning",
            "medium",
            f"Extraction confidence ({invoice.confidence:.0%}) is below firm threshold ({conf_threshold:.0%}). Human review required.",
            {"confidence": invoice.confidence, "threshold": conf_threshold},
        )
    elif total >= high_value_limit:
        add_rule(
            "VAL-008",
            "Confidence & Materiality Gate",
            "warning",
            "medium",
            f"High-value invoice (₹{total}) meets or exceeds firm review threshold (₹{high_value_limit}).",
            {"total_amount": str(total), "high_value_limit": str(high_value_limit)},
        )
    else:
        add_rule(
            "VAL-008",
            "Confidence & Materiality Gate",
            "pass",
            "low",
            f"Extraction confidence ({invoice.confidence:.0%}) meets firm threshold ({conf_threshold:.0%}).",
            {"confidence": invoice.confidence, "threshold": conf_threshold},
        )

    return results

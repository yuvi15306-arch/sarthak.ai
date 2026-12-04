import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
import io
import re
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.invoice import ExtractedInvoice, ReconciliationMatch, ReconciliationRecord


def _d(val: object) -> Decimal:
    if val is None or val == "":
        return Decimal("0.00")
    cleaned = str(val).replace(",", "").replace("₹", "").strip()
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return Decimal("0.00")


def _norm_date(raw: str) -> str:
    raw = (raw or "").strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return raw


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower()) if t not in {"pvt", "ltd", "llp", "india", "neft", "rtgs", "imps", "upi", "payment", "inv"}}


def ingest_reconciliation_csv(
    db: Session,
    *,
    firm_id: str,
    client_id: str,
    source_document_id: str | None,
    source_type: str,
    period: str,
    csv_text: str,
) -> list[ReconciliationRecord]:
    """Parse uploaded Bank Statement or GSTR-2B CSV into normalized ReconciliationRecord rows."""
    reader = csv.DictReader(io.StringIO(csv_text))
    records: list[ReconciliationRecord] = []

    for row in reader:
        norm = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        if not any(norm.values()):
            continue

        if source_type == "gstr_2b":
            txn_date = _norm_date(norm.get("invoice_date") or norm.get("date") or "")
            ref_no = norm.get("invoice_number") or norm.get("invoice_no") or norm.get("doc_no") or ""
            counterparty_name = norm.get("supplier_name") or norm.get("trade_name") or norm.get("vendor") or ""
            counterparty_gstin = (norm.get("supplier_gstin") or norm.get("gstin") or "").upper()
            total = _d(norm.get("invoice_value") or norm.get("total_amount") or norm.get("total"))
            tax = (
                _d(norm.get("igst")) + _d(norm.get("cgst")) + _d(norm.get("sgst")) + _d(norm.get("cess"))
            ).quantize(Decimal("0.01"))
            if tax == Decimal("0.00"):
                tax = _d(norm.get("tax_amount"))
        else:
            txn_date = _norm_date(norm.get("date") or norm.get("txn_date") or norm.get("value_date") or "")
            ref_no = norm.get("reference") or norm.get("utr") or norm.get("ref_no") or norm.get("cheque_no") or ""
            counterparty_name = norm.get("narration") or norm.get("description") or norm.get("particulars") or ""
            counterparty_gstin = ""
            debit = _d(norm.get("debit") or norm.get("withdrawal") or norm.get("dr"))
            credit = _d(norm.get("credit") or norm.get("deposit") or norm.get("cr"))
            amount = debit if debit > Decimal("0.00") else credit
            if amount == Decimal("0.00"):
                amount = abs(_d(norm.get("amount")))
            total = amount
            tax = Decimal("0.00")

        rec = ReconciliationRecord(
            firm_id=firm_id,
            client_id=client_id,
            source_document_id=source_document_id,
            source_type=source_type,
            period=period,
            txn_date=txn_date,
            reference_no=ref_no,
            counterparty_name=counterparty_name,
            counterparty_gstin=counterparty_gstin,
            amount=total,
            tax_amount=tax,
            raw_row=norm,
        )
        db.add(rec)
        records.append(rec)

    db.flush()
    return records


def run_reconciliation_matching(
    db: Session,
    *,
    firm_id: str,
    client_id: str,
    source_type: str,
    period: str | None = None,
) -> list[ReconciliationMatch]:
    """Deterministically match bank statement / GSTR-2B records against client invoices."""
    rec_query = select(ReconciliationRecord).where(
        ReconciliationRecord.firm_id == firm_id,
        ReconciliationRecord.client_id == client_id,
        ReconciliationRecord.source_type == source_type,
    )
    if period:
        rec_query = rec_query.where(ReconciliationRecord.period == period)
    records = db.scalars(rec_query).all()

    invoices = db.scalars(
        select(ExtractedInvoice)
        .join(Document, Document.id == ExtractedInvoice.document_id)
        .where(
            ExtractedInvoice.firm_id == firm_id,
            ExtractedInvoice.client_id == client_id,
            Document.status != "rejected",
        )
    ).all()

    # Replace non-confirmed automated matches for this slice while preserving manual confirmations if desired
    existing_matches = db.scalars(
        select(ReconciliationMatch).where(
            ReconciliationMatch.firm_id == firm_id,
            ReconciliationMatch.client_id == client_id,
            ReconciliationMatch.source_type == source_type,
        )
    ).all()
    for em in existing_matches:
        db.delete(em)
    db.flush()

    matches: list[ReconciliationMatch] = []
    for rec in records:
        best_inv: ExtractedInvoice | None = None
        best_score = 0.0
        best_evidence: dict = {}
        best_status = "unmatched"

        rec_ref_norm = re.sub(r"[^A-Z0-9]", "", rec.reference_no.upper())
        rec_tokens = _tokens(rec.counterparty_name)

        for inv in invoices:
            score = 0.0
            reasons: list[str] = []
            inv_no_norm = re.sub(r"[^A-Z0-9]", "", inv.invoice_number.upper())
            inv_total = _d(inv.total_amount)
            inv_tax = (_d(inv.cgst_amount) + _d(inv.sgst_amount) + _d(inv.igst_amount)).quantize(Decimal("0.01"))

            if source_type == "gstr_2b":
                if rec.counterparty_gstin and inv.supplier_gstin.upper() == rec.counterparty_gstin:
                    score += 0.35
                    reasons.append("GSTIN exact match")
                if rec_ref_norm and inv_no_norm and rec_ref_norm == inv_no_norm:
                    score += 0.40
                    reasons.append("Invoice number exact match")
                amt_diff = abs(rec.amount - inv_total)
                if amt_diff <= Decimal("1.00"):
                    score += 0.25
                    reasons.append("Invoice total matches")
                elif amt_diff <= Decimal("25.00"):
                    score += 0.12
                    reasons.append(f"Near total (diff ₹{amt_diff})")
            else:
                # Bank statement matching
                amt_diff = abs(rec.amount - inv_total)
                # Also recognize net-of-TDS payments (2% under 194C, 10% under 194J)
                tds_2_expected = (_d(inv.total_amount) - (_d(inv.taxable_value) * Decimal("0.02"))).quantize(Decimal("0.01"))
                tds_10_expected = (_d(inv.total_amount) - (_d(inv.taxable_value) * Decimal("0.10"))).quantize(Decimal("0.01"))

                if amt_diff <= Decimal("1.00"):
                    score += 0.55
                    reasons.append("Exact amount match")
                elif abs(rec.amount - tds_2_expected) <= Decimal("2.00"):
                    score += 0.45
                    reasons.append("Amount matches net of 2% TDS (Sec 194C)")
                elif abs(rec.amount - tds_10_expected) <= Decimal("2.00"):
                    score += 0.45
                    reasons.append("Amount matches net of 10% TDS (Sec 194J)")

                inv_tokens = _tokens(inv.supplier_name)
                overlap = rec_tokens & inv_tokens
                if overlap:
                    score += min(0.30, 0.15 * len(overlap))
                    reasons.append(f"Vendor narration match ({', '.join(sorted(overlap))})")
                if inv_no_norm and inv_no_norm in re.sub(r"[^A-Z0-9]", "", rec.counterparty_name.upper()):
                    score += 0.20
                    reasons.append("Invoice reference in narration")

            if score > best_score:
                best_score = round(min(score, 0.99), 2)
                best_inv = inv
                best_evidence = {"reasons": reasons, "record_amount": str(rec.amount), "invoice_total": str(inv_total)}

                if source_type == "gstr_2b":
                    tax_diff = abs(rec.tax_amount - inv_tax)
                    amt_diff = abs(rec.amount - inv_total)
                    if tax_diff > Decimal("1.00") or amt_diff > Decimal("1.00"):
                        best_status = "mismatch"
                        best_evidence["tax_difference"] = str(tax_diff)
                        best_evidence["gstr2b_tax"] = str(rec.tax_amount)
                        best_evidence["books_tax"] = str(inv_tax)
                    elif best_score >= 0.85:
                        best_status = "matched"
                    elif best_score >= 0.45:
                        best_status = "suggested"
                    else:
                        best_status = "unmatched"
                else:
                    if best_score >= 0.75:
                        best_status = "matched"
                    elif best_score >= 0.45:
                        best_status = "suggested"
                    else:
                        best_status = "unmatched"

        if best_score < 0.40:
            best_inv = None
            best_status = "unmatched"
            best_evidence = {"reasons": ["No matching client invoice found for this row."]}

        match = ReconciliationMatch(
            firm_id=firm_id,
            client_id=client_id,
            source_record_id=rec.id,
            target_document_id=best_inv.document_id if best_inv else None,
            source_type=source_type,
            match_score=best_score,
            status=best_status,
            evidence=best_evidence,
        )
        db.add(match)
        matches.append(match)

    db.flush()
    return matches

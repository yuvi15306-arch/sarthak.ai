from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.client import Client
from app.models.document import Document
from app.models.firm import Firm
from app.models.invoice import AccountingDraft, ExtractedInvoice, LedgerMapping


BUILTIN_KEYWORD_RULES: list[tuple[tuple[str, ...], str, bool]] = [
    (("aws", "amazon web", "google cloud", "azure", "zoho", "razorpay", "saas", "software", "cloud"), "Software & Cloud Subscriptions", True),
    (("airtel", "jio", "vodafone", "broadband", "internet", "telecom", "fiber"), "Telephone & Internet Charges", True),
    (("legal", "advocate", "consultant", "advisory", "audit", "chartered", "professional"), "Legal & Professional Fees", True),
    (("rent", "lease", "coworking", "wework", "premises"), "Office Rent", True),
    (("electricity", "power", "bescom", "tata power", "mseb", "utility"), "Electricity & Utilities", False),
    (("flight", "indigo", "vistara", "air india", "hotel", "travel", "uber", "ola"), "Travelling & Conveyance", True),
    (("delhivery", "bluedart", "courier", "freight", "logistics", "transport", "shipping"), "Freight & Courier Charges", True),
    (("paper", "stationery", "printing", "office supplies"), "Printing & Stationery", True),
    (("advertisement", "marketing", "meta", "google ads", "linkedin"), "Advertising & Marketing", True),
]


def _d(val: object) -> Decimal:
    return Decimal(str(val or "0.00")).quantize(Decimal("0.01"))


def _build_double_entry_lines(
    *,
    invoice: ExtractedInvoice,
    expense_ledger: str,
    party_ledger: str,
    itc_eligible: bool,
) -> list[dict]:
    taxable = _d(invoice.taxable_value)
    cgst = _d(invoice.cgst_amount)
    sgst = _d(invoice.sgst_amount)
    igst = _d(invoice.igst_amount)
    cess = _d(invoice.cess_amount)
    total = _d(invoice.total_amount)

    lines: list[dict] = []
    if itc_eligible:
        if taxable > Decimal("0.00"):
            lines.append({"ledger": expense_ledger, "side": "Dr", "amount": str(taxable)})
        if cgst > Decimal("0.00"):
            lines.append({"ledger": "Input CGST", "side": "Dr", "amount": str(cgst)})
        if sgst > Decimal("0.00"):
            lines.append({"ledger": "Input SGST", "side": "Dr", "amount": str(sgst)})
        if igst > Decimal("0.00"):
            lines.append({"ledger": "Input IGST", "side": "Dr", "amount": str(igst)})
        if cess > Decimal("0.00"):
            lines.append({"ledger": "Input GST Cess", "side": "Dr", "amount": str(cess)})
    else:
        # Ineligible ITC (e.g. Sec 17(5) blocked credit) capitalizes tax into expense
        lines.append({"ledger": f"{expense_ledger} (ITC Ineligible)", "side": "Dr", "amount": str((taxable + cgst + sgst + igst + cess).quantize(Decimal("0.01")))})

    dr_sum = sum((_d(l["amount"]) for l in lines), Decimal("0.00")).quantize(Decimal("0.01"))
    # Handle minor invoice rounding difference explicitly so Dr == Cr always holds
    if total > Decimal("0.00") and dr_sum != total:
        rounding_diff = (total - dr_sum).quantize(Decimal("0.01"))
        if abs(rounding_diff) <= Decimal("1.00"):
            if rounding_diff > Decimal("0.00"):
                lines.append({"ledger": "Round Off", "side": "Dr", "amount": str(rounding_diff)})
            else:
                lines.append({"ledger": "Round Off", "side": "Cr", "amount": str(abs(rounding_diff))})
        else:
            # Keep balanced against computed sum if invoice arithmetic itself failed
            total = dr_sum

    if not lines and total > Decimal("0.00"):
        lines.append({"ledger": expense_ledger, "side": "Dr", "amount": str(total)})

    lines.append({"ledger": party_ledger, "side": "Cr", "amount": str(total)})
    return lines


def suggest_accounting_draft(
    db: Session,
    *,
    firm: Firm,
    client: Client,
    document: Document,
    invoice: ExtractedInvoice,
) -> AccountingDraft:
    """Suggest ledger mapping from firm-approved rules (isolated by firm_id) and generate balanced Dr/Cr draft."""
    sup_gstin = invoice.supplier_gstin.strip().upper()
    sup_name = invoice.supplier_name.strip()
    sup_lower = sup_name.lower()

    mappings = db.scalars(
        select(LedgerMapping).where(LedgerMapping.firm_id == firm.id)
    ).all()

    matched_mapping: LedgerMapping | None = None
    # Priority 1: Client-specific GSTIN match
    for m in mappings:
        if m.client_id == client.id and sup_gstin and m.vendor_key.upper() == sup_gstin:
            matched_mapping = m
            break
    # Priority 2: Firm-wide GSTIN match
    if not matched_mapping and sup_gstin:
        for m in mappings:
            if m.client_id is None and m.vendor_key.upper() == sup_gstin:
                matched_mapping = m
                break
    # Priority 3: Vendor name substring match
    if not matched_mapping and sup_lower:
        for m in mappings:
            if m.client_id in (client.id, None) and m.vendor_key.lower() in sup_lower:
                matched_mapping = m
                break

    if matched_mapping:
        expense_ledger = matched_mapping.suggested_ledger
        voucher_type = matched_mapping.voucher_type
        itc_eligible = matched_mapping.itc_eligible
        source = "firm_learned_rule"
        conf = matched_mapping.confidence
    else:
        expense_ledger = "Office & Operating Expenses"
        voucher_type = "Purchase"
        itc_eligible = bool(sup_gstin)
        source = "default_fallback"
        conf = 0.68
        search_blob = " ".join(
            [sup_lower] + [str(li.get("description", "")).lower() for li in (invoice.line_items or [])]
        )
        for keywords, ledger_name, kw_itc in BUILTIN_KEYWORD_RULES:
            if any(kw in search_blob for kw in keywords):
                expense_ledger = ledger_name
                itc_eligible = kw_itc if sup_gstin else False
                source = "indian_ca_keyword_rule"
                conf = 0.84
                break

    party_ledger = sup_name or "Sundry Creditors"
    narration = (
        f"Being {expense_ledger} vide Inv No {invoice.invoice_number or 'N/A'} "
        f"dt {invoice.invoice_date or 'N/A'} from {party_ledger}"
    )

    lines = _build_double_entry_lines(
        invoice=invoice,
        expense_ledger=expense_ledger,
        party_ledger=party_ledger,
        itc_eligible=itc_eligible,
    )

    draft = db.scalar(select(AccountingDraft).where(AccountingDraft.document_id == document.id))
    if not draft:
        draft = AccountingDraft(
            firm_id=firm.id,
            client_id=client.id,
            document_id=document.id,
        )
        db.add(draft)

    draft.voucher_type = voucher_type
    draft.expense_ledger = expense_ledger
    draft.party_ledger = party_ledger
    draft.narration = narration
    draft.itc_eligible = itc_eligible
    draft.lines = lines
    draft.suggestion_source = source
    draft.suggestion_confidence = conf
    if draft.status not in ("approved", "exported"):
        draft.status = "draft"
    return draft


def rebuild_draft_lines(draft: AccountingDraft, invoice: ExtractedInvoice) -> None:
    """Recompute balanced Dr/Cr lines after human edits to invoice or ledger fields."""
    draft.party_ledger = invoice.supplier_name.strip() or draft.party_ledger
    draft.lines = _build_double_entry_lines(
        invoice=invoice,
        expense_ledger=draft.expense_ledger,
        party_ledger=draft.party_ledger,
        itc_eligible=draft.itc_eligible,
    )


def learn_firm_mapping(
    db: Session,
    *,
    firm_id: str,
    client_id: str | None,
    invoice: ExtractedInvoice,
    suggested_ledger: str,
    voucher_type: str,
    itc_eligible: bool,
    approved_by: str,
) -> LedgerMapping:
    """Persist approved correction strictly within firm_id (no cross-firm sharing)."""
    vendor_key = invoice.supplier_gstin.strip().upper() or invoice.supplier_name.strip().lower()
    if not vendor_key:
        vendor_key = "unknown_vendor"

    existing = db.scalar(
        select(LedgerMapping).where(
            LedgerMapping.firm_id == firm_id,
            LedgerMapping.client_id == client_id,
            LedgerMapping.vendor_key == vendor_key,
        )
    )
    if existing:
        existing.suggested_ledger = suggested_ledger
        existing.voucher_type = voucher_type
        existing.itc_eligible = itc_eligible
        existing.approved_by = approved_by
        existing.confidence = 0.98
        return existing

    mapping = LedgerMapping(
        firm_id=firm_id,
        client_id=client_id,
        vendor_key=vendor_key,
        vendor_display_name=invoice.supplier_name.strip() or vendor_key,
        suggested_ledger=suggested_ledger,
        voucher_type=voucher_type,
        itc_eligible=itc_eligible,
        confidence=0.98,
        approved_by=approved_by,
    )
    db.add(mapping)
    return mapping

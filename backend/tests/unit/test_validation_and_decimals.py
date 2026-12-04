from decimal import Decimal
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.core.security import hash_password
from app.models.client import Client
from app.models.document import Document
from app.models.firm import Firm
from app.models.invoice import ExtractedInvoice
from app.models.user import User
from app.services.ledger_suggestion import suggest_accounting_draft
from app.services.ocr_service import run_ocr
from app.services.pdf_generator import build_invoice_pdf_bytes
from app.services.validation_service import run_deterministic_validation


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)()


def test_gst_arithmetic_and_interstate_validation():
    db = _make_memory_db()
    firm = Firm(name="Test CA Firm", settings={"confidence_threshold": 0.85, "high_value_approval_limit": "100000.00"})
    db.add(firm)
    db.flush()
    user = User(firm_id=firm.id, full_name="Tester", email="t@test.in", password_hash=hash_password("Pass1234!"), role="partner")
    db.add(user)
    db.flush()
    client = Client(firm_id=firm.id, client_name="Maharashtra Client", gstin="27AABCK4910N1Z5", state_code="27")
    db.add(client)
    db.flush()
    doc = Document(
        firm_id=firm.id,
        client_id=client.id,
        uploaded_by=user.id,
        original_filename="inv.pdf",
        storage_path="inv.pdf",
        file_type=".pdf",
        period="2026-11",
        checksum="abc123",
    )
    db.add(doc)
    db.flush()

    # Deliberate arithmetic mismatch + bad GSTIN
    inv = ExtractedInvoice(
        firm_id=firm.id,
        client_id=client.id,
        document_id=doc.id,
        invoice_number="INV-99",
        invoice_date="2026-11-10",
        supplier_name="Bad Vendor",
        supplier_gstin="27INVALID",
        taxable_value=Decimal("10000.00"),
        cgst_amount=Decimal("900.00"),
        sgst_amount=Decimal("900.00"),
        igst_amount=Decimal("0.00"),
        total_amount=Decimal("12500.00"),  # Should be 11800.00
        confidence=0.92,
    )
    db.add(inv)
    db.flush()

    results = run_deterministic_validation(db, firm=firm, client=client, document=doc, invoice=inv)
    by_id = {r.rule_id: r for r in results}
    assert by_id["VAL-002"].status == "fail"
    assert by_id["VAL-003"].status == "fail"
    assert "11800.00" in by_id["VAL-003"].explanation


def test_double_entry_draft_always_balances_in_decimal():
    db = _make_memory_db()
    firm = Firm(name="Test CA Firm", settings={})
    db.add(firm)
    db.flush()
    user = User(firm_id=firm.id, full_name="Tester", email="t2@test.in", password_hash=hash_password("Pass1234!"), role="partner")
    db.add(user)
    db.flush()
    client = Client(firm_id=firm.id, client_name="Client A", gstin="27AABCK4910N1Z5", state_code="27")
    db.add(client)
    db.flush()
    doc = Document(
        firm_id=firm.id,
        client_id=client.id,
        uploaded_by=user.id,
        original_filename="aws.pdf",
        storage_path="aws.pdf",
        file_type=".pdf",
        period="2026-11",
        checksum="def456",
    )
    db.add(doc)
    db.flush()
    inv = ExtractedInvoice(
        firm_id=firm.id,
        client_id=client.id,
        document_id=doc.id,
        invoice_number="AWS-101",
        invoice_date="2026-11-12",
        supplier_name="Amazon Web Services India Pvt Ltd",
        supplier_gstin="27AAICA3891B1Z2",
        taxable_value=Decimal("10000.00"),
        cgst_amount=Decimal("900.00"),
        sgst_amount=Decimal("900.00"),
        total_amount=Decimal("11800.00"),
        confidence=0.95,
    )
    db.add(inv)
    db.flush()

    draft = suggest_accounting_draft(db, firm=firm, client=client, document=doc, invoice=inv)
    dr_total = sum(Decimal(l["amount"]) for l in draft.lines if l["side"] == "Dr")
    cr_total = sum(Decimal(l["amount"]) for l in draft.lines if l["side"] == "Cr")
    assert dr_total == Decimal("11800.00")
    assert cr_total == Decimal("11800.00")
    assert draft.expense_ledger == "Software & Cloud Subscriptions"


def test_pdf_generator_and_ocr_roundtrip(tmp_path: Path):
    pdf_bytes = build_invoice_pdf_bytes(
        [
            "TAX INVOICE",
            "Supplier: Test Logistics Pvt Ltd",
            "Supplier GSTIN: 27AAACT1234A1Z5",
            "Invoice Number: TL/2026/01",
            "Invoice Date: 2026-11-15",
            "Taxable Value: INR 5,000.00",
            "CGST @ 9%: INR 450.00",
            "SGST @ 9%: INR 450.00",
            "Grand Total: INR 5,900.00",
        ]
    )
    pdf_file = tmp_path / "roundtrip.pdf"
    pdf_file.write_bytes(pdf_bytes)
    ocr = run_ocr(pdf_file, ".pdf")
    assert "TL/2026/01" in ocr.full_text
    assert "27AAACT1234A1Z5" in ocr.full_text

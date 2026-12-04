from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import BASE_DIR, settings
from app.core.security import hash_password
from app.integrations.storage.local_storage import save_firm_file, validate_upload
from app.models.client import Client, MissingDocumentReminder
from app.models.document import Document
from app.models.firm import Firm
from app.models.invoice import LedgerMapping
from app.models.user import User
from app.services.approval_service import decide_document_review
from app.services.document_intake import process_invoice_document
from app.services.pdf_generator import build_invoice_pdf_bytes
from app.services.reconciliation_service import ingest_reconciliation_csv, run_reconciliation_matching


def _make_blurry_scan_png() -> bytes:
    img = Image.new("RGB", (260, 180), color=(240, 238, 232))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 250, 170], outline=(160, 155, 145), width=2)
    draw.text((22, 24), "CASH MEMO / RECEIPT", fill=(130, 130, 130))
    draw.text((22, 54), "Shree Ganesh Hardware", fill=(150, 150, 150))
    draw.text((22, 82), "Inv: [illegible smudge]", fill=(165, 165, 165))
    draw.text((22, 112), "Total: Rs. 2,450.00", fill=(140, 140, 140))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _create_and_process_doc(
    db: Session,
    *,
    firm_id: str,
    client_id: str,
    user_id: str,
    filename: str,
    content: bytes,
    period: str,
    document_kind: str = "purchase_invoice",
) -> Document:
    ext, checksum = validate_upload(filename, content)
    saved_path = save_firm_file(firm_id, client_id, filename, content)
    mime_map = {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".csv": "text/csv",
    }
    doc = Document(
        firm_id=firm_id,
        client_id=client_id,
        uploaded_by=user_id,
        original_filename=filename,
        storage_path=str(saved_path),
        file_type=ext,
        mime_type=mime_map.get(ext, "application/octet-stream"),
        file_size_bytes=len(content),
        document_kind=document_kind,
        period=period,
        status="received",
        checksum=checksum,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    if document_kind in ("purchase_invoice", "sales_invoice", "expense_bill"):
        process_invoice_document(db, document_id=doc.id, actor_user_id=user_id)
        db.refresh(doc)
    return doc


def _write_sample_upload_pack() -> None:
    sample_dir = BASE_DIR / "sample_invoices"
    sample_dir.mkdir(parents=True, exist_ok=True)
    sample_pdf = build_invoice_pdf_bytes(
        [
            "TAX INVOICE",
            "Supplier: Tata Teleservices (Maharashtra) Ltd",
            "Supplier GSTIN: 27AAACT2438A1Z9",
            "Buyer: Kaveri Precision Tools Pvt Ltd",
            "Buyer GSTIN: 27AABCK4910N1Z5",
            "Invoice Number: TTML/MH/26-27/9921",
            "Invoice Date: 2026-11-22",
            "Place of Supply: Maharashtra (27)",
            "1. Enterprise ILL 200Mbps Fiber | HSN: 998422 | Qty: 1 | Rate: 12000.00 | Amt: 12000.00 | GST: 18%",
            "Taxable Value: INR 12,000.00",
            "CGST @ 9%: INR 1,080.00",
            "SGST @ 9%: INR 1,080.00",
            "Grand Total: INR 14,160.00",
        ],
        title="Sample Upload - Tata Teleservices Invoice",
    )
    (sample_dir / "sample_tata_fiber_nov2026.pdf").write_bytes(sample_pdf)

    sample_err_pdf = build_invoice_pdf_bytes(
        [
            "TAX INVOICE",
            "Supplier: Metro Industrial Bearings",
            "Supplier GSTIN: 27AABCM9911Q1Z2",
            "Buyer: Kaveri Precision Tools Pvt Ltd",
            "Buyer GSTIN: 27AABCK4910N1Z5",
            "Invoice Number: MIB/2026/310",
            "Invoice Date: 2026-11-24",
            "1. SKF Taper Roller Bearings | HSN: 848210 | Qty: 10 | Rate: 2500.00 | Amt: 25000.00 | GST: 18%",
            "Taxable Value: INR 25,000.00",
            "CGST @ 9%: INR 2,250.00",
            "SGST @ 9%: INR 2,250.00",
            "Grand Total: INR 30,500.00",
        ],
        title="Sample Arithmetic Error Invoice",
    )
    (sample_dir / "sample_arithmetic_mismatch.pdf").write_bytes(sample_err_pdf)


def seed_demo_data(db: Session) -> None:
    """Populate two isolated CA firms and realistic Indian GST fixtures if DB is empty."""
    firm_count = db.scalar(select(func.count(Firm.id))) or 0
    if firm_count > 0:
        return

    _write_sample_upload_pack()

    # --- FIRM A: Mehta & Associates, Chartered Accountants ---
    firm_a = Firm(
        name="Mehta & Associates, Chartered Accountants",
        registration_number="FRN-114892W",
        city="Mumbai",
        plan="growth",
        settings={
            "confidence_threshold": 0.85,
            "high_value_approval_limit": "100000.00",
            "default_period": "2026-11",
            "baseline_minutes_per_invoice": 4.5,
            "retention_days": 2555,
        },
    )
    db.add(firm_a)
    db.flush()

    partner_a = User(
        firm_id=firm_a.id,
        full_name="CA Arjun Mehta",
        email="arjun@mehtaca.in",
        password_hash=hash_password("DemoPass@2026"),
        role="partner",
    )
    reviewer_a = User(
        firm_id=firm_a.id,
        full_name="Priya Deshmukh",
        email="priya@mehtaca.in",
        password_hash=hash_password("DemoPass@2026"),
        role="reviewer",
    )
    preparer_a = User(
        firm_id=firm_a.id,
        full_name="Rohit Kulkarni",
        email="rohit@mehtaca.in",
        password_hash=hash_password("DemoPass@2026"),
        role="preparer",
    )
    readonly_a = User(
        firm_id=firm_a.id,
        full_name="Neha Joshi (Audit Observer)",
        email="audit@mehtaca.in",
        password_hash=hash_password("DemoPass@2026"),
        role="read_only",
    )
    db.add_all([partner_a, reviewer_a, preparer_a, readonly_a])
    db.flush()

    client_kaveri = Client(
        firm_id=firm_a.id,
        client_name="Kaveri Precision Tools Pvt Ltd",
        gstin="27AABCK4910N1Z5",
        pan="AABCK4910N",
        state_code="27",
        primary_contact_name="Suresh Nair",
        primary_contact_email="accounts@kaveritools.in",
        accounting_software="TallyPrime",
        accounting_settings={"default_voucher": "Purchase", "tds_applicable": True},
    )
    client_narmada = Client(
        firm_id=firm_a.id,
        client_name="Narmada Foods & Organics LLP",
        gstin="24AABCN8122E1Z2",
        pan="AABCN8122E",
        state_code="24",
        primary_contact_name="Bhumi Patel",
        primary_contact_email="finance@narmadaorganics.in",
        accounting_software="Zoho Books",
        accounting_settings={"default_voucher": "Purchase"},
    )
    db.add_all([client_kaveri, client_narmada])
    db.flush()

    # Firm-specific learned mapping for Mehta & Associates
    db.add(
        LedgerMapping(
            firm_id=firm_a.id,
            client_id=client_kaveri.id,
            vendor_key="29AABCR4819K1Z3",
            vendor_display_name="Razorpay Software Pvt Ltd",
            suggested_ledger="Payment Gateway & SaaS Charges",
            voucher_type="Purchase",
            itc_eligible=True,
            confidence=0.98,
            approved_by=partner_a.id,
        )
    )
    db.commit()

    # Seed Kaveri invoices (Period 2026-11)
    # 1. Clean inter-state invoice (Razorpay -> Karnataka 29 -> IGST 18%)
    _create_and_process_doc(
        db,
        firm_id=firm_a.id,
        client_id=client_kaveri.id,
        user_id=preparer_a.id,
        filename="INV_Razorpay_Nov2026.pdf",
        period="2026-11",
        content=build_invoice_pdf_bytes(
            [
                "TAX INVOICE",
                "Supplier: Razorpay Software Pvt Ltd",
                "Supplier GSTIN: 29AABCR4819K1Z3",
                "Buyer: Kaveri Precision Tools Pvt Ltd",
                "Buyer GSTIN: 27AABCK4910N1Z5",
                "Invoice Number: RZP/26-27/11842",
                "Invoice Date: 2026-11-05",
                "Place of Supply: Maharashtra (27)",
                "1. RazorpayX Payroll & Gateway Plan | HSN: 998314 | Qty: 1 | Rate: 25000.00 | Amt: 25000.00 | GST: 18%",
                "Taxable Value: INR 25,000.00",
                "IGST @ 18%: INR 4,500.00",
                "Grand Total: INR 29,500.00",
            ],
            title="Razorpay Tax Invoice",
        ),
    )

    # 2. Clean intra-state invoice (BlueDart -> Approved by Reviewer for immediate Export demo)
    doc_bluedart = _create_and_process_doc(
        db,
        firm_id=firm_a.id,
        client_id=client_kaveri.id,
        user_id=preparer_a.id,
        filename="INV_BlueDart_4418.pdf",
        period="2026-11",
        content=build_invoice_pdf_bytes(
            [
                "TAX INVOICE",
                "Supplier: BlueDart Express Ltd",
                "Supplier GSTIN: 27AAACB0446L1Z8",
                "Buyer: Kaveri Precision Tools Pvt Ltd",
                "Buyer GSTIN: 27AABCK4910N1Z5",
                "Invoice Number: BD/2026-27/4418",
                "Invoice Date: 2026-11-08",
                "Place of Supply: Maharashtra (27)",
                "1. Air Express Component Dispatch | HSN: 996812 | Qty: 1 | Rate: 12000.00 | Amt: 12000.00 | GST: 18%",
                "Taxable Value: INR 12,000.00",
                "CGST @ 9%: INR 1,080.00",
                "SGST @ 9%: INR 1,080.00",
                "Grand Total: INR 14,160.00",
            ],
            title="BlueDart Express Invoice",
        ),
    )
    decide_document_review(
        db,
        document=doc_bluedart,
        user=reviewer_a,
        action="approved",
        comments="Verified consignment note and GSTIN; ready for Tally export.",
        remember_mapping=True,
    )

    # 3. Arithmetic mismatch invoice (Taxable 40,000 + 7,200 = 47,200, printed Total 48,900)
    _create_and_process_doc(
        db,
        firm_id=firm_a.id,
        client_id=client_kaveri.id,
        user_id=preparer_a.id,
        filename="INV_ApexIndustrial_ArithmeticError.pdf",
        period="2026-11",
        content=build_invoice_pdf_bytes(
            [
                "TAX INVOICE",
                "Supplier: Apex Industrial Supplies",
                "Supplier GSTIN: 27AABCA6612P1Z4",
                "Buyer: Kaveri Precision Tools Pvt Ltd",
                "Buyer GSTIN: 27AABCK4910N1Z5",
                "Invoice Number: AIS/26-27/704",
                "Invoice Date: 2026-11-11",
                "Place of Supply: Maharashtra (27)",
                "1. CNC Carbide Inserts Pack | HSN: 820900 | Qty: 20 | Rate: 2000.00 | Amt: 40000.00 | GST: 18%",
                "Taxable Value: INR 40,000.00",
                "CGST @ 9%: INR 3,600.00",
                "SGST @ 9%: INR 3,600.00",
                "Grand Total: INR 48,900.00",
            ],
            title="Apex Industrial Supplies Invoice",
        ),
    )

    # 4. Duplicate invoice (same invoice number BD/2026-27/4418 & supplier BlueDart)
    _create_and_process_doc(
        db,
        firm_id=firm_a.id,
        client_id=client_kaveri.id,
        user_id=preparer_a.id,
        filename="INV_BlueDart_4418_ResentCopy.pdf",
        period="2026-11",
        content=build_invoice_pdf_bytes(
            [
                "TAX INVOICE - DUPLICATE COPY",
                "Supplier: BlueDart Express Ltd",
                "Supplier GSTIN: 27AAACB0446L1Z8",
                "Buyer: Kaveri Precision Tools Pvt Ltd",
                "Buyer GSTIN: 27AABCK4910N1Z5",
                "Invoice Number: BD/2026-27/4418",
                "Invoice Date: 2026-11-08",
                "Taxable Value: INR 12,000.00",
                "CGST @ 9%: INR 1,080.00",
                "SGST @ 9%: INR 1,080.00",
                "Grand Total: INR 14,160.00",
            ],
            title="BlueDart Duplicate Copy",
        ),
    )

    # 5. Invalid GSTIN + Prior Period cutoff warning
    _create_and_process_doc(
        db,
        firm_id=firm_a.id,
        client_id=client_kaveri.id,
        user_id=preparer_a.id,
        filename="INV_SuryaLogistics_BadGSTIN.pdf",
        period="2026-11",
        content=build_invoice_pdf_bytes(
            [
                "TAX INVOICE",
                "Supplier: Surya Freight & Logistics",
                "Supplier GSTIN: 27BADGST1234",
                "Buyer: Kaveri Precision Tools Pvt Ltd",
                "Buyer GSTIN: 27AABCK4910N1Z5",
                "Invoice Number: SFL/881",
                "Invoice Date: 2026-10-19",
                "Taxable Value: INR 18,000.00",
                "CGST @ 9%: INR 1,620.00",
                "SGST @ 9%: INR 1,620.00",
                "Grand Total: INR 21,240.00",
            ],
            title="Surya Freight Invoice",
        ),
    )

    # 6. Blurry low-res PNG scan (needs review / re-upload)
    _create_and_process_doc(
        db,
        firm_id=firm_a.id,
        client_id=client_kaveri.id,
        user_id=preparer_a.id,
        filename="scan_petty_cash_blurry.png",
        period="2026-11",
        content=_make_blurry_scan_png(),
    )

    # Seed Narmada Foods invoice (Client 2)
    _create_and_process_doc(
        db,
        firm_id=firm_a.id,
        client_id=client_narmada.id,
        user_id=preparer_a.id,
        filename="INV_Zoho_Nov2026.pdf",
        period="2026-11",
        content=build_invoice_pdf_bytes(
            [
                "TAX INVOICE",
                "Supplier: Zoho Corporation Pvt Ltd",
                "Supplier GSTIN: 33AAACZ2211M1Z1",
                "Buyer: Narmada Foods & Organics LLP",
                "Buyer GSTIN: 24AABCN8122E1Z2",
                "Invoice Number: ZOHO/IN/26-9081",
                "Invoice Date: 2026-11-12",
                "Place of Supply: Gujarat (24)",
                "1. Zoho Books Professional Annual Prorata | HSN: 998314 | Qty: 1 | Rate: 15000.00 | Amt: 15000.00 | GST: 18%",
                "Taxable Value: INR 15,000.00",
                "IGST @ 18%: INR 2,700.00",
                "Grand Total: INR 17,700.00",
            ],
            title="Zoho Corporation Invoice",
        ),
    )

    # Seed Bank Statement & GSTR-2B CSVs for Kaveri Precision Tools
    bank_csv = (
        "date,reference,narration,debit,credit\n"
        "2026-11-06,UTR40918273,NEFT RAZORPAY SOFTWARE RZP/26-27/11842,29500.00,0.00\n"
        "2026-11-10,UTR40919901,NEFT BLUEDART EXPRESS BD/2026-27/4418 NET OF TDS,13920.00,0.00\n"
        "2026-11-18,UTR40921400,UPI SHARMA CATERERS DIWALI SWEETS,6450.00,0.00\n"
    )
    bank_doc = _create_and_process_doc(
        db,
        firm_id=firm_a.id,
        client_id=client_kaveri.id,
        user_id=preparer_a.id,
        filename="kaveri_hdfc_nov2026.csv",
        period="2026-11",
        document_kind="bank_statement",
        content=bank_csv.encode("utf-8"),
    )
    ingest_reconciliation_csv(
        db,
        firm_id=firm_a.id,
        client_id=client_kaveri.id,
        source_document_id=bank_doc.id,
        source_type="bank_statement",
        period="2026-11",
        csv_text=bank_csv,
    )
    run_reconciliation_matching(
        db, firm_id=firm_a.id, client_id=client_kaveri.id, source_type="bank_statement", period="2026-11"
    )
    bank_doc.status = "validated"

    gstr2b_csv = (
        "supplier_gstin,supplier_name,invoice_number,invoice_date,invoice_value,igst,cgst,sgst\n"
        "29AABCR4819K1Z3,Razorpay Software Pvt Ltd,RZP/26-27/11842,2026-11-05,29500.00,4500.00,0.00,0.00\n"
        "27AAACB0446L1Z8,BlueDart Express Ltd,BD/2026-27/4418,2026-11-08,14160.00,0.00,1080.00,1080.00\n"
        "27AABCA6612P1Z4,Apex Industrial Supplies,AIS/26-27/704,2026-11-11,47200.00,0.00,3600.00,3600.00\n"
    )
    gstr_doc = _create_and_process_doc(
        db,
        firm_id=firm_a.id,
        client_id=client_kaveri.id,
        user_id=preparer_a.id,
        filename="kaveri_gstr2b_nov2026.csv",
        period="2026-11",
        document_kind="gstr_2b",
        content=gstr2b_csv.encode("utf-8"),
    )
    ingest_reconciliation_csv(
        db,
        firm_id=firm_a.id,
        client_id=client_kaveri.id,
        source_document_id=gstr_doc.id,
        source_type="gstr_2b",
        period="2026-11",
        csv_text=gstr2b_csv,
    )
    run_reconciliation_matching(
        db, firm_id=firm_a.id, client_id=client_kaveri.id, source_type="gstr_2b", period="2026-11"
    )
    gstr_doc.status = "validated"

    # Missing document reminders
    db.add_all(
        [
            MissingDocumentReminder(
                firm_id=firm_a.id,
                client_id=client_kaveri.id,
                period="2026-11",
                expected_item="Airtel Business Fiber Bill (Nov 2026)",
                category="purchase_invoice",
                status="drafted",
                draft_message=(
                    "Dear Suresh Nair team,\n\nFor period 2026-11 bookkeeping & GST preparation, we are awaiting: "
                    "Airtel Business Fiber Bill (Nov 2026).\nPlease upload the PDF via your firm portal.\n\n"
                    "Regards,\nMehta & Associates"
                ),
            ),
            MissingDocumentReminder(
                firm_id=firm_a.id,
                client_id=client_narmada.id,
                period="2026-11",
                expected_item="GSTR-2B JSON/CSV Download (Nov 2026)",
                category="gstr_2b",
                status="missing",
                draft_message=(
                    "Dear Bhumi Patel team,\n\nPlease share the Nov 2026 GSTR-2B CSV export so we can reconcile ITC before GSTR-3B review.\n\n"
                    "Regards,\nMehta & Associates"
                ),
            ),
        ]
    )
    db.commit()

    # --- FIRM B: Rao & Iyer LLP (Strict Tenant Isolation Demo) ---
    firm_b = Firm(
        name="Rao & Iyer LLP, Chartered Accountants",
        registration_number="FRN-009314S",
        city="Bengaluru",
        plan="pilot",
        settings={
            "confidence_threshold": 0.85,
            "high_value_approval_limit": "75000.00",
            "default_period": "2026-11",
            "baseline_minutes_per_invoice": 5.0,
            "retention_days": 2555,
        },
    )
    db.add(firm_b)
    db.flush()

    partner_b = User(
        firm_id=firm_b.id,
        full_name="CA Kavita Rao",
        email="kavita@raoiyer.in",
        password_hash=hash_password("DemoPass@2026"),
        role="partner",
    )
    db.add(partner_b)
    db.flush()

    client_deccan = Client(
        firm_id=firm_b.id,
        client_name="Deccan Cloud Systems Pvt Ltd",
        gstin="29AABCD7721K1Z8",
        pan="AABCD7721K",
        state_code="29",
        primary_contact_name="Vikram Hegde",
        primary_contact_email="ap@deccancloud.in",
        accounting_software="TallyPrime",
    )
    db.add(client_deccan)
    db.commit()

    _create_and_process_doc(
        db,
        firm_id=firm_b.id,
        client_id=client_deccan.id,
        user_id=partner_b.id,
        filename="INV_AWS_India_Nov2026.pdf",
        period="2026-11",
        content=build_invoice_pdf_bytes(
            [
                "TAX INVOICE",
                "Supplier: Amazon Web Services India Pvt Ltd",
                "Supplier GSTIN: 27AAICA3891B1Z2",
                "Buyer: Deccan Cloud Systems Pvt Ltd",
                "Buyer GSTIN: 29AABCD7721K1Z8",
                "Invoice Number: AWS-IN-2026-5591",
                "Invoice Date: 2026-11-14",
                "Place of Supply: Karnataka (29)",
                "1. Cloud Infrastructure Usage | HSN: 998315 | Qty: 1 | Rate: 60000.00 | Amt: 60000.00 | GST: 18%",
                "Taxable Value: INR 60,000.00",
                "IGST @ 18%: INR 10,800.00",
                "Grand Total: INR 70,800.00",
            ],
            title="AWS India Invoice",
        ),
    )

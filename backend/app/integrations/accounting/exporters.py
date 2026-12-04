import csv
import io
import xml.etree.ElementTree as ET

from app.models.client import Client
from app.models.document import Document
from app.models.invoice import AccountingDraft, ExtractedInvoice


def export_tally_csv(items: list[tuple[Document, Client, ExtractedInvoice, AccountingDraft]]) -> str:
    """Generate TallyPrime voucher-import compatible CSV from approved accounting drafts."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Voucher Date",
            "Voucher Type",
            "Voucher Number",
            "Client Name",
            "Party Ledger",
            "Party GSTIN",
            "Expense Ledger",
            "Taxable Amount",
            "CGST Amount",
            "SGST Amount",
            "IGST Amount",
            "Cess Amount",
            "Total Amount",
            "ITC Eligible",
            "Narration",
            "Document ID",
        ]
    )
    for doc, client, inv, draft in items:
        writer.writerow(
            [
                inv.invoice_date,
                draft.voucher_type,
                inv.invoice_number,
                client.client_name,
                draft.party_ledger,
                inv.supplier_gstin,
                draft.expense_ledger,
                str(inv.taxable_value),
                str(inv.cgst_amount),
                str(inv.sgst_amount),
                str(inv.igst_amount),
                str(inv.cess_amount),
                str(inv.total_amount),
                "Yes" if draft.itc_eligible else "No",
                draft.narration,
                doc.id,
            ]
        )
    return buf.getvalue()


def export_zoho_books_csv(items: list[tuple[Document, Client, ExtractedInvoice, AccountingDraft]]) -> str:
    """Generate Zoho Books Vendor Bills CSV export."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Bill Date",
            "Bill Number",
            "Vendor Name",
            "Vendor GSTIN",
            "Account",
            "Item Tax Amount",
            "SubTotal",
            "Total",
            "Currency Code",
            "GST Treatment",
            "Notes",
        ]
    )
    for _doc, _client, inv, draft in items:
        tax_total = inv.cgst_amount + inv.sgst_amount + inv.igst_amount + inv.cess_amount
        gst_treatment = "business_gst" if inv.supplier_gstin else "business_none"
        writer.writerow(
            [
                inv.invoice_date,
                inv.invoice_number,
                inv.supplier_name,
                inv.supplier_gstin,
                draft.expense_ledger,
                str(tax_total),
                str(inv.taxable_value),
                str(inv.total_amount),
                inv.currency,
                gst_treatment,
                draft.narration,
            ]
        )
    return buf.getvalue()


def export_tally_xml(items: list[tuple[Document, Client, ExtractedInvoice, AccountingDraft]]) -> str:
    """Generate TallyPrime ENVELOPE XML import payload for approved vouchers."""
    envelope = ET.Element("ENVELOPE")
    header = ET.SubElement(envelope, "HEADER")
    ET.SubElement(header, "TALLYREQUEST").text = "Import Data"
    body = ET.SubElement(envelope, "BODY")
    import_data = ET.SubElement(body, "IMPORTDATA")
    req_desc = ET.SubElement(import_data, "REQUESTDESC")
    ET.SubElement(req_desc, "REPORTNAME").text = "Vouchers"
    req_data = ET.SubElement(import_data, "REQUESTDATA")

    for _doc, _client, inv, draft in items:
        tally_msg = ET.SubElement(req_data, "TALLYMESSAGE", {"xmlns:UDF": "TallyUDF"})
        voucher = ET.SubElement(
            tally_msg,
            "VOUCHER",
            {"VCHTYPE": draft.voucher_type, "ACTION": "Create"},
        )
        ET.SubElement(voucher, "DATE").text = inv.invoice_date.replace("-", "")
        ET.SubElement(voucher, "VOUCHERTYPENAME").text = draft.voucher_type
        ET.SubElement(voucher, "VOUCHERNUMBER").text = inv.invoice_number
        ET.SubElement(voucher, "PARTYLEDGERNAME").text = draft.party_ledger
        ET.SubElement(voucher, "PARTYGSTIN").text = inv.supplier_gstin
        ET.SubElement(voucher, "NARRATION").text = draft.narration

        for line in draft.lines:
            entry = ET.SubElement(voucher, "ALLLEDGERENTRIES.LIST")
            ET.SubElement(entry, "LEDGERNAME").text = str(line["ledger"])
            is_deemed_positive = "Yes" if line["side"] == "Dr" else "No"
            ET.SubElement(entry, "ISDEEMEDPOSITIVE").text = is_deemed_positive
            signed_amt = f"-{line['amount']}" if line["side"] == "Dr" else str(line["amount"])
            ET.SubElement(entry, "AMOUNT").text = signed_amt

    ET.indent(envelope, space="  ")
    return ET.tostring(envelope, encoding="unicode", xml_declaration=True)


def export_review_pack_csv(items: list[tuple[Document, Client, ExtractedInvoice, AccountingDraft]]) -> str:
    """Generate Monthly CA Partner Review Pack CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Period",
            "Client",
            "Client GSTIN",
            "Document File",
            "Status",
            "Supplier",
            "Supplier GSTIN",
            "Invoice No",
            "Invoice Date",
            "Taxable Value",
            "CGST",
            "SGST",
            "IGST",
            "Total Amount",
            "Mapped Ledger",
            "ITC Eligible",
            "Confidence",
        ]
    )
    for doc, client, inv, draft in items:
        writer.writerow(
            [
                doc.period,
                client.client_name,
                client.gstin or "",
                doc.original_filename,
                doc.status,
                inv.supplier_name,
                inv.supplier_gstin,
                inv.invoice_number,
                inv.invoice_date,
                str(inv.taxable_value),
                str(inv.cgst_amount),
                str(inv.sgst_amount),
                str(inv.igst_amount),
                str(inv.total_amount),
                draft.expense_ledger,
                "Yes" if draft.itc_eligible else "No",
                f"{inv.confidence:.2f}",
            ]
        )
    return buf.getvalue()

from fastapi.testclient import TestClient

from app.main import app
from app.services.pdf_generator import build_invoice_pdf_bytes


def _login(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"email": email, "password": "DemoPass@2026"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_tenant_isolation_and_rbac_and_end_to_end_export():
    with TestClient(app) as client:
        firm_a_partner = _login(client, "arjun@mehtaca.in")
        firm_a_preparer = _login(client, "rohit@mehtaca.in")
        firm_a_readonly = _login(client, "audit@mehtaca.in")
        firm_b_partner = _login(client, "kavita@raoiyer.in")

        # 1. Tenant isolation: Firm A and Firm B see strictly their own clients
        clients_a = client.get("/api/clients", headers=firm_a_partner).json()
        clients_b = client.get("/api/clients", headers=firm_b_partner).json()
        assert all("Deccan Cloud" not in c["client_name"] for c in clients_a)
        assert len(clients_b) == 1
        assert clients_b[0]["client_name"] == "Deccan Cloud Systems Pvt Ltd"

        # Firm B partner cannot access Firm A's client workspace
        kaveri_id = clients_a[0]["id"]
        forbidden_get = client.get(f"/api/clients/{kaveri_id}", headers=firm_b_partner)
        assert forbidden_get.status_code == 404

        # 2. RBAC checks: read_only cannot upload; preparer cannot approve/export
        pdf_bytes = build_invoice_pdf_bytes(
            [
                "TAX INVOICE",
                "Supplier: Airtel Business Services",
                "Supplier GSTIN: 27AAACA8821D1Z3",
                "Buyer: Kaveri Precision Tools Pvt Ltd",
                "Buyer GSTIN: 27AABCK4910N1Z5",
                "Invoice Number: AIR/MH/26-27/7731",
                "Invoice Date: 2026-11-20",
                "Taxable Value: INR 8,000.00",
                "CGST @ 9%: INR 720.00",
                "SGST @ 9%: INR 720.00",
                "Grand Total: INR 9,440.00",
            ]
        )

        ro_upload = client.post(
            "/api/documents/upload",
            headers=firm_a_readonly,
            data={"client_id": kaveri_id, "period": "2026-11", "run_sync": "true"},
            files={"file": ("airtel_nov2026.pdf", pdf_bytes, "application/pdf")},
        )
        assert ro_upload.status_code == 403

        # Preparer uploads valid PDF -> becomes validated
        prep_upload = client.post(
            "/api/documents/upload",
            headers=firm_a_preparer,
            data={"client_id": kaveri_id, "period": "2026-11", "run_sync": "true"},
            files={"file": ("airtel_nov2026.pdf", pdf_bytes, "application/pdf")},
        )
        assert prep_upload.status_code == 201, prep_upload.text
        doc_id = prep_upload.json()["document"]["id"]
        assert prep_upload.json()["document"]["status"] == "validated"

        # Preparer cannot approve
        prep_approve = client.post(
            f"/api/documents/{doc_id}/review",
            headers=firm_a_preparer,
            json={"action": "approved", "comments": "Trying to approve", "remember_mapping": True},
        )
        assert prep_approve.status_code == 403

        # Partner approves
        partner_approve = client.post(
            f"/api/documents/{doc_id}/review",
            headers=firm_a_partner,
            json={"action": "approved", "comments": "Verified Airtel bill", "remember_mapping": True},
        )
        assert partner_approve.status_code == 200
        assert partner_approve.json()["document"]["status"] == "approved"

        # Export Tally CSV and Tally XML for this approved doc
        exp_csv = client.post(
            "/api/exports",
            headers=firm_a_partner,
            json={"document_ids": [doc_id], "format": "tally_csv"},
        )
        assert exp_csv.status_code == 200
        assert "AIR/MH/26-27/7731" in exp_csv.text
        assert "Telephone & Internet Charges" in exp_csv.text

        exp_xml = client.post(
            "/api/exports",
            headers=firm_a_partner,
            json={"document_ids": [doc_id], "format": "tally_xml"},
        )
        assert exp_xml.status_code == 200
        assert "<VOUCHER" in exp_xml.text
        assert "AIR/MH/26-27/7731" in exp_xml.text

        # Audit events recorded
        audits = client.get("/api/audit-events", headers=firm_a_partner).json()
        assert any(ev["action"] == "records.exported" for ev in audits)


def test_never_exports_unapproved_and_correction_revalidates_and_reconciles():
    with TestClient(app) as client:
        firm_a_partner = _login(client, "arjun@mehtaca.in")
        firm_b_partner = _login(client, "kavita@raoiyer.in")

        # Find the seeded Apex Industrial arithmetic-error invoice
        queue = client.get("/api/review-queue", headers=firm_a_partner).json()
        apex_item = next(q for q in queue if "Apex Industrial" in (q["extracted_invoice"]["supplier_name"] or ""))
        apex_doc_id = apex_item["document"]["id"]
        assert apex_item["document"]["status"] == "needs_review"
        assert apex_item["fail_count"] >= 1

        # 1. Attempting to export an unapproved needs_review document MUST fail
        bad_export = client.post(
            "/api/exports",
            headers=firm_a_partner,
            json={"document_ids": [apex_doc_id], "format": "tally_csv"},
        )
        assert bad_export.status_code == 400

        # 2. Correcting the total_amount to exact sum (47200.00) re-validates VAL-003 to pass
        corrected = client.patch(
            f"/api/documents/{apex_doc_id}/invoice",
            headers=firm_a_partner,
            json={
                "total_amount": "47200.00",
                "expense_ledger": "Raw Materials & Consumables",
                "remember_mapping": True,
            },
        )
        assert corrected.status_code == 200
        ws = corrected.json()
        val_by_id = {v["rule_id"]: v for v in ws["validation_results"]}
        assert val_by_id["VAL-003"]["status"] == "pass"
        assert ws["document"]["status"] == "validated"

        # 3. Learned mapping is strictly isolated to Firm A (Firm B cannot see it)
        mappings_a = client.get("/api/ledger-mappings", headers=firm_a_partner).json()
        mappings_b = client.get("/api/ledger-mappings", headers=firm_b_partner).json()
        assert any(m["suggested_ledger"] == "Raw Materials & Consumables" for m in mappings_a)
        assert all(m["suggested_ledger"] != "Raw Materials & Consumables" for m in mappings_b)

        # 4. Reconciliation endpoint returns Kaveri GSTR-2B & bank statement matches
        kaveri_id = client.get("/api/clients", headers=firm_a_partner).json()[0]["id"]
        gstr_matches = client.get(
            f"/api/reconciliation/matches?client_id={kaveri_id}&source_type=gstr_2b",
            headers=firm_a_partner,
        ).json()
        assert len(gstr_matches) >= 3
        bank_matches = client.get(
            f"/api/reconciliation/matches?client_id={kaveri_id}&source_type=bank_statement",
            headers=firm_a_partner,
        ).json()
        assert any("194C" in " ".join(m["evidence"].get("reasons", [])) for m in bank_matches)


import { useState } from "react";
import { Upload, Building2, FileWarning } from "lucide-react";
import { api } from "../api/client";
import type { ClientStats, DocumentUploadResponse } from "../types/api";

interface Props {
  clients: ClientStats[];
  selectedClientId: string;
  period: string;
  canUpload: boolean;
  onRefreshAll: () => Promise<void>;
  onOpenReviewForDoc: (docId: string) => void;
}

export function IntakeView({
  clients,
  selectedClientId,
  period,
  canUpload,
  onRefreshAll,
  onOpenReviewForDoc,
}: Props) {
  const [clientId, setClientId] = useState(selectedClientId || clients[0]?.id || "");
  const [uploadPeriod, setUploadPeriod] = useState(period || "2026-11");
  const [docKind, setDocKind] = useState("purchase_invoice");
  const [files, setFiles] = useState<FileList | null>(null);
  const [uploading, setUploading] = useState(false);
  const [results, setResults] = useState<DocumentUploadResponse[]>([]);
  const [error, setError] = useState<string | null>(null);

  // New client form
  const [newClientName, setNewClientName] = useState("");
  const [newClientGstin, setNewClientGstin] = useState("");
  const [newContactName, setNewContactName] = useState("");
  const [newContactEmail, setNewContactEmail] = useState("");
  const [newSoftware, setNewSoftware] = useState("TallyPrime");
  const [creatingClient, setCreatingClient] = useState(false);

  const effectiveClientId = clientId || clients[0]?.id || "";

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!files || files.length === 0 || !effectiveClientId) return;
    setError(null);
    setUploading(true);
    const batchResults: DocumentUploadResponse[] = [];
    try {
      for (const file of Array.from(files)) {
        const fd = new FormData();
        fd.append("client_id", effectiveClientId);
        fd.append("period", uploadPeriod);
        fd.append("document_kind", docKind);
        fd.append("run_sync", "true");
        fd.append("file", file);
        const res = await api.uploadDocument(fd);
        batchResults.push(res);
      }
      setResults(batchResults);
      setFiles(null);
      await onRefreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleCreateClient = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newClientName.trim()) return;
    setError(null);
    setCreatingClient(true);
    try {
      const created = await api.createClient({
        client_name: newClientName.trim(),
        gstin: newClientGstin.trim() || undefined,
        primary_contact_name: newContactName.trim(),
        primary_contact_email: newContactEmail.trim(),
        accounting_software: newSoftware,
      });
      setClientId(created.id);
      setNewClientName("");
      setNewClientGstin("");
      setNewContactName("");
      setNewContactEmail("");
      await onRefreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create client.");
    } finally {
      setCreatingClient(false);
    }
  };

  return (
    <div style={{ display: "grid", gridTemplateColumns: "1.2fr 1fr", gap: 18, alignItems: "start" }}>
      <div className="card">
        <div className="card-header">
          <div>
            <h2>Document Intake & Extraction Pipeline</h2>
            <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
              Upload single or batch PDFs, invoice scans (PNG/JPG), structured CSV/JSON invoices, or Bank/GSTR-2B CSVs.
            </div>
          </div>
        </div>

        {!canUpload && (
          <div className="banner banner-info" style={{ marginBottom: 12 }}>
            Read-only role cannot upload documents. Switch to Preparer, Reviewer, or Partner to ingest files.
          </div>
        )}

        {error && (
          <div className="banner banner-error" style={{ marginBottom: 12 }}>
            <span style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <FileWarning size={15} /> {error}
            </span>
          </div>
        )}

        <form onSubmit={handleUpload} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="form-grid-2">
            <div className="field-group">
              <label>Client Workspace</label>
              <select
                value={effectiveClientId}
                onChange={(e) => setClientId(e.target.value)}
                disabled={!canUpload}
              >
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.client_name} ({c.gstin || "No GSTIN"})
                  </option>
                ))}
              </select>
            </div>

            <div className="field-group">
              <label>Filing Period (YYYY-MM)</label>
              <input
                value={uploadPeriod}
                onChange={(e) => setUploadPeriod(e.target.value)}
                placeholder="2026-11"
                disabled={!canUpload}
              />
            </div>
          </div>

          <div className="form-grid-2">
            <div className="field-group">
              <label>Document Type</label>
              <select
                value={docKind}
                onChange={(e) => setDocKind(e.target.value)}
                disabled={!canUpload}
              >
                <option value="purchase_invoice">Purchase Invoice (PDF / Image / CSV / JSON)</option>
                <option value="expense_bill">Expense Bill / Receipt</option>
                <option value="sales_invoice">Sales Invoice</option>
                <option value="bank_statement">Bank Statement CSV (for Matching)</option>
                <option value="gstr_2b">GSTR-2B CSV (for GST Reconciliation)</option>
              </select>
            </div>

            <div className="field-group">
              <label>Select File(s)</label>
              <input
                type="file"
                multiple
                accept=".pdf,.png,.jpg,.jpeg,.webp,.csv,.txt,.json"
                onChange={(e) => setFiles(e.target.files)}
                disabled={!canUpload}
              />
            </div>
          </div>

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 4 }}>
            <span style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
              Sample files available on disk in <code>backend/sample_invoices/</code>
            </span>
            <button
              className="btn btn-primary"
              type="submit"
              disabled={!canUpload || uploading || !files || files.length === 0}
            >
              <Upload size={15} />
              {uploading ? "Running OCR & Validation..." : "Upload & Process"}
            </button>
          </div>
        </form>

        {results.length > 0 && (
          <div style={{ marginTop: 18, borderTop: "1px solid var(--border)", paddingTop: 14 }}>
            <h3 style={{ margin: "0 0 8px", fontSize: "13px" }}>Batch Processing Summary</h3>
            <div style={{ display: "grid", gap: 8 }}>
              {results.map((r) => (
                <div
                  key={r.document.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    border: "1px solid var(--border)",
                    borderRadius: 6,
                    padding: "8px 10px",
                  }}
                >
                  <div>
                    <strong>{r.document.original_filename}</strong>
                    <div style={{ fontSize: "11.5px", color: "var(--ink-muted)" }}>
                      {r.message} {r.duplicate_checksum_detected ? "• Identical file checksum detected!" : ""}
                    </div>
                  </div>
                  <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <span className={`badge badge-${r.document.status}`}>{r.document.status}</span>
                    {["purchase_invoice", "sales_invoice", "expense_bill"].includes(r.document.document_kind) && (
                      <button
                        className="btn btn-sm"
                        type="button"
                        onClick={() => onOpenReviewForDoc(r.document.id)}
                      >
                        Inspect
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-header">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Building2 size={16} />
            <h2>Add Client Workspace</h2>
          </div>
        </div>
        <form onSubmit={handleCreateClient} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div className="field-group">
            <label>Legal Entity / Client Name</label>
            <input
              value={newClientName}
              onChange={(e) => setNewClientName(e.target.value)}
              placeholder="e.g., Sahyadri Engineering Works Pvt Ltd"
              disabled={!canUpload}
              required
            />
          </div>
          <div className="field-group">
            <label>GSTIN (15 characters, optional)</label>
            <input
              className="mono"
              value={newClientGstin}
              onChange={(e) => setNewClientGstin(e.target.value.toUpperCase())}
              placeholder="27AABCS1234D1Z5"
              maxLength={15}
              disabled={!canUpload}
            />
          </div>
          <div className="form-grid-2">
            <div className="field-group">
              <label>Primary Contact</label>
              <input
                value={newContactName}
                onChange={(e) => setNewContactName(e.target.value)}
                placeholder="Finance Manager"
                disabled={!canUpload}
              />
            </div>
            <div className="field-group">
              <label>Contact Email</label>
              <input
                type="email"
                value={newContactEmail}
                onChange={(e) => setNewContactEmail(e.target.value)}
                placeholder="accounts@client.in"
                disabled={!canUpload}
              />
            </div>
          </div>
          <div className="field-group">
            <label>Target Accounting Software</label>
            <select
              value={newSoftware}
              onChange={(e) => setNewSoftware(e.target.value)}
              disabled={!canUpload}
            >
              <option value="TallyPrime">TallyPrime</option>
              <option value="Zoho Books">Zoho Books</option>
              <option value="Busy Accounting">Busy Accounting</option>
              <option value="Excel / CSV">Excel / CSV</option>
            </select>
          </div>
          <button className="btn" type="submit" disabled={!canUpload || creatingClient}>
            {creatingClient ? "Creating..." : "Create Client Workspace"}
          </button>
        </form>
      </div>
    </div>
  );
}

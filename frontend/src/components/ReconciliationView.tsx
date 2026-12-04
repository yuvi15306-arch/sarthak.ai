import { useEffect, useState } from "react";
import { RefreshCw, Upload, Check, X } from "lucide-react";
import { api } from "../api/client";
import type { ClientStats, ReconciliationMatch } from "../types/api";
import { formatINR, formatStatusLabel } from "../utils/format";

interface Props {
  clients: ClientStats[];
  selectedClientId: string;
  period: string;
  canRun: boolean;
  canApprove: boolean;
  onRefreshAll: () => Promise<void>;
}

export function ReconciliationView({
  clients,
  selectedClientId,
  period,
  canRun,
  canApprove,
  onRefreshAll,
}: Props) {
  const [clientId, setClientId] = useState(selectedClientId || clients[0]?.id || "");
  const [sourceType, setSourceType] = useState<"gstr_2b" | "bank_statement">("gstr_2b");
  const [matches, setMatches] = useState<ReconciliationMatch[]>([]);
  const [loading, setLoading] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const effectiveClientId = selectedClientId || clientId || clients[0]?.id || "";

  const loadMatches = async () => {
    if (!effectiveClientId) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.getReconciliationMatches(effectiveClientId, sourceType, period || undefined);
      setMatches(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load reconciliation matches.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadMatches();
  }, [effectiveClientId, sourceType, period]);

  const handleUploadCsv = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !effectiveClientId) return;
    setError(null);
    setBanner(null);
    try {
      const fd = new FormData();
      fd.append("client_id", effectiveClientId);
      fd.append("period", period || "2026-11");
      fd.append("document_kind", sourceType);
      fd.append("run_sync", "true");
      fd.append("file", file);
      const res = await api.uploadDocument(fd);
      setBanner(res.message);
      await loadMatches();
      await onRefreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV upload failed.");
    } finally {
      e.target.value = "";
    }
  };

  const handleRerun = async () => {
    if (!effectiveClientId) return;
    setError(null);
    const res = await api.runReconciliation(effectiveClientId, sourceType, period || undefined);
    setBanner(`Re-matched ${res.total_rows} rows (${res.matched} matched cleanly).`);
    await loadMatches();
  };

  const handleDecide = async (matchId: string, status: "matched" | "rejected" | "mismatch") => {
    await api.decideReconciliationMatch(matchId, status);
    await loadMatches();
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="card">
        <div className="card-header">
          <div>
            <h2>GST & Bank Statement Reconciliation</h2>
            <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
              Matches uploaded CSV statements & GSTR-2B downloads against client invoices—no bank login credentials required.
            </div>
          </div>

          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            {!selectedClientId && (
              <select value={effectiveClientId} onChange={(e) => setClientId(e.target.value)}>
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.client_name}
                  </option>
                ))}
              </select>
            )}
            <button
              className={`btn btn-sm ${sourceType === "gstr_2b" ? "btn-primary" : ""}`}
              onClick={() => setSourceType("gstr_2b")}
            >
              GSTR-2B Comparison
            </button>
            <button
              className={`btn btn-sm ${sourceType === "bank_statement" ? "btn-primary" : ""}`}
              onClick={() => setSourceType("bank_statement")}
            >
              Bank Statement Matching
            </button>
          </div>
        </div>

        <div style={{ display: "flex", gap: 10, alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", marginBottom: 14 }}>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            {canRun && (
              <label className="btn btn-sm" style={{ cursor: "pointer" }}>
                <Upload size={14} />
                Upload {sourceType === "gstr_2b" ? "GSTR-2B CSV" : "Bank Statement CSV"}
                <input type="file" accept=".csv" hidden onChange={handleUploadCsv} />
              </label>
            )}
            {canRun && (
              <button className="btn btn-sm" type="button" onClick={() => void handleRerun()}>
                <RefreshCw size={14} /> Re-run Matching
              </button>
            )}
          </div>
          <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
            Showing {matches.length} {sourceType === "gstr_2b" ? "GSTR-2B" : "Bank Statement"} rows
          </div>
        </div>

        {banner && <div className="banner banner-success" style={{ marginBottom: 12 }}>{banner}</div>}
        {error && <div className="banner banner-error" style={{ marginBottom: 12 }}>{error}</div>}

        <div style={{ overflowX: "auto" }}>
          <table className="ledger-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>{sourceType === "gstr_2b" ? "Supplier & GSTIN" : "Narration / Particulars"}</th>
                <th>Ref / Inv #</th>
                <th className="num-col">Statement Amt</th>
                <th>Matched Invoice in Books</th>
                <th className="num-col">Books Total</th>
                <th>Confidence & Evidence</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={9} style={{ textAlign: "center", padding: 20 }}>
                    Loading reconciliation rows...
                  </td>
                </tr>
              ) : matches.length === 0 ? (
                <tr>
                  <td colSpan={9} style={{ textAlign: "center", padding: 20, color: "var(--ink-muted)" }}>
                    No {sourceType === "gstr_2b" ? "GSTR-2B" : "bank statement"} rows uploaded for this client/period yet.
                  </td>
                </tr>
              ) : (
                matches.map((m) => (
                  <tr key={m.id}>
                    <td className="mono">{m.record?.txn_date || "—"}</td>
                    <td>
                      <strong>{m.record?.counterparty_name || "—"}</strong>
                      {m.record?.counterparty_gstin && (
                        <div className="mono" style={{ fontSize: "11px", color: "var(--ink-muted)" }}>
                          {m.record.counterparty_gstin}
                        </div>
                      )}
                    </td>
                    <td className="mono">{m.record?.reference_no || "—"}</td>
                    <td className="num-col">{formatINR(m.record?.amount)}</td>
                    <td>
                      {m.matched_invoice_number ? (
                        <div>
                          <strong className="mono">{m.matched_invoice_number}</strong>
                          <div style={{ fontSize: "11px", color: "var(--ink-muted)" }}>
                            {m.matched_supplier_name}
                          </div>
                        </div>
                      ) : (
                        <span style={{ color: "var(--ink-muted)" }}>No match</span>
                      )}
                    </td>
                    <td className="num-col">{m.matched_invoice_total ? formatINR(m.matched_invoice_total) : "—"}</td>
                    <td style={{ fontSize: "12px", maxWidth: 260 }}>
                      <div className="mono" style={{ fontSize: "11px" }}>
                        Score: {Math.round(m.match_score * 100)}%
                      </div>
                      <div style={{ color: "var(--ink-secondary)" }}>
                        {(m.evidence?.reasons || []).join(" • ")}
                        {m.evidence?.tax_difference ? ` • Tax diff ₹${m.evidence.tax_difference}` : ""}
                      </div>
                    </td>
                    <td>
                      <span className={`badge badge-${m.status}`}>{formatStatusLabel(m.status)}</span>
                    </td>
                    <td>
                      {canApprove && (
                        <div style={{ display: "flex", gap: 4 }}>
                          <button
                            className="btn btn-sm"
                            title="Confirm match"
                            onClick={() => void handleDecide(m.id, "matched")}
                          >
                            <Check size={13} />
                          </button>
                          <button
                            className="btn btn-sm"
                            title="Reject / Unmatch"
                            onClick={() => void handleDecide(m.id, "rejected")}
                          >
                            <X size={13} />
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

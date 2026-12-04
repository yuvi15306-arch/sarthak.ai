import { useEffect, useState } from "react";
import { Download, Plus } from "lucide-react";
import { api } from "../api/client";
import type { AuditEvent, ClientStats, FirmSummary, LedgerMapping, ReviewQueueItem } from "../types/api";
import { STANDARD_INDIAN_LEDGERS, formatDateTimeIST, formatINR, formatStatusLabel } from "../utils/format";

interface Props {
  firm: FirmSummary;
  clients: ClientStats[];
  queue: ReviewQueueItem[];
  selectedClientId: string;
  period: string;
  userRole: string;
  canExport: boolean;
  canManageRules: boolean;
  onRefreshAll: () => Promise<void>;
}

export function ExportsAndAuditView({
  firm,
  clients,
  queue,
  selectedClientId,
  period,
  userRole,
  canExport,
  canManageRules,
  onRefreshAll,
}: Props) {
  const [format, setFormat] = useState<"tally_csv" | "tally_xml" | "zoho_csv" | "review_pack_csv">("tally_csv");
  const [exportPreview, setExportPreview] = useState<string>("");
  const [exportMsg, setExportMsg] = useState<string | null>(null);
  const [exportErr, setExportErr] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  const [mappings, setMappings] = useState<LedgerMapping[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [auditFilter, setAuditFilter] = useState("");

  // New rule state
  const [vendorKey, setVendorKey] = useState("");
  const [vendorName, setVendorName] = useState("");
  const [ledger, setLedger] = useState(STANDARD_INDIAN_LEDGERS[0]);

  // Firm settings state
  const [confThreshold, setConfThreshold] = useState(String(firm.settings?.confidence_threshold ?? 0.85));
  const [highValLimit, setHighValLimit] = useState(String(firm.settings?.high_value_approval_limit ?? "100000.00"));
  const [settingsMsg, setSettingsMsg] = useState<string | null>(null);

  const loadGovernance = async () => {
    const [m, a] = await Promise.all([api.listLedgerMappings(), api.getAuditEvents()]);
    setMappings(m);
    setAuditEvents(a);
  };

  useEffect(() => {
    void loadGovernance();
  }, []);

  const approvedCount = queue.filter((q) => q.document.status === "approved" || q.document.status === "exported").length;

  const handleExport = async () => {
    setExporting(true);
    setExportMsg(null);
    setExportErr(null);
    try {
      const { blob, filename } = await api.downloadExport({
        client_id: selectedClientId || undefined,
        period: period || undefined,
        format,
      });
      const text = await blob.text();
      setExportPreview(text);

      // Trigger browser file download
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);

      setExportMsg(`Exported ${filename} and recorded export event in Audit Log.`);
      await onRefreshAll();
      await loadGovernance();
    } catch (err) {
      setExportErr(err instanceof Error ? err.message : "Export failed.");
    } finally {
      setExporting(false);
    }
  };

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vendorKey.trim()) return;
    await api.createLedgerMapping({
      client_id: selectedClientId || null,
      vendor_key: vendorKey.trim(),
      vendor_display_name: vendorName.trim() || vendorKey.trim(),
      suggested_ledger: ledger,
      voucher_type: "Purchase",
      itc_eligible: true,
    });
    setVendorKey("");
    setVendorName("");
    await loadGovernance();
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setSettingsMsg(null);
    await api.updateFirmSettings({
      confidence_threshold: Number(confThreshold),
      high_value_approval_limit: highValLimit,
    });
    setSettingsMsg("Firm governance settings updated.");
    await loadGovernance();
  };

  const filteredEvents = auditEvents.filter((ev) => {
    if (!auditFilter.trim()) return true;
    const needle = auditFilter.toLowerCase();
    return (
      ev.action.toLowerCase().includes(needle) ||
      ev.user_name.toLowerCase().includes(needle) ||
      JSON.stringify(ev.event_metadata).toLowerCase().includes(needle)
    );
  });

  const exportableRows = queue.filter((q) => q.document.status === "approved" || q.document.status === "exported");

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="card">
        <div className="card-header">
          <div>
            <h2>Accounting Software Exports (Approved Records Only)</h2>
            <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
              Strictly enforces human approval before export. Unapproved or flagged drafts are never exported silently.
            </div>
          </div>
          <span className="badge badge-approved">{approvedCount} Approved / Exported Ready</span>
        </div>

        {exportMsg && <div className="banner banner-success" style={{ marginBottom: 12 }}>{exportMsg}</div>}
        {exportErr && <div className="banner banner-error" style={{ marginBottom: 12 }}>{exportErr}</div>}

        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", marginBottom: 14 }}>
          <select value={format} onChange={(e) => setFormat(e.target.value as typeof format)}>
            <option value="tally_csv">TallyPrime Voucher Import (.CSV)</option>
            <option value="tally_xml">TallyPrime XML Envelope (.XML)</option>
            <option value="zoho_csv">Zoho Books Vendor Bills (.CSV)</option>
            <option value="review_pack_csv">Monthly CA Partner Review Pack (.CSV)</option>
          </select>
          <button
            className="btn btn-primary"
            type="button"
            disabled={!canExport || exporting}
            onClick={() => void handleExport()}
          >
            <Download size={15} />
            {exporting ? "Generating..." : "Generate & Download Export"}
          </button>
          {!canExport && (
            <span style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
              Partner or Reviewer permission required to run accounting exports.
            </span>
          )}
        </div>

        {exportableRows.length > 0 && (
          <div style={{ overflowX: "auto", marginBottom: 12 }}>
            <table className="ledger-table">
              <thead>
                <tr>
                  <th>Client</th>
                  <th>Supplier</th>
                  <th>Invoice #</th>
                  <th>Expense Ledger</th>
                  <th className="num-col">Total</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {exportableRows.map((r) => (
                  <tr key={r.document.id}>
                    <td>{r.client_name}</td>
                    <td>{r.extracted_invoice?.supplier_name}</td>
                    <td className="mono">{r.extracted_invoice?.invoice_number}</td>
                    <td>{r.accounting_draft?.expense_ledger}</td>
                    <td className="num-col">{formatINR(r.extracted_invoice?.total_amount)}</td>
                    <td>
                      <span className={`badge badge-${r.document.status}`}>
                        {formatStatusLabel(r.document.status)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {exportPreview && (
          <div>
            <div style={{ fontSize: "11.5px", fontWeight: 600, marginBottom: 6, color: "var(--ink-secondary)" }}>
              Generated Export Output Preview
            </div>
            <pre
              style={{
                margin: 0,
                padding: 10,
                background: "#fbfaf6",
                border: "1px solid var(--border)",
                borderRadius: 6,
                maxHeight: 220,
                overflow: "auto",
                fontSize: "11.5px",
                fontFamily: "var(--font-mono)",
              }}
            >
              {exportPreview}
            </pre>
          </div>
        )}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1.3fr 1fr", gap: 18, alignItems: "start" }}>
        <div className="card">
          <div className="card-header">
            <div>
              <h2>Firm-Specific Ledger Mapping Rules</h2>
              <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
                Learned exclusively for {firm.name}. Never shared across firms.
              </div>
            </div>
          </div>

          {canManageRules && (
            <form onSubmit={handleCreateRule} style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
              <input
                className="mono"
                style={{ width: 170 }}
                placeholder="GSTIN or vendor key"
                value={vendorKey}
                onChange={(e) => setVendorKey(e.target.value)}
                required
              />
              <input
                style={{ flex: "1 1 140px" }}
                placeholder="Vendor display name"
                value={vendorName}
                onChange={(e) => setVendorName(e.target.value)}
              />
              <select value={ledger} onChange={(e) => setLedger(e.target.value)}>
                {STANDARD_INDIAN_LEDGERS.map((l) => (
                  <option key={l} value={l}>
                    {l}
                  </option>
                ))}
              </select>
              <button className="btn btn-sm" type="submit">
                <Plus size={14} /> Add Rule
              </button>
            </form>
          )}

          <table className="ledger-table">
            <thead>
              <tr>
                <th>Vendor Key (GSTIN / Name)</th>
                <th>Vendor</th>
                <th>Mapped Ledger</th>
                <th>Scope</th>
              </tr>
            </thead>
            <tbody>
              {mappings.map((m) => (
                <tr key={m.id}>
                  <td className="mono">{m.vendor_key}</td>
                  <td>{m.vendor_display_name}</td>
                  <td>{m.suggested_ledger}</td>
                  <td>{clients.find((c) => c.id === m.client_id)?.client_name || "Firm-wide"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h2>Firm Governance & Thresholds</h2>
              <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
                Plan: <strong className="mono">{firm.plan.toUpperCase()}</strong> • {firm.registration_number}
              </div>
            </div>
          </div>

          {settingsMsg && <div className="banner banner-success" style={{ marginBottom: 10 }}>{settingsMsg}</div>}

          <form onSubmit={handleSaveSettings} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="field-group">
              <label>Minimum Extraction Confidence Threshold (0.50 – 0.99)</label>
              <input
                className="mono"
                value={confThreshold}
                disabled={userRole !== "partner"}
                onChange={(e) => setConfThreshold(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label>High-Value Mandatory Review Limit (INR)</label>
              <input
                className="mono"
                value={highValLimit}
                disabled={userRole !== "partner"}
                onChange={(e) => setHighValLimit(e.target.value)}
              />
            </div>
            {userRole === "partner" ? (
              <button className="btn btn-sm" type="submit">
                Save Firm Thresholds
              </button>
            ) : (
              <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
                Only a CA Partner can modify firm-wide governance settings.
              </div>
            )}
          </form>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2>Immutable Audit Trail</h2>
            <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
              Every upload, view, field correction, approval, rejection, and export recorded with actor and timestamp.
            </div>
          </div>
          <input
            placeholder="Filter action, user, or metadata..."
            value={auditFilter}
            onChange={(e) => setAuditFilter(e.target.value)}
            style={{ width: 250 }}
          />
        </div>

        <div style={{ overflowX: "auto", maxHeight: 320 }}>
          <table className="ledger-table">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Actor</th>
                <th>Action</th>
                <th>Entity</th>
                <th>Metadata</th>
              </tr>
            </thead>
            <tbody>
              {filteredEvents.map((ev) => (
                <tr key={ev.id}>
                  <td className="mono" style={{ whiteSpace: "nowrap", fontSize: "12px" }}>
                    {formatDateTimeIST(ev.timestamp)}
                  </td>
                  <td>
                    <strong>{ev.user_name}</strong>
                    <div className="mono" style={{ fontSize: "11px", color: "var(--ink-muted)" }}>
                      {ev.user_role}
                    </div>
                  </td>
                  <td className="mono">{ev.action}</td>
                  <td className="mono" style={{ fontSize: "11.5px" }}>
                    {ev.entity_type}:{ev.entity_id.slice(0, 8)}
                  </td>
                  <td className="mono" style={{ fontSize: "11.5px", color: "var(--ink-secondary)" }}>
                    {JSON.stringify(ev.event_metadata)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

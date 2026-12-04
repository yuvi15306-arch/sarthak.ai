import { useState } from "react";
import { Copy, Check, Plus } from "lucide-react";
import type { ClientStats, FirmMetrics, MissingReminder } from "../types/api";
import { formatINR } from "../utils/format";

interface Props {
  metrics: FirmMetrics | null;
  clients: ClientStats[];
  reminders: MissingReminder[];
  canEdit: boolean;
  onSelectClient: (clientId: string) => void;
  onOpenReviewQueue: () => void;
  onCreateReminder: (payload: {
    client_id: string;
    period: string;
    expected_item: string;
    category: string;
  }) => Promise<void>;
  onResolveReminder: (id: string) => Promise<void>;
}

export function OverviewView({
  metrics,
  clients,
  reminders,
  canEdit,
  onSelectClient,
  onOpenReviewQueue,
  onCreateReminder,
  onResolveReminder,
}: Props) {
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [remClientId, setRemClientId] = useState(clients[0]?.id || "");
  const [remItem, setRemItem] = useState("");
  const [remCategory, setRemCategory] = useState("purchase_invoice");
  const [savingRem, setSavingRem] = useState(false);

  const clientNameMap = Object.fromEntries(clients.map((c) => [c.id, c.client_name]));

  const copyDraft = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId(null), 1800);
    } catch {
      // ignore clipboard unavailability
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Invoices Processed</div>
          <div className="kpi-value">{metrics?.total_documents ?? 0}</div>
          <div className="kpi-sub">
            Across {metrics?.active_clients ?? clients.length} active client workspaces
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Errors Caught Pre-Export</div>
          <div className="kpi-value" style={{ color: "var(--accent-red)" }}>
            {metrics?.errors_caught_before_export ?? 0}
          </div>
          <div className="kpi-sub">Arithmetic, GSTIN & duplicate checks</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Clean Extraction Rate</div>
          <div className="kpi-value" style={{ color: "var(--accent-green)" }}>
            {metrics?.clean_extraction_rate_pct ?? 0}%
          </div>
          <div className="kpi-sub">
            Field correction rate: {metrics?.field_correction_rate_pct ?? 0}%
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Est. Staff Minutes Saved</div>
          <div className="kpi-value">{metrics?.estimated_staff_minutes_saved ?? 0}m</div>
          <div className="kpi-sub">
            Vs {metrics?.baseline_minutes_per_invoice ?? 4.5} min/inv manual baseline
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Total Gross Invoice Value</div>
          <div className="kpi-value" style={{ fontSize: "19px" }}>
            {formatINR(metrics?.total_invoice_value)}
          </div>
          <div className="kpi-sub">
            Taxable {formatINR(metrics?.total_taxable_value)} + GST {formatINR(metrics?.total_gst_value)}
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2>Client Workspaces — Period Status</h2>
            <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
              Click a client to filter the Review Queue or check pending approvals.
            </div>
          </div>
          <button className="btn btn-primary btn-sm" onClick={onOpenReviewQueue}>
            Open Review Queue
          </button>
        </div>

        <div style={{ overflowX: "auto" }}>
          <table className="ledger-table">
            <thead>
              <tr>
                <th>Client Name</th>
                <th>GSTIN</th>
                <th>Ledger Software</th>
                <th className="num-col">Invoices</th>
                <th className="num-col">Needs Review</th>
                <th className="num-col">Approved</th>
                <th className="num-col">Exported</th>
                <th className="num-col">Missing Docs</th>
              </tr>
            </thead>
            <tbody>
              {clients.map((c) => (
                <tr
                  key={c.id}
                  style={{ cursor: "pointer" }}
                  onClick={() => {
                    onSelectClient(c.id);
                    onOpenReviewQueue();
                  }}
                >
                  <td>
                    <strong>{c.client_name}</strong>
                    <div style={{ fontSize: "11.5px", color: "var(--ink-muted)" }}>
                      {c.primary_contact_name} {c.primary_contact_email ? `• ${c.primary_contact_email}` : ""}
                    </div>
                  </td>
                  <td className="mono">{c.gstin || "Unregistered"}</td>
                  <td>{c.accounting_software}</td>
                  <td className="num-col">{c.total_documents}</td>
                  <td className="num-col">
                    {c.needs_review_count > 0 ? (
                      <span className="badge badge-needs_review">{c.needs_review_count}</span>
                    ) : (
                      "0"
                    )}
                  </td>
                  <td className="num-col">{c.approved_count}</td>
                  <td className="num-col">{c.exported_count}</td>
                  <td className="num-col">{c.missing_docs_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2>Missing Document Follow-Up Drafts</h2>
            <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
              Human-approved reminder drafts for missing vendor bills or GST downloads (never auto-sent).
            </div>
          </div>
        </div>

        {canEdit && clients.length > 0 && (
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!remItem.trim()) return;
              setSavingRem(true);
              try {
                await onCreateReminder({
                  client_id: remClientId || clients[0].id,
                  period: "2026-11",
                  expected_item: remItem.trim(),
                  category: remCategory,
                });
                setRemItem("");
              } finally {
                setSavingRem(false);
              }
            }}
            style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}
          >
            <select
              value={remClientId || clients[0]?.id}
              onChange={(e) => setRemClientId(e.target.value)}
            >
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.client_name}
                </option>
              ))}
            </select>
            <input
              style={{ flex: "1 1 240px" }}
              placeholder="Expected item (e.g., HDFC Credit Card Statement Nov 2026)"
              value={remItem}
              onChange={(e) => setRemItem(e.target.value)}
            />
            <select value={remCategory} onChange={(e) => setRemCategory(e.target.value)}>
              <option value="purchase_invoice">Purchase Invoice</option>
              <option value="bank_statement">Bank Statement</option>
              <option value="gstr_2b">GSTR-2B</option>
            </select>
            <button className="btn btn-sm" type="submit" disabled={savingRem}>
              <Plus size={14} /> Draft Follow-up
            </button>
          </form>
        )}

        <div style={{ display: "grid", gap: 10 }}>
          {reminders.length === 0 ? (
            <div style={{ color: "var(--ink-muted)", fontSize: "13px" }}>
              No pending missing-document reminders.
            </div>
          ) : (
            reminders.map((r) => (
              <div
                key={r.id}
                style={{
                  border: "1px solid var(--border)",
                  borderRadius: 6,
                  padding: 12,
                  background: r.status === "received" ? "#f9fafb" : "#fffdf7",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <div>
                    <strong>{r.expected_item}</strong>{" "}
                    <span style={{ color: "var(--ink-muted)", fontSize: "12px" }}>
                      — {clientNameMap[r.client_id] || "Client"} ({r.period})
                    </span>
                  </div>
                  <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    <span className={`badge badge-${r.status === "received" ? "approved" : "drafted"}`}>
                      {r.status}
                    </span>
                    <button
                      className="btn btn-sm"
                      type="button"
                      onClick={() => void copyDraft(r.id, r.draft_message)}
                    >
                      {copiedId === r.id ? <Check size={13} /> : <Copy size={13} />}
                      {copiedId === r.id ? "Copied" : "Copy Draft"}
                    </button>
                    {canEdit && r.status !== "received" && (
                      <button
                        className="btn btn-sm"
                        type="button"
                        onClick={() => void onResolveReminder(r.id)}
                      >
                        Mark Received
                      </button>
                    )}
                  </div>
                </div>
                <pre
                  style={{
                    margin: "8px 0 0",
                    fontFamily: "var(--font-sans)",
                    fontSize: "12px",
                    whiteSpace: "pre-wrap",
                    color: "var(--ink-secondary)",
                    background: "#ffffff",
                    padding: 8,
                    border: "1px solid var(--border)",
                    borderRadius: 4,
                  }}
                >
                  {r.draft_message}
                </pre>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}

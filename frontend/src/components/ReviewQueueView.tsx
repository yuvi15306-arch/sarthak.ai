import { useEffect, useState } from "react";
import { CheckCircle2, AlertTriangle, XCircle, RotateCcw, ExternalLink, Save } from "lucide-react";
import { api } from "../api/client";
import type { DocumentWorkspace, ReviewQueueItem } from "../types/api";
import { STANDARD_INDIAN_LEDGERS, formatDateTimeIST, formatINR, formatStatusLabel } from "../utils/format";

interface Props {
  queue: ReviewQueueItem[];
  selectedDocId: string | null;
  statusFilter: string;
  canEdit: boolean;
  canApprove: boolean;
  onSelectDoc: (docId: string) => void;
  onStatusFilterChange: (status: string) => void;
  onRefreshAll: () => Promise<void>;
}

export function ReviewQueueView({
  queue,
  selectedDocId,
  statusFilter,
  canEdit,
  canApprove,
  onSelectDoc,
  onStatusFilterChange,
  onRefreshAll,
}: Props) {
  const [workspace, setWorkspace] = useState<DocumentWorkspace | null>(null);
  const [loadingWs, setLoadingWs] = useState(false);
  const [highlightedLine, setHighlightedLine] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const [deciding, setDeciding] = useState(false);
  const [banner, setBanner] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Editable invoice & draft fields
  const [form, setForm] = useState({
    invoice_number: "",
    invoice_date: "",
    supplier_name: "",
    supplier_gstin: "",
    buyer_gstin: "",
    taxable_value: "0.00",
    cgst_amount: "0.00",
    sgst_amount: "0.00",
    igst_amount: "0.00",
    cess_amount: "0.00",
    total_amount: "0.00",
    expense_ledger: "Office & Operating Expenses",
    voucher_type: "Purchase",
    itc_eligible: true,
    narration: "",
    remember_mapping: true,
  });
  const [reviewComment, setReviewComment] = useState("");

  const activeDocId = selectedDocId || queue[0]?.document.id || null;

  useEffect(() => {
    if (!activeDocId) {
      setWorkspace(null);
      return;
    }
    let cancelled = false;
    setLoadingWs(true);
    setHighlightedLine(null);
    setBanner(null);
    api
      .getDocumentWorkspace(activeDocId)
      .then((ws) => {
        if (cancelled) return;
        setWorkspace(ws);
        const inv = ws.extracted_invoice;
        const dr = ws.accounting_draft;
        setForm({
          invoice_number: inv?.invoice_number || "",
          invoice_date: inv?.invoice_date || "",
          supplier_name: inv?.supplier_name || "",
          supplier_gstin: inv?.supplier_gstin || "",
          buyer_gstin: inv?.buyer_gstin || "",
          taxable_value: inv?.taxable_value || "0.00",
          cgst_amount: inv?.cgst_amount || "0.00",
          sgst_amount: inv?.sgst_amount || "0.00",
          igst_amount: inv?.igst_amount || "0.00",
          cess_amount: inv?.cess_amount || "0.00",
          total_amount: inv?.total_amount || "0.00",
          expense_ledger: dr?.expense_ledger || "Office & Operating Expenses",
          voucher_type: dr?.voucher_type || "Purchase",
          itc_eligible: dr?.itc_eligible ?? true,
          narration: dr?.narration || "",
          remember_mapping: true,
        });
        setReviewComment("");
      })
      .catch((err) => {
        if (!cancelled) setBanner({ type: "error", text: err instanceof Error ? err.message : "Failed to load document." });
      })
      .finally(() => {
        if (!cancelled) setLoadingWs(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeDocId]);

  const handleSaveFields = async () => {
    if (!workspace) return;
    setSaving(true);
    setBanner(null);
    try {
      const updated = await api.updateExtractedInvoice(workspace.document.id, form);
      setWorkspace(updated);
      setBanner({ type: "success", text: `Saved corrections and re-ran deterministic validation (${formatStatusLabel(updated.document.status)}).` });
      await onRefreshAll();
    } catch (err) {
      setBanner({ type: "error", text: err instanceof Error ? err.message : "Save failed." });
    } finally {
      setSaving(false);
    }
  };

  const handleDecision = async (action: "approved" | "rejected" | "reupload_requested") => {
    if (!workspace) return;
    setDeciding(true);
    setBanner(null);
    try {
      const updated = await api.decideReview(workspace.document.id, {
        action,
        comments: reviewComment,
        remember_mapping: form.remember_mapping,
      });
      setWorkspace(updated);
      setBanner({ type: "success", text: `Document marked as ${formatStatusLabel(action)}.` });
      await onRefreshAll();
    } catch (err) {
      setBanner({ type: "error", text: err instanceof Error ? err.message : "Review action failed." });
    } finally {
      setDeciding(false);
    }
  };

  const sourceLinkBadge = (fieldKey: string) => {
    const ref = workspace?.extracted_invoice?.source_references?.[fieldKey];
    if (!ref) return null;
    return (
      <button
        type="button"
        className="field-source-btn"
        title={ref.snippet}
        onClick={() => setHighlightedLine(ref.line)}
      >
        p.{ref.page} L{ref.line}
      </button>
    );
  };

  const ocrLines = workspace?.ocr_metadata?.pages?.[0]?.lines || [];
  const isExported = workspace?.document.status === "exported";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="card">
        <div className="card-header">
          <div>
            <h2>Prioritized Review Queue ({queue.length})</h2>
            <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
              Sorted by exception risk score. Select any invoice to inspect side-by-side source evidence and approve.
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <label style={{ fontSize: "12px", color: "var(--ink-muted)" }}>Status:</label>
            <select value={statusFilter} onChange={(e) => onStatusFilterChange(e.target.value)}>
              <option value="all">All Statuses</option>
              <option value="needs_review">Needs Review</option>
              <option value="validated">Validated (Ready)</option>
              <option value="reupload_requested">Re-upload Requested</option>
              <option value="approved">Approved</option>
              <option value="exported">Exported</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>
        </div>

        <div style={{ overflowX: "auto", maxHeight: 260 }}>
          <table className="ledger-table">
            <thead>
              <tr>
                <th>Risk</th>
                <th>Client</th>
                <th>Supplier & Invoice No</th>
                <th>Date</th>
                <th className="num-col">Total (INR)</th>
                <th>Suggested Ledger</th>
                <th>Checks</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {queue.length === 0 ? (
                <tr>
                  <td colSpan={8} style={{ textAlign: "center", color: "var(--ink-muted)", padding: 20 }}>
                    No invoices match this filter.
                  </td>
                </tr>
              ) : (
                queue.map((item) => {
                  const inv = item.extracted_invoice;
                  const isSelected = item.document.id === activeDocId;
                  return (
                    <tr
                      key={item.document.id}
                      className={isSelected ? "selected" : ""}
                      style={{ cursor: "pointer" }}
                      onClick={() => onSelectDoc(item.document.id)}
                    >
                      <td>
                        <span
                          className={`badge ${
                            item.risk_level === "high"
                              ? "badge-fail"
                              : item.risk_level === "medium"
                              ? "badge-warning"
                              : "badge-pass"
                          }`}
                        >
                          {item.risk_level.toUpperCase()} ({item.risk_score})
                        </span>
                      </td>
                      <td>
                        <strong>{item.client_name}</strong>
                        <div style={{ fontSize: "11px", color: "var(--ink-muted)" }}>
                          {item.document.original_filename}
                        </div>
                      </td>
                      <td>
                        <div>{inv?.supplier_name || "Unparsed Supplier"}</div>
                        <div className="mono" style={{ fontSize: "11.5px", color: "var(--ink-muted)" }}>
                          {inv?.invoice_number || "No Inv #"}
                        </div>
                      </td>
                      <td className="mono">{inv?.invoice_date || "—"}</td>
                      <td className="num-col">{formatINR(inv?.total_amount)}</td>
                      <td style={{ fontSize: "12px" }}>{item.accounting_draft?.expense_ledger || "—"}</td>
                      <td>
                        {item.fail_count > 0 && (
                          <span className="badge badge-fail" style={{ marginRight: 4 }}>
                            {item.fail_count} fail
                          </span>
                        )}
                        {item.warning_count > 0 && (
                          <span className="badge badge-warning">{item.warning_count} warn</span>
                        )}
                        {item.fail_count === 0 && item.warning_count === 0 && (
                          <span className="badge badge-pass">All Pass</span>
                        )}
                      </td>
                      <td>
                        <span className={`badge badge-${item.document.status}`}>
                          {formatStatusLabel(item.document.status)}
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {loadingWs && <div className="card">Loading side-by-side workspace...</div>}

      {!loadingWs && workspace && (
        <div className="review-studio">
          {/* LEFT PANE: SOURCE DOCUMENT + OCR EVIDENCE */}
          <div className="card source-pane">
            <div className="card-header" style={{ marginBottom: 4 }}>
              <div>
                <h3>Source Document Evidence</h3>
                <div style={{ fontSize: "11.5px", color: "var(--ink-muted)" }}>
                  {workspace.document.original_filename} • Engine:{" "}
                  <span className="mono">{workspace.ocr_metadata?.ocr_engine || "ocr"}</span> • Confidence:{" "}
                  <strong className="mono">
                    {Math.round((workspace.extracted_invoice?.confidence || 0) * 100)}%
                  </strong>
                </div>
              </div>
              <a
                className="btn btn-sm"
                href={api.sourceFileUrl(workspace.document.id)}
                target="_blank"
                rel="noreferrer"
              >
                <ExternalLink size={13} /> Open File
              </a>
            </div>

            {workspace.ocr_metadata?.quality_warnings && workspace.ocr_metadata.quality_warnings.length > 0 && (
              <div className="banner banner-error">
                <span>{workspace.ocr_metadata.quality_warnings.join(" ")}</span>
              </div>
            )}

            {workspace.document.file_type === ".pdf" ? (
              <iframe
                className="source-frame"
                title={workspace.document.original_filename}
                src={api.sourceFileUrl(workspace.document.id)}
              />
            ) : [".png", ".jpg", ".jpeg", ".webp"].includes(workspace.document.file_type) ? (
              <div style={{ textAlign: "center", padding: 12, background: "#fafaf7", borderRadius: 6, border: "1px solid var(--border)" }}>
                <img
                  className="source-image"
                  alt={workspace.document.original_filename}
                  src={api.sourceFileUrl(workspace.document.id)}
                />
              </div>
            ) : null}

            <div>
              <div style={{ fontSize: "11.5px", fontWeight: 600, marginBottom: 6, color: "var(--ink-secondary)" }}>
                Extracted Source Lines (click any field's p.1 L# link to highlight)
              </div>
              <div className="ocr-lines-box">
                {ocrLines.length === 0 ? (
                  <div style={{ color: "var(--ink-muted)", padding: 6 }}>
                    No extractable text lines in this scan. Correct fields manually or request re-upload.
                  </div>
                ) : (
                  ocrLines.map((ln, idx) => {
                    const lineNo = idx + 1;
                    return (
                      <div
                        key={lineNo}
                        className={`ocr-line ${highlightedLine === lineNo ? "highlighted" : ""}`}
                      >
                        <span className="ocr-line-no">{lineNo}</span>
                        <span>{ln}</span>
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          </div>

          {/* RIGHT PANE: STRUCTURED FIELDS + VALIDATION + DRAFT ENTRY + SIGN-OFF */}
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {banner && (
              <div className={`banner ${banner.type === "error" ? "banner-error" : "banner-success"}`}>
                {banner.text}
              </div>
            )}

            <div className="card">
              <div className="card-header">
                <div>
                  <h3>Extracted Invoice Fields</h3>
                  <div style={{ fontSize: "11.5px", color: "var(--ink-muted)" }}>
                    Provider: <span className="mono">{workspace.extracted_invoice?.provider_name}</span> (
                    {workspace.extracted_invoice?.model_version}) • Corrections:{" "}
                    {workspace.extracted_invoice?.correction_count ?? 0}
                  </div>
                </div>
                <span className={`badge badge-${workspace.document.status}`}>
                  {formatStatusLabel(workspace.document.status)}
                </span>
              </div>

              <div className="form-grid-2">
                <div className="field-group">
                  <label>
                    Invoice Number {sourceLinkBadge("invoice_number")}
                  </label>
                  <input
                    className="mono"
                    value={form.invoice_number}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, invoice_number: e.target.value })}
                  />
                </div>
                <div className="field-group">
                  <label>
                    Invoice Date (YYYY-MM-DD) {sourceLinkBadge("invoice_date")}
                  </label>
                  <input
                    className="mono"
                    value={form.invoice_date}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, invoice_date: e.target.value })}
                  />
                </div>
                <div className="field-group">
                  <label>
                    Supplier Name {sourceLinkBadge("supplier_name")}
                  </label>
                  <input
                    value={form.supplier_name}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, supplier_name: e.target.value })}
                  />
                </div>
                <div className="field-group">
                  <label>
                    Supplier GSTIN {sourceLinkBadge("supplier_gstin")}
                  </label>
                  <input
                    className="mono"
                    value={form.supplier_gstin}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, supplier_gstin: e.target.value.toUpperCase() })}
                  />
                </div>
                <div className="field-group">
                  <label>
                    Taxable Value (INR) {sourceLinkBadge("taxable_value")}
                  </label>
                  <input
                    className="mono"
                    value={form.taxable_value}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, taxable_value: e.target.value })}
                  />
                </div>
                <div className="field-group">
                  <label>
                    Total Invoice Amount (INR) {sourceLinkBadge("total_amount")}
                  </label>
                  <input
                    className="mono"
                    value={form.total_amount}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, total_amount: e.target.value })}
                  />
                </div>
                <div className="field-group">
                  <label>
                    CGST (INR) {sourceLinkBadge("cgst_amount")}
                  </label>
                  <input
                    className="mono"
                    value={form.cgst_amount}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, cgst_amount: e.target.value })}
                  />
                </div>
                <div className="field-group">
                  <label>
                    SGST (INR) {sourceLinkBadge("sgst_amount")}
                  </label>
                  <input
                    className="mono"
                    value={form.sgst_amount}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, sgst_amount: e.target.value })}
                  />
                </div>
                <div className="field-group">
                  <label>
                    IGST (INR) {sourceLinkBadge("igst_amount")}
                  </label>
                  <input
                    className="mono"
                    value={form.igst_amount}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, igst_amount: e.target.value })}
                  />
                </div>
                <div className="field-group">
                  <label>Buyer GSTIN {sourceLinkBadge("buyer_gstin")}</label>
                  <input
                    className="mono"
                    value={form.buyer_gstin}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, buyer_gstin: e.target.value.toUpperCase() })}
                  />
                </div>
              </div>

              <div style={{ marginTop: 12, display: "flex", justifyContent: "flex-end" }}>
                <button
                  className="btn btn-sm"
                  type="button"
                  disabled={!canEdit || isExported || saving}
                  onClick={handleSaveFields}
                >
                  <Save size={14} /> {saving ? "Validating..." : "Save Corrections & Re-Validate"}
                </button>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <h3>Deterministic Validation Checks (Code + Decimal)</h3>
              </div>
              <div className="rule-list">
                {workspace.validation_results.map((rule) => (
                  <div key={rule.id} className={`rule-item ${rule.status}`}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                      <strong style={{ display: "flex", alignItems: "center", gap: 6 }}>
                        {rule.status === "pass" && <CheckCircle2 size={14} color="#14532d" />}
                        {rule.status === "warning" && <AlertTriangle size={14} color="#b45309" />}
                        {rule.status === "fail" && <XCircle size={14} color="#b91c1c" />}
                        <span className="mono">{rule.rule_id}</span> • {rule.rule_name}
                      </strong>
                      <span className={`badge badge-${rule.status}`}>{rule.status.toUpperCase()}</span>
                    </div>
                    <div style={{ marginTop: 4 }}>{rule.explanation}</div>
                  </div>
                ))}
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div>
                  <h3>Draft Accounting Entry (Not Silently Posted)</h3>
                  <div style={{ fontSize: "11.5px", color: "var(--ink-muted)" }}>
                    Suggestion source: <span className="mono">{workspace.accounting_draft?.suggestion_source}</span>
                  </div>
                </div>
                <span className={`badge badge-${workspace.accounting_draft?.status || "draft"}`}>
                  {workspace.accounting_draft?.status || "draft"}
                </span>
              </div>

              <div className="form-grid-2" style={{ marginBottom: 12 }}>
                <div className="field-group">
                  <label>Expense / Asset Ledger</label>
                  <select
                    value={form.expense_ledger}
                    disabled={!canEdit || isExported}
                    onChange={(e) => setForm({ ...form, expense_ledger: e.target.value })}
                  >
                    {Array.from(new Set([...STANDARD_INDIAN_LEDGERS, form.expense_ledger])).map((led) => (
                      <option key={led} value={led}>
                        {led}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field-group">
                  <label>Voucher Type & ITC</label>
                  <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <select
                      value={form.voucher_type}
                      disabled={!canEdit || isExported}
                      onChange={(e) => setForm({ ...form, voucher_type: e.target.value })}
                    >
                      <option value="Purchase">Purchase</option>
                      <option value="Journal">Journal</option>
                    </select>
                    <label style={{ display: "flex", alignItems: "center", gap: 5, fontSize: "12px", fontWeight: 500 }}>
                      <input
                        type="checkbox"
                        checked={form.itc_eligible}
                        disabled={!canEdit || isExported}
                        onChange={(e) => setForm({ ...form, itc_eligible: e.target.checked })}
                      />
                      ITC Eligible
                    </label>
                  </div>
                </div>
              </div>

              <table className="ledger-table" style={{ marginBottom: 12 }}>
                <thead>
                  <tr>
                    <th>Ledger Account</th>
                    <th>Dr / Cr</th>
                    <th className="num-col">Amount (INR)</th>
                  </tr>
                </thead>
                <tbody>
                  {(workspace.accounting_draft?.lines || []).map((ln, idx) => (
                    <tr key={idx}>
                      <td>{ln.ledger}</td>
                      <td className="mono">{ln.side}</td>
                      <td className="num-col">{formatINR(ln.amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12, display: "flex", flexDirection: "column", gap: 10 }}>
                <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "12px" }}>
                  <input
                    type="checkbox"
                    checked={form.remember_mapping}
                    disabled={!canApprove || isExported}
                    onChange={(e) => setForm({ ...form, remember_mapping: e.target.checked })}
                  />
                  Learn approved vendor-to-ledger mapping for this firm (isolated to {workspace.client_name} / firm)
                </label>

                <div className="field-group">
                  <label>Reviewer Sign-Off Note (required if overriding a fail check or rejecting)</label>
                  <textarea
                    rows={2}
                    placeholder="e.g., Verified tax invoice against original supplier PDF and confirmed GSTIN."
                    value={reviewComment}
                    disabled={!canApprove || isExported}
                    onChange={(e) => setReviewComment(e.target.value)}
                  />
                </div>

                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", justifyContent: "flex-end" }}>
                  <button
                    className="btn btn-amber btn-sm"
                    type="button"
                    disabled={!canApprove || isExported || deciding}
                    onClick={() => void handleDecision("reupload_requested")}
                  >
                    <RotateCcw size={14} /> Request Re-upload
                  </button>
                  <button
                    className="btn btn-danger btn-sm"
                    type="button"
                    disabled={!canApprove || isExported || deciding}
                    onClick={() => void handleDecision("rejected")}
                  >
                    <XCircle size={14} /> Reject
                  </button>
                  <button
                    className="btn btn-primary btn-sm"
                    type="button"
                    disabled={!canApprove || isExported || deciding}
                    onClick={() => void handleDecision("approved")}
                  >
                    <CheckCircle2 size={14} /> Approve Draft for Export
                  </button>
                </div>

                {!canApprove && (
                  <div style={{ fontSize: "12px", color: "var(--ink-muted)" }}>
                    Only Partner or Reviewer roles can approve, reject, or request re-uploads.
                  </div>
                )}
              </div>

              {workspace.approvals.length > 0 && (
                <div style={{ marginTop: 14, borderTop: "1px solid var(--border)", paddingTop: 10 }}>
                  <div style={{ fontSize: "11px", fontWeight: 700, textTransform: "uppercase", color: "var(--ink-muted)", marginBottom: 6 }}>
                    Approval History
                  </div>
                  {workspace.approvals.map((a) => (
                    <div key={a.id} style={{ fontSize: "12px", marginBottom: 4 }}>
                      <span className={`badge badge-${a.action}`} style={{ marginRight: 6 }}>
                        {formatStatusLabel(a.action)}
                      </span>
                      <span className="mono">{formatDateTimeIST(a.timestamp)}</span>
                      {a.comments ? ` — "${a.comments}"` : ""}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

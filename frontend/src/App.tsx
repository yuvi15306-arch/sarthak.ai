import { useCallback, useEffect, useState } from "react";
import {
  BarChart3,
  FileUp,
  ClipboardCheck,
  GitCompareArrows,
  FileSpreadsheet,
  LogOut,
  RefreshCw,
} from "lucide-react";
import { api, getStoredToken, setStoredToken } from "./api/client";
import type {
  ClientStats,
  FirmMetrics,
  FirmSummary,
  MissingReminder,
  ReviewQueueItem,
  UserSummary,
} from "./types/api";
import { LoginView } from "./components/LoginView";
import { OverviewView } from "./components/OverviewView";
import { IntakeView } from "./components/IntakeView";
import { ReviewQueueView } from "./components/ReviewQueueView";
import { ReconciliationView } from "./components/ReconciliationView";
import { ExportsAndAuditView } from "./components/ExportsAndAuditView";

type TabId = "overview" | "intake" | "review" | "reconciliation" | "exports";

export function App() {
  const [user, setUser] = useState<UserSummary | null>(null);
  const [firm, setFirm] = useState<FirmSummary | null>(null);
  const [booting, setBooting] = useState(true);

  const [tab, setTab] = useState<TabId>("overview");
  const [selectedClientId, setSelectedClientId] = useState<string>("");
  const [period, setPeriod] = useState<string>("2026-11");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);

  const [clients, setClients] = useState<ClientStats[]>([]);
  const [metrics, setMetrics] = useState<FirmMetrics | null>(null);
  const [queue, setQueue] = useState<ReviewQueueItem[]>([]);
  const [reminders, setReminders] = useState<MissingReminder[]>([]);
  const [loadingData, setLoadingData] = useState(false);

  const refreshWorkspace = useCallback(async () => {
    if (!getStoredToken()) return;
    setLoadingData(true);
    try {
      const [c, m, q, r] = await Promise.all([
        api.listClients(),
        api.getMetrics(period || undefined),
        api.getReviewQueue({
          clientId: selectedClientId || undefined,
          period: period || undefined,
          status: statusFilter,
        }),
        api.listMissingReminders(selectedClientId || undefined),
      ]);
      setClients(c);
      setMetrics(m);
      setQueue(q);
      setReminders(r);
    } finally {
      setLoadingData(false);
    }
  }, [period, selectedClientId, statusFilter]);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setBooting(false);
      return;
    }
    api
      .me()
      .then((res) => {
        setUser(res.user);
        setFirm(res.firm);
      })
      .catch(() => {
        setStoredToken(null);
      })
      .finally(() => setBooting(false));
  }, []);

  useEffect(() => {
    if (user) {
      void refreshWorkspace();
    }
  }, [user, refreshWorkspace]);

  const handleLogin = async (email: string, password: string) => {
    const res = await api.login(email, password);
    setStoredToken(res.access_token);
    setSelectedClientId("");
    setSelectedDocId(null);
    setUser(res.user);
    setFirm(res.firm);
  };

  const handleLogout = () => {
    setStoredToken(null);
    setUser(null);
    setFirm(null);
    setClients([]);
    setQueue([]);
    setMetrics(null);
    setSelectedClientId("");
    setSelectedDocId(null);
  };

  if (booting) {
    return (
      <div style={{ padding: 40, fontFamily: "var(--font-sans)", color: "var(--ink-muted)" }}>
        Loading AI Accounts Workforce...
      </div>
    );
  }

  if (!user || !firm) {
    return <LoginView onLogin={handleLogin} />;
  }

  const canUploadOrEdit = ["partner", "reviewer", "preparer"].includes(user.role);
  const canApproveOrExport = ["partner", "reviewer"].includes(user.role);
  const needsReviewCount = queue.filter(
    (q) => q.document.status === "needs_review" || q.document.status === "reupload_requested"
  ).length;

  const pageMeta: Record<TabId, { title: string; sub: string }> = {
    overview: {
      title: "Firm Operations Overview",
      sub: "Pilot productivity metrics, client period readiness, and missing-document drafts",
    },
    intake: {
      title: "Document Intake & Client Setup",
      sub: "Upload purchase invoices, scans, CSV registers, or create isolated client workspaces",
    },
    review: {
      title: "Prioritized Review Queue & Source Studio",
      sub: "Side-by-side source evidence, deterministic GST checks, and human sign-off",
    },
    reconciliation: {
      title: "GSTR-2B & Bank Statement Reconciliation",
      sub: "Compare uploaded bank rows and GSTR-2B downloads against extracted invoices",
    },
    exports: {
      title: "Accounting Exports, Rules & Audit Trail",
      sub: "Generate TallyPrime / Zoho Books exports from approved drafts and inspect audit history",
    },
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div>
          <div className="brand-block">
            <div className="brand-kicker">AI Accounts Executive</div>
            <div className="brand-title">CA Operations Desk</div>
            <div className="firm-pill">
              <strong>{firm.name}</strong>
              <span style={{ fontSize: "11px", color: "#9ca3af" }}>
                {firm.city} • {firm.registration_number}
              </span>
            </div>
          </div>

          <nav className="nav-group">
            <button
              className={`nav-item ${tab === "overview" ? "active" : ""}`}
              onClick={() => setTab("overview")}
            >
              <span className="nav-item-left">
                <BarChart3 size={16} /> Overview & Metrics
              </span>
            </button>
            <button
              className={`nav-item ${tab === "intake" ? "active" : ""}`}
              onClick={() => setTab("intake")}
            >
              <span className="nav-item-left">
                <FileUp size={16} /> Document Intake
              </span>
            </button>
            <button
              className={`nav-item ${tab === "review" ? "active" : ""}`}
              onClick={() => setTab("review")}
            >
              <span className="nav-item-left">
                <ClipboardCheck size={16} /> Review Queue
              </span>
              <span className={`nav-count ${needsReviewCount > 0 ? "alert" : ""}`}>
                {needsReviewCount}
              </span>
            </button>
            <button
              className={`nav-item ${tab === "reconciliation" ? "active" : ""}`}
              onClick={() => setTab("reconciliation")}
            >
              <span className="nav-item-left">
                <GitCompareArrows size={16} /> Reconciliation
              </span>
            </button>
            <button
              className={`nav-item ${tab === "exports" ? "active" : ""}`}
              onClick={() => setTab("exports")}
            >
              <span className="nav-item-left">
                <FileSpreadsheet size={16} /> Exports & Audit
              </span>
            </button>
          </nav>
        </div>

        <div className="sidebar-footer">
          <div className="user-card">
            <div style={{ fontWeight: 600, color: "#ffffff" }}>{user.full_name}</div>
            <div style={{ fontSize: "11px", color: "#9ca3af" }}>{user.email}</div>
            <span className="role-tag">{user.role}</span>
          </div>
          <button
            className="nav-item"
            style={{ border: "1px solid #2b3440", justifyContent: "center" }}
            onClick={handleLogout}
          >
            <LogOut size={14} /> Switch User / Sign Out
          </button>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-title">
            <h1>{pageMeta[tab].title}</h1>
            <p>{pageMeta[tab].sub}</p>
          </div>

          <div className="topbar-controls">
            <select
              aria-label="Filter by client workspace"
              value={selectedClientId}
              onChange={(e) => {
                setSelectedClientId(e.target.value);
                setSelectedDocId(null);
              }}
            >
              <option value="">All Client Workspaces ({clients.length})</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.client_name}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by filing period"
              value={period}
              onChange={(e) => setPeriod(e.target.value)}
            >
              <option value="2026-11">Nov 2026 (2026-11)</option>
              <option value="2026-10">Oct 2026 (2026-10)</option>
              <option value="">All Periods</option>
            </select>

            <button
              className="btn btn-sm"
              type="button"
              onClick={() => void refreshWorkspace()}
              disabled={loadingData}
            >
              <RefreshCw size={14} /> {loadingData ? "Syncing..." : "Refresh"}
            </button>
          </div>
        </header>

        <div className="content-body">
          {tab === "overview" && (
            <OverviewView
              metrics={metrics}
              clients={clients}
              reminders={reminders}
              canEdit={canUploadOrEdit}
              onSelectClient={(id) => setSelectedClientId(id)}
              onOpenReviewQueue={() => setTab("review")}
              onCreateReminder={async (payload) => {
                await api.createMissingReminder(payload);
                await refreshWorkspace();
              }}
              onResolveReminder={async (id) => {
                await api.resolveMissingReminder(id);
                await refreshWorkspace();
              }}
            />
          )}

          {tab === "intake" && (
            <IntakeView
              clients={clients}
              selectedClientId={selectedClientId}
              period={period || "2026-11"}
              canUpload={canUploadOrEdit}
              onRefreshAll={refreshWorkspace}
              onOpenReviewForDoc={(docId) => {
                setSelectedDocId(docId);
                setStatusFilter("all");
                setTab("review");
              }}
            />
          )}

          {tab === "review" && (
            <ReviewQueueView
              queue={queue}
              selectedDocId={selectedDocId}
              statusFilter={statusFilter}
              canEdit={canUploadOrEdit}
              canApprove={canApproveOrExport}
              onSelectDoc={(docId) => setSelectedDocId(docId)}
              onStatusFilterChange={(st) => {
                setStatusFilter(st);
                setSelectedDocId(null);
              }}
              onRefreshAll={refreshWorkspace}
            />
          )}

          {tab === "reconciliation" && (
            <ReconciliationView
              clients={clients}
              selectedClientId={selectedClientId}
              period={period}
              canRun={canUploadOrEdit}
              canApprove={canApproveOrExport}
              onRefreshAll={refreshWorkspace}
            />
          )}

          {tab === "exports" && (
            <ExportsAndAuditView
              firm={firm}
              clients={clients}
              queue={queue}
              selectedClientId={selectedClientId}
              period={period}
              userRole={user.role}
              canExport={canApproveOrExport}
              canManageRules={canApproveOrExport}
              onRefreshAll={refreshWorkspace}
            />
          )}
        </div>
      </main>
    </div>
  );
}

export default App;

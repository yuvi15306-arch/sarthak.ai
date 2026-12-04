import type {
  AuditEvent,
  ClientStats,
  DocumentUploadResponse,
  DocumentWorkspace,
  FirmMetrics,
  FirmSummary,
  LedgerMapping,
  LoginResponse,
  MissingReminder,
  ReconciliationMatch,
  ReviewQueueItem,
  UserSummary,
} from "../types/api";

const TOKEN_KEY = "ca_workforce_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(path, { ...init, headers });
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      const err = await resp.json();
      if (typeof err.detail === "string") {
        message = err.detail;
      }
    } catch {
      // ignore non-json error body
    }
    throw new Error(message);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  login: (email: string, password: string) =>
    request<LoginResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  me: () => request<LoginResponse>("/api/auth/me"),

  updateFirmSettings: (settings: Record<string, unknown>) =>
    request<FirmSummary>("/api/firm/settings", {
      method: "PATCH",
      body: JSON.stringify(settings),
    }),

  listFirmUsers: () => request<UserSummary[]>("/api/firm/users"),

  listClients: () => request<ClientStats[]>("/api/clients"),

  createClient: (payload: {
    client_name: string;
    gstin?: string;
    primary_contact_name?: string;
    primary_contact_email?: string;
    accounting_software: string;
  }) =>
    request<ClientStats>("/api/clients", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  uploadDocument: (formData: FormData) =>
    request<DocumentUploadResponse>("/api/documents/upload", {
      method: "POST",
      body: formData,
    }),

  reprocessDocument: (documentId: string) =>
    request(`/api/documents/${documentId}/reprocess`, { method: "POST" }),

  getReviewQueue: (params: { clientId?: string; period?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params.clientId) qs.set("client_id", params.clientId);
    if (params.period) qs.set("period", params.period);
    if (params.status) qs.set("status", params.status);
    return request<ReviewQueueItem[]>(`/api/review-queue?${qs.toString()}`);
  },

  getDocumentWorkspace: (documentId: string) =>
    request<DocumentWorkspace>(`/api/documents/${documentId}/workspace`),

  updateExtractedInvoice: (documentId: string, payload: Record<string, unknown>) =>
    request<DocumentWorkspace>(`/api/documents/${documentId}/invoice`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  decideReview: (
    documentId: string,
    payload: { action: "approved" | "rejected" | "reupload_requested"; comments: string; remember_mapping: boolean }
  ) =>
    request<DocumentWorkspace>(`/api/documents/${documentId}/review`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getReconciliationMatches: (clientId: string, sourceType?: string, period?: string) => {
    const qs = new URLSearchParams({ client_id: clientId });
    if (sourceType) qs.set("source_type", sourceType);
    if (period) qs.set("period", period);
    return request<ReconciliationMatch[]>(`/api/reconciliation/matches?${qs.toString()}`);
  },

  runReconciliation: (clientId: string, sourceType: "bank_statement" | "gstr_2b", period?: string) => {
    const qs = new URLSearchParams({ client_id: clientId, source_type: sourceType });
    if (period) qs.set("period", period);
    return request<{ total_rows: number; matched: number }>(`/api/reconciliation/run?${qs.toString()}`, {
      method: "POST",
    });
  },

  decideReconciliationMatch: (matchId: string, status: "matched" | "rejected" | "mismatch") =>
    request<ReconciliationMatch>(`/api/reconciliation/matches/${matchId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),

  listMissingReminders: (clientId?: string) => {
    const qs = clientId ? `?client_id=${encodeURIComponent(clientId)}` : "";
    return request<MissingReminder[]>(`/api/missing-reminders${qs}`);
  },

  createMissingReminder: (payload: {
    client_id: string;
    period: string;
    expected_item: string;
    category: string;
  }) =>
    request<MissingReminder>("/api/missing-reminders", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  resolveMissingReminder: (id: string) =>
    request<MissingReminder>(`/api/missing-reminders/${id}/resolve`, { method: "PATCH" }),

  listLedgerMappings: () => request<LedgerMapping[]>("/api/ledger-mappings"),

  createLedgerMapping: (payload: {
    client_id?: string | null;
    vendor_key: string;
    vendor_display_name: string;
    suggested_ledger: string;
    voucher_type: string;
    itc_eligible: boolean;
  }) =>
    request<LedgerMapping>("/api/ledger-mappings", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getMetrics: (period?: string) => {
    const qs = period ? `?period=${encodeURIComponent(period)}` : "";
    return request<FirmMetrics>(`/api/metrics${qs}`);
  },

  getAuditEvents: () => request<AuditEvent[]>("/api/audit-events?limit=120"),

  downloadExport: async (payload: {
    client_id?: string;
    period?: string;
    document_ids?: string[];
    format: "tally_csv" | "tally_xml" | "zoho_csv" | "review_pack_csv";
  }): Promise<{ blob: Blob; filename: string }> => {
    const token = getStoredToken();
    const resp = await fetch("/api/exports", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) {
      let msg = `Export failed (${resp.status})`;
      try {
        const j = await resp.json();
        if (j.detail) msg = j.detail;
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    const cd = resp.headers.get("Content-Disposition") || "";
    const match = cd.match(/filename="([^"]+)"/);
    return {
      blob: await resp.blob(),
      filename: match ? match[1] : `export_${payload.format}.csv`,
    };
  },

  sourceFileUrl: (documentId: string) => {
    const token = getStoredToken();
    return `/api/documents/${documentId}/file${token ? `?token=${encodeURIComponent(token)}` : ""}`;
  },
};

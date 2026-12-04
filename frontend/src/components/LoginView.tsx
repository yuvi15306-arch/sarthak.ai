import { useState } from "react";
import { ShieldCheck, Lock } from "lucide-react";

const DEMO_ACCOUNTS = [
  { label: "CA Arjun Mehta", role: "Partner", firm: "Mehta & Associates (Firm A)", email: "arjun@mehtaca.in" },
  { label: "Priya Deshmukh", role: "Reviewer", firm: "Mehta & Associates (Firm A)", email: "priya@mehtaca.in" },
  { label: "Rohit Kulkarni", role: "Preparer", firm: "Mehta & Associates (Firm A)", email: "rohit@mehtaca.in" },
  { label: "Neha Joshi", role: "Read-Only", firm: "Mehta & Associates (Firm A)", email: "audit@mehtaca.in" },
  { label: "CA Kavita Rao", role: "Partner", firm: "Rao & Iyer LLP (Firm B — Isolated)", email: "kavita@raoiyer.in" },
];

interface Props {
  onLogin: (email: string, password: string) => Promise<void>;
}

export function LoginView({ onLogin }: Props) {
  const [email, setEmail] = useState("arjun@mehtaca.in");
  const [password, setPassword] = useState("DemoPass@2026");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (targetEmail: string, targetPass: string) => {
    setError(null);
    setLoading(true);
    try {
      await onLogin(targetEmail, targetPass);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-page">
      <div className="login-brief">
        <div>
          <div className="brand-kicker">AI Accounts Workforce • India</div>
          <h1>Supervised accounting execution for Chartered Accountancy firms.</h1>
          <p style={{ color: "#cbd5e1", maxWidth: "46ch", fontSize: "14px" }}>
            Convert client purchase invoices, bank statements, and GSTR-2B downloads into validated,
            source-linked accounting drafts ready for TallyPrime and Zoho Books—without silent posting
            or mandatory bank credentials.
          </p>
        </div>

        <div style={{ display: "grid", gap: "12px", fontSize: "13px", color: "#cbd5e1" }}>
          <div style={{ display: "flex", gap: "10px", alignItems: "flex-start" }}>
            <ShieldCheck size={18} color="#86efac" style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong style={{ color: "#ffffff" }}>Deterministic GST & Arithmetic Guardrails</strong>
              <div>All totals, CGST/SGST/IGST splits, GSTIN format, and duplicates verified in fixed-precision Decimal code.</div>
            </div>
          </div>
          <div style={{ display: "flex", gap: "10px", alignItems: "flex-start" }}>
            <Lock size={18} color="#86efac" style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong style={{ color: "#ffffff" }}>Strict Tenant Isolation & Human Sign-Off</strong>
              <div>Every firm and client workspace is logically isolated with full RBAC and immutable audit logs.</div>
            </div>
          </div>
        </div>
      </div>

      <div className="login-panel">
        <div className="login-card">
          <h2 style={{ margin: "0 0 4px", fontSize: "18px" }}>Sign in to Operations Desk</h2>
          <p style={{ margin: "0 0 18px", fontSize: "12.5px", color: "var(--ink-muted)" }}>
            Use your firm credentials or select a seeded demo profile below.
          </p>

          {error && (
            <div className="banner banner-error" style={{ marginBottom: 14 }}>
              {error}
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submit(email, password);
            }}
            style={{ display: "flex", flexDirection: "column", gap: 12 }}
          >
            <div className="field-group">
              <label htmlFor="login-email">Work Email</label>
              <input
                id="login-email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>

            <div className="field-group">
              <label htmlFor="login-password">Password</label>
              <input
                id="login-password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>

            <button className="btn btn-primary" type="submit" disabled={loading}>
              {loading ? "Signing in..." : "Sign In"}
            </button>
          </form>

          <div style={{ marginTop: 20, paddingTop: 14, borderTop: "1px solid var(--border)" }}>
            <div style={{ fontSize: "11px", fontWeight: 700, textTransform: "uppercase", color: "var(--ink-muted)" }}>
              Quick Demo Profiles (Pass: DemoPass@2026)
            </div>
            <div className="demo-accounts-grid">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  className="demo-account-btn"
                  disabled={loading}
                  onClick={() => {
                    setEmail(acc.email);
                    setPassword("DemoPass@2026");
                    void submit(acc.email, "DemoPass@2026");
                  }}
                >
                  <div>
                    <strong>{acc.label}</strong>
                    <div style={{ color: "var(--ink-muted)", fontSize: "11px" }}>{acc.firm}</div>
                  </div>
                  <span className="badge">{acc.role}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

full# AI Accounts Workforce — MVP

A supervised AI accounting operations layer for Indian Chartered Accountancy (CA) firms. Built around the founder product blueprint:

- **Tenant-isolated multi-firm workspaces** & Role-Based Access Control (`partner`, `reviewer`, `preparer`, `read_only`)
- **Document Intake** for PDFs, scanned invoice images (PNG/JPG/WEBP), CSV/JSON registers, and bank/GSTR-2B statements with SHA-256 idempotency
- **OCR & Structured Extraction** behind a provider abstraction (supports Google Gemini API when `GEMINI_API_KEY` is set, plus a deterministic Indian tax invoice parser for zero-key local operation) with page/line source references
- **Deterministic Validation Engine** using `Decimal` fixed-precision arithmetic (never floats) for GSTIN format & state codes, CGST/SGST/IGST math, line-item totals, period dates, duplicates, and confidence thresholds
- **Ledger Suggestions & Balanced Dr/Cr Drafts** with firm-specific rule learning (never silently posted; strictly human-approved)
- **Bank Statement & GSTR-2B Reconciliation** matching uploaded records against extracted invoices with match confidence & evidence
- **Side-by-Side Review Studio**, **TallyPrime XML/CSV & Zoho Books CSV Exports**, **Client Follow-up Drafts**, **Pilot Metrics**, and **Immutable Audit Trail**

## Quick Start

### 1. Backend (FastAPI + SQLite)
```bash
cd backend
python -m uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (React + Vite + TypeScript)
```bash
cd frontend
npm run dev
```

### 3. Run Tests
```bash
cd backend
python -m pytest
```

## Demo Credentials
- **Firm A — Mehta & Associates, Chartered Accountants**
  - Partner: `arjun@mehtaca.in` / `DemoPass@2026`
  - Reviewer: `priya@mehtaca.in` / `DemoPass@2026`
  - Preparer: `rohit@mehtaca.in` / `DemoPass@2026`
  - Read-Only: `audit@mehtaca.in` / `DemoPass@2026`
- **Firm B — Rao & Iyer LLP (Tenant Isolation Demo)**
  - Partner: `kavita@raoiyer.in` / `DemoPass@2026`

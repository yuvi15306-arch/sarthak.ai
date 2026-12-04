export interface UserSummary {
  id: string;
  firm_id: string;
  full_name: string;
  email: string;
  role: "partner" | "reviewer" | "preparer" | "read_only";
  status: string;
}

export interface FirmSummary {
  id: string;
  name: string;
  registration_number: string;
  city: string;
  plan: string;
  settings: {
    confidence_threshold?: number;
    high_value_approval_limit?: string;
    default_period?: string;
    baseline_minutes_per_invoice?: number;
    retention_days?: number;
  };
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: UserSummary;
  firm: FirmSummary;
}

export interface ClientStats {
  id: string;
  firm_id: string;
  client_name: string;
  gstin: string | null;
  pan: string | null;
  state_code: string;
  primary_contact_name: string;
  primary_contact_email: string;
  accounting_software: string;
  accounting_settings: Record<string, unknown>;
  created_at: string;
  total_documents: number;
  needs_review_count: number;
  approved_count: number;
  exported_count: number;
  missing_docs_count: number;
}

export interface DocumentItem {
  id: string;
  firm_id: string;
  client_id: string;
  uploaded_by: string;
  original_filename: string;
  file_type: string;
  mime_type: string;
  file_size_bytes: number;
  document_kind: string;
  period: string;
  status: string;
  checksum: string;
  processing_ms: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentUploadResponse {
  document: DocumentItem;
  job: {
    id: string;
    document_id: string;
    job_type: string;
    status: string;
    attempts: number;
    error_message: string | null;
  } | null;
  duplicate_checksum_detected: boolean;
  message: string;
}

export interface ExtractedInvoice {
  id: string;
  document_id: string;
  invoice_number: string;
  invoice_date: string;
  due_date: string;
  supplier_name: string;
  supplier_gstin: string;
  buyer_name: string;
  buyer_gstin: string;
  place_of_supply: string;
  currency: string;
  taxable_value: string;
  cgst_amount: string;
  sgst_amount: string;
  igst_amount: string;
  cess_amount: string;
  total_amount: string;
  line_items: Array<{
    description: string;
    hsn_sac: string;
    quantity: string;
    rate: string;
    taxable_amount: string;
    gst_rate_pct: string;
  }>;
  confidence: number;
  field_confidences: Record<string, number>;
  source_references: Record<string, { page: number; line: number; snippet: string }>;
  provider_name: string;
  model_version: string;
  prompt_version: string;
  correction_count: number;
  updated_at: string;
}

export interface ValidationResult {
  id: string;
  rule_id: string;
  rule_name: string;
  status: "pass" | "warning" | "fail";
  severity: "low" | "medium" | "high";
  explanation: string;
  evidence: Record<string, unknown>;
  created_at: string;
}

export interface AccountingDraft {
  id: string;
  client_id: string;
  document_id: string;
  voucher_type: string;
  expense_ledger: string;
  party_ledger: string;
  narration: string;
  itc_eligible: boolean;
  lines: Array<{ ledger: string; side: "Dr" | "Cr"; amount: string }>;
  suggestion_source: string;
  suggestion_confidence: number;
  status: string;
  reviewer_id: string | null;
  updated_at: string;
}

export interface ApprovalItem {
  id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  user_id: string;
  comments: string;
  timestamp: string;
}

export interface ReviewQueueItem {
  document: DocumentItem;
  client_name: string;
  extracted_invoice: ExtractedInvoice | null;
  accounting_draft: AccountingDraft | null;
  validation_results: ValidationResult[];
  fail_count: number;
  warning_count: number;
  risk_score: number;
  risk_level: "high" | "medium" | "low";
}

export interface DocumentWorkspace extends ReviewQueueItem {
  ocr_text: string;
  ocr_metadata: {
    ocr_engine?: string;
    ocr_confidence?: number;
    page_count?: number;
    pages?: Array<{ page_number: number; lines: string[] }>;
    image_dimensions?: number[] | null;
    quality_warnings?: string[];
  };
  approvals: ApprovalItem[];
}

export interface ReconciliationMatch {
  id: string;
  client_id: string;
  source_record_id: string;
  target_document_id: string | null;
  source_type: "bank_statement" | "gstr_2b";
  match_score: number;
  status: "matched" | "suggested" | "mismatch" | "unmatched" | "rejected";
  evidence: {
    reasons?: string[];
    record_amount?: string;
    invoice_total?: string;
    tax_difference?: string;
    gstr2b_tax?: string;
    books_tax?: string;
  };
  record: {
    id: string;
    txn_date: string;
    reference_no: string;
    counterparty_name: string;
    counterparty_gstin: string;
    amount: string;
    tax_amount: string;
  } | null;
  matched_invoice_number: string | null;
  matched_supplier_name: string | null;
  matched_invoice_total: string | null;
}

export interface MissingReminder {
  id: string;
  client_id: string;
  period: string;
  expected_item: string;
  category: string;
  status: string;
  draft_message: string;
  created_at: string;
}

export interface LedgerMapping {
  id: string;
  firm_id: string;
  client_id: string | null;
  vendor_key: string;
  vendor_display_name: string;
  suggested_ledger: string;
  voucher_type: string;
  itc_eligible: boolean;
  confidence: number;
  created_at: string;
}

export interface AuditEvent {
  id: string;
  user_name: string;
  user_role: string;
  action: string;
  entity_type: string;
  entity_id: string;
  timestamp: string;
  event_metadata: Record<string, unknown>;
}

export interface FirmMetrics {
  total_documents: number;
  active_clients: number;
  status_breakdown: Record<string, number>;
  median_processing_ms: number;
  field_correction_rate_pct: number;
  clean_extraction_rate_pct: number;
  exception_rate_pct: number;
  errors_caught_before_export: number;
  estimated_staff_minutes_saved: number;
  baseline_minutes_per_invoice: number;
  total_taxable_value: string;
  total_gst_value: string;
  total_invoice_value: string;
  pending_missing_documents: number;
  reconciliation_summary: {
    total: number;
    matched: number;
    suggested: number;
    mismatch: number;
    unmatched: number;
  };
}

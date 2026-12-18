export type DocStatus = "queued" | "processing" | "completed" | "needs_review" | "failed";

export interface DocumentSummary {
  id: string;
  original_filename: string;
  file_type: string;
  size_bytes: number;
  status: DocStatus;
  stage: string | null;
  progress: number;
  page_count: number | null;
  sheet_count: number | null;
  ocr_pages: number;
  error_message: string | null;
  warnings: string[];
  attempts: number;
  duplicate_of: string | null;
  processing_ms: number | null;
  created_at: string;
  completed_at: string | null;
  invoice_count: number;
  review_count: number;
}

export interface LineItem {
  id?: number;
  position?: number;
  description: string | null;
  quantity: number | null;
  unit_price: number | null;
  amount: number | null;
}

export interface Issue {
  id: number;
  rule: string;
  field: string | null;
  severity: "error" | "warning" | "info";
  message: string;
}

export interface Correction {
  id: number;
  field: string;
  old_value: string | null;
  new_value: string | null;
  corrected_by: string;
  created_at: string;
}

export interface Invoice {
  id: string;
  document_id: string;
  position: number;
  source_pages: number[];
  source_sheet: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  subtotal: number | null;
  tax: number | null;
  total: number | null;
  currency: string | null;
  field_confidence: Record<string, number>;
  uncertain_fields: string[];
  extraction_method: string;
  extraction_notes: string | null;
  needs_review: boolean;
  is_corrected: boolean;
  reviewed_at: string | null;
  line_items: LineItem[];
  issues: Issue[];
  corrections?: Correction[];
}

export interface DocumentDetail extends DocumentSummary {
  invoices: Invoice[];
}

export interface InvoiceListItem {
  id: string;
  document_id: string;
  document_filename: string;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  total: number | null;
  currency: string | null;
  needs_review: boolean;
  is_corrected: boolean;
  issue_count: number;
  extraction_method: string;
}

export interface ProcessingEvent {
  id: number;
  attempt: number;
  step: string;
  status: string;
  duration_ms: number | null;
  message: string | null;
  created_at: string;
}

export interface PageText {
  page_number: number;
  sheet_name: string | null;
  method: string;
  ocr_confidence: number | null;
  text: string;
}

export interface Stats {
  documents: number;
  by_status: Record<string, number>;
  invoices: number;
  invoices_needing_review: number;
  total_amount_by_currency: Record<string, number>;
  avg_processing_ms: number | null;
  success_rate: number | null;
  llm_enabled: boolean;
  llm_provider?: "gemini" | null;
  llm_model?: string | null;
  embedding_backend: string;
}

export interface SemanticHit {
  document_id: string;
  document_filename: string;
  invoice_id: string | null;
  page_number: number | null;
  kind: string;
  score: number;
  snippet: string;
}

export interface CrossVerifyResult {
  id: string;
  left_document_id: string;
  right_document_id: string;
  summary: Record<string, number>;
  results: {
    invoice_number: string;
    status: "match" | "partial" | "mismatch" | "missing_in_left" | "missing_in_right";
    mismatches: { field: string; left: string | null; right: string | null; kind: string }[];
  }[];
  created_at: string;
}

export interface DocumentList {
  items: DocumentSummary[];
  total: number;
}

export interface InvoiceList {
  items: InvoiceListItem[];
  total: number;
}

export interface UploadResponse {
  accepted: { id: string; filename: string; status: DocStatus; duplicate_of: string | null }[];
  rejected: { filename: string; reason: string }[];
}

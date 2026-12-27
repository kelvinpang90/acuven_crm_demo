// === User ===
export interface User {
  id: string;
  name: string;
  email: string;
  role: 'admin' | 'manager' | 'sales';
  avatar_url: string | null;
  language: string;
  manager_id: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

// === Contact ===
export type DealStatus = 'lead' | 'following' | 'negotiating' | 'won' | 'lost';
export type LostReason = 'price' | 'competitor' | 'budget' | 'no_need' | 'unfit' | 'unreachable' | 'other';
export type Priority = 'high' | 'mid' | 'low';

export interface Contact {
  id: string;
  name: string;
  company: string | null;
  industry: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  notes: string | null;
  assigned_to: string | null;
  assigned_to_name?: string | null;
  last_contact: string | null;
  tags: string[] | null;
  is_archived: number;
  autocount_customer_code: string | null;
  total_deal_amount: number;
  deal_count: number;
  sources: string[];
  wa_handover_active: boolean;
  wa_handover_expires_at: string | null;
  wa_handover_updated_at: string | null;
  phone_conflict: boolean;
  // Only the detail endpoint returns it (docs/chatbot-workbench.md 5.2).
  workbench_reply_available?: boolean;
  deleted_at: string | null;
  created_at: string;
  updated_at: string;
}

// === AutoCount ===
export type AutocountDocType = 'invoice' | 'quotation';

export interface AutocountLineItem {
  product_code: string | null;
  description: string | null;
  qty: number | null;
  unit: string | null;
  unit_price: number | null;
  discount_amt: number | null;
  sub_total: number | null;
}

export interface AutocountDocument {
  id: string;
  doc_type: AutocountDocType;
  doc_no: string;
  customer_code: string;
  contact_id: string | null;
  status: string;
  total_amount: number;
  currency_code: string;
  doc_date: string | null;
  outstanding_amount: number | null;
  due_date: string | null;
  validity: string | null;
  line_items: AutocountLineItem[];
  synced_at: string;
}

export interface AutocountSyncResult {
  customers_synced: number;
  invoices_synced: number;
  invoices_unmatched: number;
  quotations_synced: number;
  quotations_unmatched: number;
  synced_at: string;
}

// === Deal ===
export interface Deal {
  id: string;
  contact_id: string;
  contact_name?: string | null;
  contact_company?: string | null;
  title: string | null;
  status: DealStatus;
  priority: Priority;
  amount: number;
  source: string | null;
  assigned_to: string | null;
  assigned_to_name?: string | null;
  won_at: string | null;
  lost_reason: LostReason | null;
  lost_note: string | null;
  lost_at: string | null;
  // YYYY-MM-DD or null (docs/sales-forecast.md 4.1).
  expected_close_date: string | null;
  // The deal's project that is not deleted (docs/won-deal-to-project.md 4.3).
  project_id: string | null;
  created_at: string;
  updated_at: string;
}

// === Activity ===
export type ActivityType = 'phone' | 'email' | 'meeting' | 'WhatsApp' | 'other' | 'status change';

export interface Activity {
  id: string;
  contact_id: string;
  deal_id: string;
  user_id: string;
  type: ActivityType;
  content: string | null;
  follow_date: string;
  created_at: string;
  user_name?: string;
}

// === Task ===
export interface Task {
  id: string;
  title: string;
  contact_id: string | null;
  assigned_to: string | null;
  priority: Priority;
  due_date: string | null;
  is_done: boolean;
  done_at: string | null;
  created_at: string;
  updated_at: string;
  contact_name?: string;
  assigned_to_name?: string;
}

// === Message ===
export type MessageChannel = 'whatsapp' | 'email';
export type MessageDirection = 'inbound' | 'outbound';
export type MessageAuthorKind = 'customer' | 'ai' | 'console' | 'agent' | 'workbench' | 'phone';
export type MessageDeliveryStatus = 'sent' | 'delivered' | 'read' | 'failed';

export interface Message {
  id: string;
  contact_id: string | null;
  channel: MessageChannel;
  direction: MessageDirection;
  sender_id: string;
  recipient_id: string;
  subject: string | null;
  body: string;
  external_id: string | null;
  is_read: boolean;
  assigned_to: string | null;
  author_kind: MessageAuthorKind | null;
  bot_id: string | null;
  delivery_status: MessageDeliveryStatus | null;
  delivery_error: string | null;
  created_at: string;
  contact_name?: string;
  sent_by: string | null;
  sent_by_name: string | null;
  // Set for template messages only.
  template_name: string | null;
}

export type TriageIntent =
  | 'inquiry'
  | 'quotation'
  | 'order'
  | 'complaint'
  | 'after_sales'
  | 'appointment'
  | 'other';
export type TriageUrgency = 'low' | 'normal' | 'high' | 'urgent';

// The AI's intent and urgency labels for a customer's conversation.
export interface ConversationTriage {
  intent: TriageIntent;
  urgency: TriageUrgency;
  triaged_at: string;
}

// A customer's latest message, as one row of the grouped inbox.
export interface Conversation extends Message {
  unread_count: number;
  triage: ConversationTriage | null;
}

// === Routing Rule ===
export type RoutingStrategy = 'workload' | 'region' | 'win_rate';

export interface RoutingRule {
  id: string;
  name: string;
  is_active: boolean;
  priority: number;
  strategy: RoutingStrategy;
  conditions: Record<string, unknown> | null;
  target_users: string[] | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

// === Sales Target ===
export interface SalesTarget {
  id: string;
  user_id: string;
  year: number;
  month: number;
  target_amount: number;
  target_count: number;
  created_at: string;
  updated_at: string;
}

// === Project Tracking (self-contained module) ===
// Data-independent from the CRM core: own entities, own mock service layer.
export type ProjectAlertLevel = 'normal' | 'watch' | 'urgent' | 'done';

export interface ProjectStepHistory {
  id: string;
  project_id: string;
  step_no: number; // 1-12
  entered_at: string; // ISO datetime the project entered this step
  updated_by: string; // project manager name
  note: string | null;
  photos: string[]; // file labels, used by steps 3 (inspection) & 10 (completion)
}

export interface Project {
  id: string;
  customer_name: string;
  address: string;
  service_type: string;
  project_manager: string;
  current_step: number; // 1-12
  created_at: string;
  last_updated_at: string;
  // Warranty confirmation (step 12 gate): set once when the project first
  // advances into warranty_active; null for projects that reached step 12
  // before this feature existed.
  satisfaction_score: number | null; // 1-10
  customer_feedback: string | null;
  signature_data: string | null; // base64 PNG data URI
  signed_at: string | null;
  history: ProjectStepHistory[];
  // Only GET /projects/{id} carries this; null when there is no source the
  // caller may see (docs/won-deal-to-project.md 4.4).
  deal?: ProjectDealSource | null;
}

// The deal a project was built from. `contact_id` is null when the caller
// may not open the customer.
export interface ProjectDealSource {
  title: string | null;
  status: DealStatus;
  contact_id: string | null;
  contact_name: string;
}

// GET /projects/from-deal/{deal_id}: `project_id` set when the deal already
// has a project, otherwise the last three fields prefill the form (4.1).
export interface ProjectDealPrefill {
  project_id: string | null;
  deal_title: string | null;
  contact_name: string;
  customer_name: string;
  address: string;
  service_type: string;
}

// Editable fields for create/update (matches backend ProjectCreate/Update).
export interface ProjectInput {
  customer_name: string;
  address: string;
  service_type: string;
  project_manager: string;
  current_step: number;
}

// GET/PUT /company-profile (docs/quotation.md 3.2). Never filled in, every text
// is empty and the tax rate "0.00"; the rate is a two-decimal string.
export interface CompanyProfile {
  name: string;
  address: string;
  phone: string;
  email: string;
  sst_no: string;
  default_tax_rate: string;
  default_terms: string;
}

// PUT body: only `name` is required; a tax rate not sent is 0.
export type CompanyProfileInput = Omit<CompanyProfile, 'default_tax_rate'> & {
  default_tax_rate?: string;
};

// === Quotations (docs/quotation.md section 11 items 1 to 3) ===
// Amounts, quantities and the tax rate are two-decimal strings; dates are
// YYYY-MM-DD. `number` is null for a draft.
export type QuotationStatus = 'draft' | 'issued';

export interface QuotationDeal {
  id: string;
  title: string | null;
  status: DealStatus;
  contact_name: string;
  amount: string;
}

export interface QuotationItem {
  description: string;
  quantity: string;
  unit: string;
  unit_price: string;
  amount: string;
}

export interface QuotationSeller {
  name: string;
  address: string;
  phone: string;
  email: string;
  sst_no: string;
}

export interface Quotation {
  id: number;
  number: string | null;
  deal_id: string;
  status: QuotationStatus;
  expired: boolean;
  version: number;
  customer_name: string;
  customer_company: string;
  customer_address: string;
  items: QuotationItem[];
  subtotal: string;
  discount: string;
  tax_rate: string;
  tax_amount: string;
  total: string;
  terms: string;
  validity_days: number;
  issue_date: string | null;
  valid_until: string | null;
  seller: QuotationSeller | null;
  issued_at: string | null;
  created_at: string | null;
  updated_at: string | null;
  deal: QuotationDeal;
}

export type QuotationSummary = Pick<
  Quotation,
  'id' | 'number' | 'status' | 'expired' | 'issue_date' | 'valid_until' | 'total'
>;

export interface QuotationList {
  deal: QuotationDeal;
  quotations: QuotationSummary[];
}

// GET /quotations/prefill (section 11 item 4): one line, quantity "1.00",
// unit and unit price "".
export interface QuotationPrefill {
  deal: QuotationDeal;
  customer_name: string;
  customer_company: string;
  customer_address: string;
  items: Pick<QuotationItem, 'description' | 'quantity' | 'unit' | 'unit_price'>[];
  discount: string;
  tax_rate: string;
  terms: string;
  validity_days: number;
}

// What the form sends when creating or replacing a draft (section 11 item 6).
export interface QuotationFieldsInput {
  customer_name: string;
  customer_company: string;
  customer_address: string;
  items: Pick<QuotationItem, 'description' | 'quantity' | 'unit' | 'unit_price'>[];
  discount: string;
  tax_rate: string;
  validity_days: number;
  terms: string;
}

// null when the deal amount was not asked to change.
export interface IssuedQuotation extends Quotation {
  deal_amount_updated: boolean | null;
}

// === API Response ===
export interface ApiResponse<T = unknown> {
  success: boolean;
  data: T;
  message: string;
}

export interface PaginatedResponse<T> {
  data: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ApiError {
  success: false;
  error: {
    code: string;
    message: string;
    fields?: Record<string, string | null> | null;
  };
}

// === AI Assistance ===
export interface AiStatus {
  enabled: boolean;
}

export interface AiConversationBrief {
  request_id: string | null;
  customer_need: string;
  conversation_state: string;
  customer_mood: 'calm' | 'neutral' | 'frustrated' | 'urgent';
  open_questions: string[];
  suggested_next_step: string;
  truncated: boolean;
}

export interface AiContactSummary {
  request_id: string | null;
  summary: string;
  suggested_next_step: string;
  truncated: boolean;
}

export type AiContactExtractField = 'name' | 'company' | 'industry' | 'email' | 'phone' | 'address';

export interface AiContactExtractSuggestion {
  field: AiContactExtractField;
  value: string;
  evidence: string;
  message_index: number;
}

export interface AiContactExtract {
  request_id: string | null;
  suggestions: AiContactExtractSuggestion[];
  truncated: boolean;
}

export interface AiDealNextStep {
  request_id: string | null;
  assessment: string;
  stall_reason: string;
  next_steps: string[];
  idle_days: number;
  days_in_status: number;
  stalled: boolean;
  truncated: boolean;
}

export interface AiDashboardInsight {
  request_id: string | null;
  headline: string;
  observations: string[];
  suggestions: string[];
  truncated: boolean;
}

export type AiLanguage = 'zh-CN' | 'en' | 'ms';

export interface AiReplyDraft {
  request_id: string | null;
  draft: string;
  subject: string | null;
  note_for_agent: string;
}

export type AiProjectReportType = 'inspection' | 'completion';

export interface AiProjectReport {
  request_id: string | null;
  title: string;
  body: string;
  note_for_agent: string;
}

export interface AiTranslation {
  request_id: string | null;
  translation: string;
  detected_language: AiLanguage | 'other';
}

export interface AiFollowUpTaskDraft {
  title: string;
  due_date: string | null;
  priority: Priority;
}

export interface AiFollowUpDraft {
  request_id: string | null;
  activity_type: Exclude<ActivityType, 'status change'>;
  content: string;
  tasks: AiFollowUpTaskDraft[];
}

export interface AiFollowUpFromChat extends AiFollowUpDraft {
  since: string | null;
  truncated: boolean;
}

// The CRM fields an import column can be mapped to (docs/contact-import-columns.md section 2).
export type ImportField =
  | 'name'
  | 'company'
  | 'industry'
  | 'email'
  | 'phone'
  | 'address'
  | 'notes'
  | 'tags'
  | 'assigned_to_email'
  | 'status'
  | 'priority'
  | 'deal_value'
  | 'deal_title'
  | 'id';

export interface ContactImportResult {
  total: number;
  inserted: number;
  deals_added: number;
  skipped: number;
  errors: Array<{ row: number; field: string; message: string }>;
}

export type DuplicateRule = 'phone' | 'email' | 'name_company';

export interface DuplicateContact {
  id: string;
  name: string;
  company: string | null;
  assigned_to_name: string | null;
  rules: DuplicateRule[];
}

// Matches the user may not open are only counted (docs/contact-duplicate-hints.md section 4).
export interface DuplicateResult {
  visible: DuplicateContact[];
  hidden_count: number;
}

export interface DuplicateCheckRequest {
  name?: string | null;
  company?: string | null;
  email?: string | null;
  phone?: string | null;
}

// Assignee suggestion (docs/contact-assign-suggest.md section 9, items 2 and 4).
export interface AssignSuggestionRequest {
  name: string | null;
  company: string | null;
  industry: string | null;
  address: string | null;
}

export interface AssignRulePick {
  user_id: string | null;
  user_name: string | null;
  rule_name: string | null;
  fallback: boolean;
  selectable: boolean;
}

export interface AssignCandidate {
  user_id: string;
  name: string;
  contact_count: number;
  open_deal_count: number;
  won_90d: number;
  total_90d: number;
  industry_contact_count: number | null;
  industry_won_count: number | null;
}

export interface AssignSuggestionResult {
  rule_pick: AssignRulePick;
  candidates: AssignCandidate[];
}

export interface AiImportColumn {
  header: string;
  samples: string[];
}

export interface AiImportColumnMapping {
  header: string;
  field: ImportField | null;
}

export interface AiImportColumns {
  request_id: string | null;
  mappings: AiImportColumnMapping[];
}

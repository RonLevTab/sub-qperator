// Hand-written from the API contract; `npm run gen:types` writes the generated schema beside it.

export type FieldType = "text" | "reference" | "code" | "enum" | "date" | "time" | "integer" | "weight" | "decimal";
export type Source = "mail" | "history" | "directory" | "empty";
export type Origin = "mail" | "either" | "habit";
export type OrderStatus = "queued" | "running" | "review" | "approved" | "failed" | "held" | "not_order";
export type FlagLevel = "warn" | "info";
export type Value = string | number | null;
export type Values = Record<string, Value>;

export type PromptBlock = "instructions" | "fields" | "directories" | "history" | "recent" | "corrections" | "mail";

export interface Health {
  ok: boolean;
  llm: "live" | "replay" | "none";
  model: string;
  free: boolean;
  budget: { cap: number; spent: number };
  // `blocks` is optional: token counts per prompt part, when the backend reports them.
  desk: { rows: number; est_tokens: number; blocks?: Partial<Record<PromptBlock, number>> };
}

export interface OrderListItem {
  id: string;
  order_index: number;
  order_count: number;
  label: string | null;
  status: OrderStatus;
  received_at: string;
  started_at?: string | null;
  sender: string;
  subject: string;
  customer_code: string | null;
  customer_name: string | null;
  order_no: string | null;
  flags: number;
  habit_fields: number;
  filled: number;
  total: number;
  prompt_tokens: number | null;
  cached_tokens: number | null;
  latency_s: number | null;
  cost_usd: number | null;
  triage_reason: string | null;
}

export interface OrderList {
  items: OrderListItem[];
  counts: Partial<Record<OrderStatus, number>>;
}

export interface OrderQuery {
  status?: OrderStatus;
  q?: string;
  limit?: number;
  offset?: number;
}

export interface Flag {
  code: string;
  message: string;
  level: FlagLevel;
}

export interface MasterRecord {
  name: string | null;
  street: string | null;
  postcode: string | null;
  city: string | null;
  country: string | null;
}

export interface HabitCount {
  value: string;
  count: number;
}

export interface OrderField {
  key: string;
  label: string;
  type: FieldType;
  group: string;
  required: boolean;
  values: string[];
  table: string | null;
  value: Value;
  model_value: Value;
  source: Source;
  quote: string;
  quote_span: [number, number] | null;
  past_orders: string[];
  note: string;
  flags: Flag[];
  edited: boolean;
  master: MasterRecord | null;
  habit: HabitCount[];
}

export interface MailAttachment {
  n: number;
  filename: string;
  content_type: string;
  size: number;
  to_model: boolean;
}

export interface MailView {
  id?: string;
  sender: string;
  to: string[];
  subject: string;
  received_at: string;
  text: string;
  attachments: MailAttachment[];
}

export interface Usage {
  prompt_tokens: number;
  cached_tokens: number;
  completion_tokens: number;
  reasoning_tokens: number;
  latency_ms: number;
  cost_usd: number;
}

export interface Triage {
  decision: "order" | "not_order";
  reason: string;
  model: string;
  latency_ms: number;
}

export type Row = Record<string, string | number | boolean | null>;

export interface Sibling {
  id: string;
  order_index: number;
  status: OrderStatus;
  label: string | null;
}

export interface OrderDetail {
  id: string;
  mail_id?: string;
  order_index: number;
  order_count: number;
  label: string | null;
  mail_summary: string | null;
  // Every order of the mail, this one included, by order_index.
  siblings: Sibling[];
  status: OrderStatus;
  started_at?: string | null;
  status_reason: string | null;
  order_no: string | null;
  summary: string;
  mail: MailView;
  fields: OrderField[];
  evidence: Record<string, Row>;
  usage: Usage | null;
  outputs: string[];
  approved_at: string | null;
  rerun_note: string | null;
  triage: Triage | null;
}

export interface MailCreated {
  mail_id: string;
  order_id: string;
}

export interface OutputFile {
  name: string;
  filename: string;
}

export interface ApproveResult {
  order_no: string;
  outputs: OutputFile[];
  memory: { row_added: boolean; corrections: number };
  deliveries: unknown[];
}

export interface Issue {
  loc: (string | number)[];
  msg: string;
}

export type OutputKind = "json" | "csv" | "tms_xml" | "iftmin" | "jinja";

export interface FieldDef {
  key: string;
  label: string;
  type: FieldType;
  group?: string;
  required?: boolean;
  origin?: Origin;
  values?: string[];
  table?: string | null;
  fill?: Record<string, string>;
  min?: number | null;
  max?: number | null;
  max_length?: number | null;
  role?: string | null;
  hint?: string;
}

export interface TableDef {
  name: string;
  role: "history" | "directory";
  file: string;
  key: string;
  customer?: string | null;
  date?: string | null;
  domain?: string | null;
  description?: string;
}

export interface OutputDef {
  name: string;
  kind: OutputKind;
  template?: string | null;
  filename?: string;
  enabled?: boolean;
  options?: Record<string, string>;
}

export interface Profile {
  name: string;
  version: number;
  description: string;
  order_no_prefix: string;
  tables: TableDef[];
  fields: FieldDef[];
  outputs: OutputDef[];
}

export interface TableInfo {
  name: string;
  role: "history" | "directory";
  file: string;
  rows: number;
  columns: string[] | number;
  est_tokens: number;
}

export type ConnectorKind = "webhook" | "imap" | "folder" | "graph" | "gmail" | "smtp" | "outbox" | "http";
export type SettingValue = string | number | boolean;

export interface Connector {
  kind: ConnectorKind;
  name: string;
  enabled: boolean;
  settings: Record<string, SettingValue>;
  secret_env: Record<string, string>;
  secret_set: Record<string, boolean>;
}

export interface ConnectorTest {
  ok: boolean;
  detail: string;
}

export interface PreviewRequest {
  output: string;
  order_id: string;
  // The unsaved template text, sent while a template is being edited.
  template?: string;
}

export interface Preview {
  text: string;
}

export interface Settings {
  effort: "low" | "high" | "max";
  history_format: "csv" | "grouped" | "jsonl";
  budget_cap_usd: number;
  reply_on_approve: boolean;
  poll_seconds: number;
}

export interface UsageSummary {
  calls: number;
  spent_list_price: number;
  cached_share: number;
  mean_latency_s: number;
  by_day: { day: string; calls: number; cost: number }[];
}

export interface ChartSeries {
  name: string;
  values?: number[];
  lo?: number[];
  hi?: number[];
  points?: [number, number][];
}

export interface Chart {
  id: string;
  kind: "bar" | "line";
  title: string;
  y_format: "percent" | "number";
  x_scale?: "log";
  categories?: string[];
  series: ChartSeries[];
  note?: string;
}

export type Cell = string | number | null;

export interface ResultTable {
  id: string;
  title: string;
  columns: string[];
  rows: (Cell[] | Record<string, Cell>)[];
}

export interface Results {
  headline?: { label: string; value: string | number; note?: string }[];
  charts?: Chart[];
  tables?: ResultTable[];
}

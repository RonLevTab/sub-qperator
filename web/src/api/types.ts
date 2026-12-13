// The API's types come from its OpenAPI snapshot (`npm run gen:types` writes schema.d.ts); only page-side types are written here.
import type { components, operations } from "./schema";

type Schemas = components["schemas"];

export type Health = Schemas["Health"];
export type MailAccount = Schemas["MailAccount"];
export type MailProvider = MailAccount["provider"];
export type OAuthStart = Schemas["OAuthStart"];
export type PromptBlocks = Schemas["PromptBlocks"];
export type PromptBlock = keyof PromptBlocks;

export type OrderList = Schemas["OrderList"];
export type OrderListItem = Schemas["OrderListItem"];
export type OrderStatus = OrderListItem["status"];
export type OrderQuery = NonNullable<operations["list_orders_api_orders_get"]["parameters"]["query"]>;
export type Sibling = Schemas["Sibling"];
export type OrderDetail = Schemas["OrderDetail"];
export type OrderField = Schemas["FieldOut"];
export type FieldType = OrderField["type"];
export type Source = OrderField["source"];
export type Origin = OrderField["origin"];
export type Value = OrderField["value"];
export type Values = Record<string, Value>;
export type Flag = Schemas["Flag"];
export type HabitCount = Schemas["HabitValue"];
export type MasterRecord = NonNullable<OrderField["master"]>;
export type MailView = Schemas["MailOut"];
export type MailAttachment = Schemas["AttachmentOut"];
export type Usage = Schemas["UsageOut"];
export type Triage = Schemas["Triage"];

export type MailCreated = Schemas["MailCreated"];
export type TypedOrder = Schemas["TypedOrder"];
export type FieldsOut = Schemas["FieldsOut"];
export type ApproveResult = Schemas["ApproveOut"];
export type OutputFile = Schemas["OutputFile"];
export type ErrorBody = Schemas["ErrorBody"];
export type Issue = Pick<Schemas["ErrorItem"], "loc" | "msg">;

export type ProfileOut = Schemas["ProfileOut"];
export type Profile = Schemas["Profile-Output"];
export type ProfileInput = Schemas["Profile-Input"];
export type FieldDef = Schemas["FieldDef-Output"];
export type TableDef = Schemas["TableDef"];
export type OutputDef = Schemas["OutputDef"];
export type OutputKind = OutputDef["kind"];
export type TableInfo = Schemas["TableInfo"];
export type TableRows = Schemas["TableRows"];
export type TableUpload = Schemas["TableUpload"];
export type Row = TableRows["rows"][number];
export type ConnectorDef = Schemas["ConnectorDef"];
export type ConnectorKind = ConnectorDef["kind"];
export type SettingValue = NonNullable<ConnectorDef["settings"]>[string];
export type ConnectorTest = Schemas["ConnectorTest"];
export type PreviewRequest = Schemas["PreviewIn"];
export type Preview = Schemas["PreviewOut"];
export type TemplateOut = Schemas["TemplateOut"];
export type Settings = Schemas["AppSettings"];
export type UsageSummary = Schemas["UsageSummary"];
export type ChangesOut = Schemas["ChangesOut"];
export type RulesOut = Schemas["RulesOut"];
export type Rule = Schemas["Rule"];
export type ChangeReport = Schemas["ChangeReport"];
export type Change = Schemas["Change"];

// The API types a connector's kind as any text; the page knows the kinds a connector can be saved as.
export type Connector = Omit<Schemas["ConnectorOut"], "kind"> & { kind: ConnectorKind };

// GET /api/results is untyped in the API: it serves the benchmark's summary file as written.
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

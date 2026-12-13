import { BASE, STATIC, WRITE_DISABLED } from "../lib/env";
import { filterOrders, filterRows, staticUrl } from "./static";
import type {
  ApproveResult,
  ChangesOut,
  RulesOut,
  Connector,
  ConnectorDef,
  ConnectorTest,
  ErrorBody,
  FieldsOut,
  Health,
  Issue,
  MailAccount,
  MailAttachment,
  MailCreated,
  MailProvider,
  OAuthStart,
  OrderDetail,
  OrderList,
  OrderQuery,
  OutputDef,
  Preview,
  PreviewRequest,
  ProfileInput,
  ProfileOut,
  Results,
  Settings,
  TableInfo,
  TableRows,
  TableUpload,
  TemplateOut,
  TypedOrder,
  UsageSummary,
  Values,
} from "./types";

type Query = Record<string, string | number | null | undefined>;
type Body = { json: unknown } | { form: FormData };
// The API's ids are numbers; a page's address holds them as text.
type Id = string | number;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly body: unknown,
  ) {
    super(messageOf(status, body));
  }

  /** FastAPI's 422 detail, with each location as a list of keys. */
  get issues(): Issue[] {
    const detail = (this.body as { detail?: unknown } | null)?.detail;
    if (!Array.isArray(detail)) return [];
    return detail.map((d: { loc?: unknown; msg?: unknown }) => ({
      loc: Array.isArray(d.loc) ? d.loc : String(d.loc ?? "").split("."),
      msg: String(d.msg ?? ""),
    }));
  }
}

function messageOf(status: number, body: unknown): string {
  const error = body as Partial<ErrorBody> | null;
  if (typeof error?.detail === "string") return error.detail;
  if (Array.isArray(error?.detail)) return error.detail.map((d) => d.msg).join("; ");
  if (error?.message) return error.message;
  if (typeof body === "string" && body.trim() && !body.trimStart().startsWith("<")) return body.slice(0, 300);
  return `The server answered ${status}.`;
}

function queryString(query?: Query): string {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v != null && v !== "") params.set(k, String(v));
  const s = params.toString();
  return s ? `?${s}` : "";
}

/** The URL a link, an image or an iframe opens for an API path. */
export function apiHref(path: string): string {
  return STATIC ? staticUrl(path, BASE) : `/api${path}`;
}

async function send<T>(method: string, path: string, body?: Body, query?: Query, as: "json" | "text" = "json"): Promise<T> {
  if (STATIC && method !== "GET") throw new ApiError(405, { detail: WRITE_DISABLED });
  const init: RequestInit = { method };
  if (body && "json" in body) {
    init.body = JSON.stringify(body.json);
    init.headers = { "Content-Type": "application/json" };
  }
  if (body && "form" in body) init.body = body.form;
  const res = await fetch(STATIC ? apiHref(path) : `/api${path}${queryString(query)}`, init);
  const text = await res.text();
  if (!res.ok) throw new ApiError(res.status, parse(text));
  return (as === "text" ? text : parse(text)) as T;
}

function parse(text: string): unknown {
  try {
    return text ? JSON.parse(text) : null;
  } catch {
    return text;
  }
}

const get = <T>(path: string, query?: Query) => send<T>("GET", path, undefined, query);
const form = (entries: Record<string, string | Blob>) => {
  const data = new FormData();
  for (const [k, v] of Object.entries(entries)) data.append(k, v);
  return { form: data };
};
const id = encodeURIComponent;

// A connector is saved as its definition: the API refuses what it only reports (which secrets are set, the hook's path).
const definition = ({ kind, name, enabled, settings, secret_env }: Connector): ConnectorDef => ({
  kind,
  name,
  enabled,
  settings,
  secret_env,
});

export const api = {
  health: () => get<Health>("/health"),

  orders: async (query: OrderQuery) =>
    STATIC ? filterOrders(await get<OrderList>("/orders"), query) : get<OrderList>("/orders", { ...query }),
  order: (orderId: Id) => get<OrderDetail>(`/orders/${id(orderId)}`),
  uploadMail: (file: File) => send<MailCreated>("POST", "/mails", form({ file })),
  pasteMail: (text: string) => send<MailCreated>("POST", "/mails", { json: { text } }),
  addTypedOrder: (values: Record<string, string>, note: string) =>
    send<MailCreated>("POST", "/mails/typed", { json: { values, note } satisfies TypedOrder }),
  saveDraft: (orderId: Id, values: Values) =>
    send<FieldsOut>("PATCH", `/orders/${id(orderId)}/draft`, { json: { values } }),
  approve: (orderId: Id, values: Values) =>
    send<ApproveResult>("POST", `/orders/${id(orderId)}/approve`, { json: { values } }),
  rerun: (orderId: Id, note: string) => send<unknown>("POST", `/orders/${id(orderId)}/rerun`, { json: { note } }),
  readAnyway: (orderId: Id) => send<unknown>("POST", `/orders/${id(orderId)}/read-anyway`),
  outputHref: (orderId: Id, name: string) => apiHref(`/orders/${id(orderId)}/outputs/${id(name)}`),
  attachmentHref: (mailId: string, a: MailAttachment) => apiHref(`/mails/${id(mailId)}/attachments/${a.n}`),

  profile: async () => (await get<ProfileOut>("/profile")).profile,
  saveProfile: async (profile: ProfileInput) => (await send<ProfileOut>("PUT", "/profile", { json: profile })).profile,
  profileYamlHref: () => apiHref("/profile.yaml"),

  tables: () => get<TableInfo[]>("/tables"),
  syncTable: (name: string) => send<TableUpload>("POST", `/tables/${id(name)}/sync`),
  uploadTable: (name: string, file: File) => send<unknown>("POST", "/tables", form({ file, name })),
  tableRows: async (name: string, q = "", limit = 50) =>
    STATIC
      ? filterRows(await get<TableRows>(`/tables/${id(name)}/rows`), q, limit)
      : get<TableRows>(`/tables/${id(name)}/rows`, { q, limit }),

  connectors: () => get<Connector[]>("/connectors"),
  saveConnectors: (list: Connector[]) => send<Connector[]>("PUT", "/connectors", { json: list.map(definition) }),
  testConnector: (name: string) => send<ConnectorTest>("POST", `/connectors/${id(name)}/test`),
  mailAccounts: () => get<MailAccount[]>("/oauth"),
  startMailSignIn: (provider: MailProvider) => get<OAuthStart>(`/oauth/${provider}/start`),
  disconnectMail: (provider: MailProvider) => send<MailAccount[]>("POST", `/oauth/${provider}/disconnect`),

  outputs: () => get<OutputDef[]>("/outputs"),
  saveOutputs: (list: OutputDef[]) => send<OutputDef[]>("PUT", "/outputs", { json: list }),
  // The static demo has no renderer: it shows the file recorded for that order.
  preview: async (req: PreviewRequest): Promise<Preview> =>
    STATIC
      ? {
          filename: req.output,
          media_type: "text/plain",
          text: await send<string>("GET", `/orders/${id(req.order_id)}/outputs/${id(req.output)}`, undefined, undefined, "text"),
        }
      : send<Preview>("POST", "/outputs/preview", { json: req }),
  template: async (name: string) => (await get<TemplateOut>(`/templates/${id(name)}`)).text,
  saveTemplate: (name: string, text: string) => send<TemplateOut>("PUT", `/templates/${id(name)}`, { json: { text } }),

  settings: () => get<Settings>("/settings"),
  saveSettings: (settings: Settings) => send<Settings>("PUT", "/settings", { json: settings }),
  usage: () => get<UsageSummary>("/usage"),
  results: () => get<Results>("/results"),
  changes: () => get<ChangesOut>("/changes"),
  askChanges: () => send<ChangesOut>("POST", "/changes"),
  rules: () => get<RulesOut>("/notices"),
  rebuildRules: () => send<RulesOut>("POST", "/notices"),
};

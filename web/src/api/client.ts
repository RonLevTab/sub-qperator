import { BASE, STATIC, WRITE_DISABLED } from "../lib/env";
import { filterOrders, filterRows, staticUrl } from "./static";
import type {
  ApproveResult,
  Connector,
  ConnectorTest,
  Health,
  Issue,
  MailAttachment,
  MailCreated,
  OrderDetail,
  OrderList,
  OrderQuery,
  OutputDef,
  Preview,
  PreviewRequest,
  Profile,
  Results,
  Row,
  Settings,
  TableInfo,
  UsageSummary,
  Values,
} from "./types";

type Query = Record<string, string | number | undefined>;
type Body = { json: unknown } | { form: FormData } | { text: string };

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
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d: { msg?: string }) => d.msg).join("; ");
  if (typeof body === "string" && body.trim() && !body.trimStart().startsWith("<")) return body.slice(0, 300);
  return `The server answered ${status}.`;
}

function queryString(query?: Query): string {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined && v !== "") params.set(k, String(v));
  const s = params.toString();
  return s ? `?${s}` : "";
}

/** The URL a link, an image or an iframe opens for an API path. */
export function apiHref(path: string): string {
  return STATIC ? (staticUrl(path, BASE) ?? "#") : `/api${path}`;
}

async function send<T>(method: string, path: string, body?: Body, query?: Query, as: "json" | "text" = "json"): Promise<T> {
  if (STATIC && method !== "GET") throw new ApiError(405, { detail: WRITE_DISABLED });
  const init: RequestInit = { method };
  if (body && "json" in body) init.body = JSON.stringify(body.json);
  if (body && "form" in body) init.body = body.form;
  if (body && "text" in body) init.body = body.text;
  if (body && !("form" in body)) init.headers = { "Content-Type": "json" in body ? "application/json" : "text/plain" };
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

export const api = {
  health: () => get<Health>("/health"),

  orders: async (query: OrderQuery) =>
    STATIC ? filterOrders(await get<OrderList>("/orders"), query) : get<OrderList>("/orders", { ...query }),
  order: (orderId: string) => get<OrderDetail>(`/orders/${id(orderId)}`),
  uploadMail: (file: File) => send<MailCreated>("POST", "/mails", form({ file })),
  pasteMail: (text: string) => send<MailCreated>("POST", "/mails", { json: { text } }),
  saveDraft: (orderId: string, values: Values) =>
    send<OrderDetail>("PATCH", `/orders/${id(orderId)}/draft`, { json: { values } }),
  approve: (orderId: string, values: Values) =>
    send<ApproveResult>("POST", `/orders/${id(orderId)}/approve`, { json: { values } }),
  rerun: (orderId: string, note: string) => send<unknown>("POST", `/orders/${id(orderId)}/rerun`, { json: { note } }),
  readAnyway: (orderId: string) => send<unknown>("POST", `/orders/${id(orderId)}/read-anyway`),
  outputHref: (orderId: string, name: string) => apiHref(`/orders/${id(orderId)}/outputs/${id(name)}`),
  attachmentHref: (mailId: string, a: MailAttachment) => {
    const href = apiHref(`/mails/${id(mailId)}/attachments/${a.n}`);
    // Recorded attachments keep their extension, so a static host serves a PDF as a PDF.
    return STATIC ? href + (/\.\w+$/.exec(a.filename)?.[0] ?? "") : href;
  },

  profile: () => get<Profile>("/profile"),
  saveProfile: (profile: Profile) => send<Profile>("PUT", "/profile", { json: profile }),
  profileYamlHref: () => apiHref("/profile.yaml"),

  tables: () => get<TableInfo[]>("/tables"),
  uploadTable: (name: string, file: File) => send<unknown>("POST", "/tables", form({ file, name })),
  tableRows: async (name: string, q = "", limit = 50) =>
    STATIC
      ? filterRows(await get<Row[]>(`/tables/${id(name)}/rows`), q, limit)
      : get<Row[]>(`/tables/${id(name)}/rows`, { q, limit }),

  connectors: () => get<Connector[]>("/connectors"),
  saveConnectors: (list: Connector[]) => send<Connector[]>("PUT", "/connectors", { json: list }),
  testConnector: (name: string) => send<ConnectorTest>("POST", `/connectors/${id(name)}/test`),

  outputs: () => get<OutputDef[]>("/outputs"),
  saveOutputs: (list: OutputDef[]) => send<OutputDef[]>("PUT", "/outputs", { json: list }),
  // The static demo has no renderer: it shows the file recorded for that order.
  preview: async (req: PreviewRequest): Promise<Preview> =>
    STATIC
      ? { text: await send<string>("GET", `/orders/${id(req.order_id)}/outputs/${id(req.output)}`, undefined, undefined, "text") }
      : send<Preview>("POST", "/outputs/preview", { json: req }),
  template: (name: string) => send<string>("GET", `/templates/${id(name)}`, undefined, undefined, "text"),
  saveTemplate: (name: string, text: string) => send<unknown>("PUT", `/templates/${id(name)}`, { text }),

  settings: () => get<Settings>("/settings"),
  saveSettings: (settings: Settings) => send<Settings>("PUT", "/settings", { json: settings }),
  usage: () => get<UsageSummary>("/usage"),
  results: () => get<Results>("/results"),
};

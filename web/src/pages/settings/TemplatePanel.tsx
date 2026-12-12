import { useEffect, useState } from "react";
import { ApiError, api } from "../../api/client";
import type { OutputDef } from "../../api/types";
import { Button } from "../../components/Button";
import { STATIC } from "../../lib/env";
import { useDebounced, useResource } from "../../lib/hooks";
import { CodeEditor } from "./CodeEditor";

interface Rendered {
  text?: string;
  line?: number;
  message?: string;
}

/** A preview's 422: `{line, message}`, bare or inside `detail`. */
function renderError(e: unknown): Rendered {
  const body = e instanceof ApiError ? (e.body as { detail?: unknown } | null) : null;
  const err = (body && typeof body.detail === "object" ? body.detail : body) as { line?: unknown; message?: unknown } | null;
  return {
    line: typeof err?.line === "number" ? err.line : undefined,
    message: typeof err?.message === "string" ? err.message : (e as Error).message,
  };
}

/** `builtIn` is the file name of the built-in TMS XML template. */
export function TemplatePanel({ output, builtIn }: { output: OutputDef; builtIn: string }) {
  const custom = output.kind === "jinja";
  const [text, setText] = useState("");
  const [saved, setSaved] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [orderId, setOrderId] = useState("");
  const [rendered, setRendered] = useState<Rendered | null>(null);
  const orders = useResource(() => api.orders({ limit: 100 }), []);
  // The static demo previews from recorded files, which only approved orders have.
  const choices = (orders.data?.items ?? []).filter((o) => o.status === "approved" || (o.status === "review" && !STATIC));
  const typed = useDebounced(text, 400);
  const chosen = Number(orderId) || choices[0]?.id || 0;

  useEffect(() => {
    if (!custom || !output.template) return;
    api
      .template(output.template)
      .then((t) => {
        setText(t);
        setSaved(t);
      })
      .catch(() => setStatus("A new template: start from the built-in TMS XML or write your own."));
  }, [custom, output.template]);

  useEffect(() => {
    if (!chosen) return;
    let live = true;
    api
      .preview({ output: output.name, order_id: chosen, template: custom ? typed : undefined })
      .then((r) => live && setRendered({ text: r.text }))
      .catch((e) => live && setRendered(renderError(e)));
    return () => {
      live = false;
    };
  }, [output.name, chosen, custom, typed]);

  const startFromBuiltIn = async () => {
    try {
      setText(await api.template(builtIn));
    } catch (e) {
      setStatus((e as Error).message);
    }
  };
  const save = async () => {
    try {
      await api.saveTemplate(output.template ?? output.name, text);
      setSaved(text);
      setStatus("Template saved.");
    } catch (e) {
      setStatus((e as Error).message);
    }
  };

  return (
    <div className="tpanel">
      <div className="card tpanel__pane">
        <div className="tpanel__bar">
          <h2>{custom ? output.template ?? output.name : `${output.name} is a built-in format`}</h2>
          {custom && (
            <>
              <Button size="sm" onClick={startFromBuiltIn}>
                Start from the built-in TMS XML
              </Button>
              <Button size="sm" variant="primary" write disabled={text === saved} onClick={save}>
                Save template
              </Button>
            </>
          )}
        </div>
        {custom ? (
          <CodeEditor value={text} label={`Template ${output.template ?? output.name}`} errorLine={rendered?.line} onChange={setText} />
        ) : (
          <p className="muted tpanel__hint">To write your own format, add a template output.</p>
        )}
        {status && (
          <p className="muted tpanel__hint" role="status">
            {status}
          </p>
        )}
      </div>
      <div className="card tpanel__pane">
        <div className="tpanel__bar">
          <h2>Preview</h2>
          <select className="select tpanel__order" aria-label="Order to preview" value={chosen} onChange={(e) => setOrderId(e.target.value)}>
            {choices.map((o) => (
              <option key={o.id} value={o.id}>
                {o.order_no ?? o.subject}
              </option>
            ))}
          </select>
        </div>
        {!choices.length ? (
          <p className="muted tpanel__hint">An approved or reviewed order is needed for a preview.</p>
        ) : rendered?.message ? (
          <p className="alert tpanel__error">
            {rendered.line ? `Line ${rendered.line}: ` : ""}
            {rendered.message}
          </p>
        ) : (
          <pre className="tpanel__out">{rendered?.text}</pre>
        )}
      </div>
    </div>
  );
}

import { useState } from "react";
import { api } from "../../api/client";
import type { OutputDef } from "../../api/types";
import { Button } from "../../components/Button";
import { Switch } from "../../components/Switch";
import { cx } from "../../lib/cx";
import { SaveButton, Section, SectionLoading } from "./Section";
import { TemplatePanel } from "./TemplatePanel";
import { useDraft } from "./useDraft";

const KIND: Record<OutputDef["kind"], string> = { json: "JSON", csv: "CSV", tms_xml: "TMS XML", iftmin: "EDIFACT IFTMIN", jinja: "Template" };

const freeName = (list: OutputDef[]) => {
  let n = 1;
  while (list.some((o) => o.name === `template-${n}`)) n += 1;
  return `template-${n}`;
};

export function OutputsSection() {
  const draft = useDraft(api.outputs, api.saveOutputs);
  const [selected, setSelected] = useState<string | null>(null);
  const list = draft.draft;
  if (!list) return <SectionLoading error={draft.loadError} />;

  const current = list.find((o) => o.name === selected) ?? list[0];
  const update = (o: OutputDef, next: OutputDef) => draft.change(list.map((x) => (x === o ? next : x)));
  const add = () => {
    const name = freeName(list);
    draft.change([...list, { name, kind: "jinja", template: `${name}.xml.j2`, filename: "{order_no}.xml", enabled: false }]);
    setSelected(name);
  };

  return (
    <Section title="Outputs" actions={<SaveButton draft={draft} label="Save outputs" />}>
      {draft.error && <p className="alert sect__alert">{draft.error.message}</p>}
      <div className="card sect__scroll">
        <table className="grid outs">
          <thead>
            <tr>
              <th>On</th>
              <th>Output</th>
              <th>Format</th>
              <th>File name</th>
              <th>Template</th>
            </tr>
          </thead>
          <tbody>
            {list.map((o) => (
              <tr key={o.name} className={cx(o === current && "outs__current")} onClick={() => setSelected(o.name)}>
                <td>
                  <Switch checked={o.enabled !== false} label={`${o.name} on`} hideLabel onChange={(enabled) => update(o, { ...o, enabled })} />
                </td>
                <td>
                  <button type="button" className="link outs__name" onClick={() => setSelected(o.name)}>
                    {o.name}
                  </button>
                </td>
                <td>{KIND[o.kind]}</td>
                <td>
                  <input
                    className="input input--code"
                    aria-label={`File name of ${o.name}`}
                    value={o.filename ?? ""}
                    onChange={(e) => update(o, { ...o, filename: e.target.value })}
                  />
                </td>
                <td>
                  {o.kind === "jinja" && (
                    <input
                      className="input input--code"
                      aria-label={`Template of ${o.name}`}
                      value={o.template ?? ""}
                      onChange={(e) => update(o, { ...o, template: e.target.value })}
                    />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div>
        <Button icon="plus" onClick={add}>
          Add a template output
        </Button>
      </div>
      {current && (
        <TemplatePanel
          key={current.name}
          output={current}
          builtIn={list.find((o) => o.kind === "tms_xml")?.template ?? "tms-order.xml.j2"}
        />
      )}
    </Section>
  );
}

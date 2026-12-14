import { ApiError, api } from "../../api/client";
import type { FieldDef } from "../../api/types";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { forgetProfile } from "../../lib/profile";
import { ColumnGrip, useColumns, type Column } from "./columns";
import { FieldRow } from "./FieldRow";
import { SaveButton, Section, SectionLoading } from "./Section";
import { useDraft } from "./useDraft";

/** A 422 on the profile, split into messages per field row and column, and the rest. */
export function profileErrors(error: Error | null) {
  const rows: Record<number, Record<string, string>> = {};
  const general: string[] = [];
  const issues = error instanceof ApiError ? error.issues : [];
  for (const { loc, msg } of issues) {
    const path = loc.filter((p) => p !== "body");
    const row = Number(path[1]);
    if (path[0] === "fields" && Number.isInteger(row)) rows[row] = { ...rows[row], [String(path[2] ?? "row")]: msg };
    else general.push(path.length ? `${path.join(".")}: ${msg}` : msg);
  }
  if (error && !issues.length) general.push(error.message);
  return { rows, general };
}

const COLUMNS: Column[] = [
  { key: "order", label: "Order", width: 68 },
  { key: "key", label: "Key", width: 180 },
  { key: "label", label: "Label", width: 160 },
  { key: "type", label: "Type", width: 112 },
  { key: "group", label: "Group", width: 100 },
  { key: "required", label: "Mandatory", width: 92 },
  { key: "origin", label: "Comes from", width: 172 },
  { key: "values", label: "Values or table", width: 190 },
  { key: "hint", label: "Hint" },
  { key: "actions", label: "Actions", width: 104 },
];
const FIXED = new Set(["order", "actions"]);

const saveProfile = async (profile: Parameters<typeof api.saveProfile>[0]) => {
  await api.saveProfile(profile);
  forgetProfile();
};

export function FieldsSection() {
  const draft = useDraft(api.profile, saveProfile);
  const cols = useColumns("sub-qperator-field-columns", COLUMNS);
  const profile = draft.draft;
  if (!profile) return <SectionLoading error={draft.loadError} />;

  const fields = profile.fields;
  const directories = profile.tables.filter((t) => t.role === "directory").map((t) => t.name);
  const groups = [...new Set(fields.map((f) => f.group ?? "Order"))];
  const errors = profileErrors(draft.error);
  const setFields = (next: FieldDef[]) => draft.change({ ...profile, fields: next });
  const move = (from: number, step: number) => {
    const next = [...fields];
    next.splice(from + step, 0, ...next.splice(from, 1));
    setFields(next);
    const row = `[data-row="${from + step}"]`;
    requestAnimationFrame(() =>
      (
        document.querySelector<HTMLElement>(`${row} [data-move="${step}"]:not(:disabled)`) ??
        document.querySelector<HTMLElement>(`${row} [data-move]:not(:disabled)`)
      )?.focus(),
    );
  };
  const add = () =>
    setFields([...fields, { key: "", label: "", type: "text", group: groups.at(-1) ?? "Order", required: false, origin: "either", hint: "" }]);

  return (
    <Section
      title="Fields"
      note="The fields are part of the prompt prefix Savant keeps cached. After a change, the next reading pays for the whole desk once."
      actions={
        <>
          <a className="btn" href={api.profileYamlHref()} download="profile.yaml">
            <Icon name="download" />
            Download YAML
          </a>
          <SaveButton draft={draft} />
        </>
      }
    >
      {errors.general.map((m) => (
        <p key={m} className="alert sect__alert">
          {m}
        </p>
      ))}
      <div className="card sect__scroll">
        <table className="ftable" style={{ minWidth: cols.minWidth }}>
          <colgroup>
            {COLUMNS.map((c) => (
              <col key={c.key} style={{ width: cols.width(c) }} />
            ))}
          </colgroup>
          <thead>
            <tr>
              {COLUMNS.map((c) =>
                FIXED.has(c.key) ? (
                  <th key={c.key} aria-label={c.label} />
                ) : (
                  <th key={c.key}>
                    {c.label}
                    {c.width !== undefined && (
                      <ColumnGrip label={c.label} onResize={(px) => cols.resize(c.key, px)} onReset={() => cols.reset(c.key)} />
                    )}
                  </th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {fields.map((f, i) => (
              <FieldRow
                key={i}
                field={f}
                index={i}
                count={fields.length}
                directories={directories}
                errors={errors.rows[i]}
                onChange={(next) => setFields(fields.map((x, j) => (j === i ? next : x)))}
                onMove={(step) => move(i, step)}
                onRemove={() => setFields(fields.filter((_, j) => j !== i))}
              />
            ))}
          </tbody>
        </table>
      </div>
      <div>
        <Button icon="plus" onClick={add}>
          Add field
        </Button>
      </div>
      <datalist id="field-groups">
        {groups.map((g) => (
          <option key={g} value={g} />
        ))}
      </datalist>
    </Section>
  );
}

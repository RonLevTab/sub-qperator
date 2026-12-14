import { api } from "../../api/client";
import type { Chart, Settings, UsageSummary } from "../../api/types";
import { useHealth } from "../../app/health";
import { Switch } from "../../components/Switch";
import { formatInt, seconds, share, usd } from "../../lib/format";
import { useResource } from "../../lib/hooks";
import { BarChart } from "../../components/charts/BarChart";
import { SaveButton, Section, SectionLoading } from "./Section";
import { useDraft } from "./useDraft";

interface ChoiceProps<T extends string> {
  label: string;
  value: T;
  options: [T, string][];
  hint: string;
  onChange: (value: T) => void;
}

function Choice<T extends string>({ label, value, options, hint, onChange }: ChoiceProps<T>) {
  return (
    <fieldset className="mform__row">
      <legend className="mform__label">{label}</legend>
      <div className="segmented">
        {options.map(([v, text]) => (
          <label key={v}>
            <input type="radio" name={label} value={v} checked={value === v} onChange={() => onChange(v)} />
            <span>{text}</span>
          </label>
        ))}
      </div>
      <p className="mform__hint">{hint}</p>
    </fieldset>
  );
}

export function ModelSection() {
  const draft = useDraft(api.settings, api.saveSettings);
  const usage = useResource(api.usage, []);
  const health = useHealth();
  const s = draft.draft;
  if (!s) return <SectionLoading error={draft.loadError} />;
  const set = <K extends keyof Settings>(key: K, value: Settings[K]) => draft.change({ ...s, [key]: value });
  const spent = usage.data?.spent_list_price ?? health?.budget.spent;

  return (
    <Section title="Model" actions={<SaveButton draft={draft} />}>
      {draft.error && <p className="alert sect__alert">{draft.error.message}</p>}
      <div className="card mform">
        <Choice
          label="Effort"
          value={s.effort}
          options={[
            ["low", "Low"],
            ["high", "High"],
            ["max", "Max"],
          ]}
          hint="Higher effort reasons longer over each mail, and costs more output tokens."
          onChange={(v) => set("effort", v)}
        />
        <Choice
          label="Reading"
          value={s.method}
          options={[
            ["keyed_rules", "Keyed search + notices"],
            ["keyed", "Keyed search, 128k"],
            ["pointer", "Whole desk + pointer"],
            ["keyed_pointer", "Whole desk + keyed pointer"],
          ]}
          hint="Notices: Savant reads the whole mailbox once and writes down what mail told the desk; each order is then a small read of the customer's past orders and the notices in force on its day."
          onChange={(v) => set("method", v)}
        />
        <Choice
          label="History format"
          value={s.history_format}
          options={[
            ["csv", "CSV"],
            ["grouped", "Grouped by customer"],
            ["jsonl", "JSON lines"],
          ]}
          hint="How the desk's past orders are written into the prompt."
          onChange={(v) => set("history_format", v)}
        />
        <label className="mform__row">
          <span className="mform__label">Budget cap</span>
          <span className="mform__money">
            $
            <input
              type="number"
              className="input"
              min={0}
              step={1}
              value={s.budget_cap_usd}
              onChange={(e) => set("budget_cap_usd", Number(e.target.value))}
            />
          </span>
          {spent !== undefined && (
            <span className="mform__hint">
              {usd(spent)} spent so far at list price{health?.free ? ", not billed while the API is free" : ""}.
            </span>
          )}
        </label>
        <div className="mform__row">
          <span className="mform__label">Reply on approve</span>
          <Switch checked={s.reply_on_approve} label="Reply to the sender when an order is approved" onChange={(v) => set("reply_on_approve", v)} />
        </div>
        <label className="mform__row">
          <span className="mform__label">Check mailboxes every</span>
          <span className="mform__money">
            <input
              type="number"
              className="input"
              min={5}
              value={s.poll_seconds}
              onChange={(e) => set("poll_seconds", Number(e.target.value))}
            />
            seconds
          </span>
        </label>
      </div>
      {usage.data && <UsageCard usage={usage.data} />}
    </Section>
  );
}

function UsageCard({ usage }: { usage: UsageSummary }) {
  const chart: Chart = {
    id: "cost-by-day",
    kind: "bar",
    title: "Cost per day at list price",
    y_format: "number",
    categories: usage.by_day.map((d) => d.day.slice(5)),
    series: [{ name: "Cost", values: usage.by_day.map((d) => d.cost_usd) }],
  };
  const stats = [
    ["Readings", formatInt(usage.calls)],
    ["Spent at list price", usd(usage.spent_list_price)],
    ["Read from the cache", share(usage.cached_share)],
    ["Mean reading time", seconds(usage.mean_latency_s)],
  ];
  return (
    <div className="card usage">
      <h2>Usage</h2>
      <dl className="usage__stats">
        {stats.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {usage.by_day.length > 0 && (
        <figure className="usage__chart">
          <figcaption className="muted">{chart.title}</figcaption>
          <BarChart chart={chart} value={usd} tick={usd} />
        </figure>
      )}
    </div>
  );
}

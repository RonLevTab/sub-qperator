import { useState } from "react";
import { api } from "../../api/client";
import type { Connector, ConnectorKind, ConnectorTest, SettingValue } from "../../api/types";
import { Button } from "../../components/Button";
import { Icon } from "../../components/Icon";
import { Switch } from "../../components/Switch";
import { cx } from "../../lib/cx";
import { humanize } from "../../lib/format";

const KIND_LABEL: Record<ConnectorKind, string> = {
  webhook: "Forwarding webhook",
  imap: "IMAP mailbox",
  folder: "Folder",
  graph: "Microsoft 365 mailbox",
  gmail: "Gmail mailbox",
  smtp: "SMTP reply",
  outbox: "Outbox folder",
  http: "HTTP webhook",
};

const CHOICES: Record<string, [string, string][]> = {
  provider: [
    ["cloudmailin", "CloudMailin"],
    ["mailgun", "Mailgun"],
    ["sendgrid", "SendGrid"],
    ["postmark", "Postmark"],
    ["raw", "Raw MIME"],
  ],
};

const IMAP_HOSTS: [string, string][] = [
  ["outlook.office365.com", "Microsoft 365"],
  ["imap.gmail.com", "Google Workspace"],
];

/** Where a forwarding service posts mail: the connector's own URL when it has one, else the app's hook for it. */
const webhookUrl = (c: Connector) =>
  typeof c.settings.url === "string" && c.settings.url
    ? c.settings.url
    : `${window.location.origin}${c.hook_path ?? `/api/hooks/${encodeURIComponent(c.name)}`}`;

interface Props {
  connector: Connector;
  unsaved: boolean;
  onChange: (connector: Connector) => void;
}

export function ConnectorCard({ connector: c, unsaved, onChange }: Props) {
  const [test, setTest] = useState<ConnectorTest | null>(null);
  const [testing, setTesting] = useState(false);
  const setSetting = (key: string, value: SettingValue) => onChange({ ...c, settings: { ...c.settings, [key]: value } });
  const runTest = async () => {
    setTesting(true);
    try {
      setTest(await api.testConnector(c.name));
    } catch (e) {
      setTest({ ok: false, detail: (e as Error).message });
    } finally {
      setTesting(false);
    }
  };
  return (
    <article className={cx("card ccard", !c.enabled && "ccard--off")}>
      <header className="ccard__head">
        <div>
          <h3>{KIND_LABEL[c.kind]}</h3>
          <p className="faint">{c.name}</p>
        </div>
        <Switch checked={c.enabled} label={`${c.name} on`} hideLabel onChange={(enabled) => onChange({ ...c, enabled })} />
      </header>
      {c.kind === "webhook" && <CopyUrl url={webhookUrl(c)} />}
      {c.kind === "imap" && (
        <label className="ccard__field">
          Mailbox
          <select
            className="select"
            value={IMAP_HOSTS.some(([host]) => host === c.settings.host) ? String(c.settings.host) : ""}
            onChange={(e) => e.target.value && onChange({ ...c, settings: { ...c.settings, host: e.target.value, port: 993 } })}
          >
            {IMAP_HOSTS.map(([host, label]) => (
              <option key={host} value={host}>
                {label}
              </option>
            ))}
            <option value="">Another host</option>
          </select>
        </label>
      )}
      <div className="ccard__settings">
        {Object.entries(c.settings).map(([key, value]) => (
          <Setting key={key} name={key} value={value} onChange={(v) => setSetting(key, v)} />
        ))}
      </div>
      {Object.keys(c.secret_env).length > 0 && (
        <ul className="ccard__secrets">
          {Object.entries(c.secret_env).map(([key, env]) => (
            <li key={key}>
              {humanize(key)} from <code>{env}</code>
              <span className={c.secrets_set[key] ? "ccard__set" : "ccard__unset"}>{c.secrets_set[key] ? "Set" : "Not set"}</span>
            </li>
          ))}
        </ul>
      )}
      <footer className="ccard__foot">
        <Button size="sm" write disabled={unsaved || testing} title={unsaved ? "Save the changes first" : undefined} onClick={runTest}>
          {testing ? "Testing" : "Test"}
        </Button>
        {test && (
          <p className={test.ok ? "ccard__ok" : "ccard__bad"} role="status">
            <Icon name={test.ok ? "check" : "alert"} size={14} />
            {test.detail}
          </p>
        )}
      </footer>
    </article>
  );
}

function Setting({ name, value, onChange }: { name: string; value: SettingValue; onChange: (v: SettingValue) => void }) {
  if (typeof value === "boolean")
    return (
      <label className="check ccard__check">
        <input type="checkbox" checked={value} onChange={(e) => onChange(e.target.checked)} />
        {humanize(name)}
      </label>
    );
  const choices = CHOICES[name];
  return (
    <label className="ccard__field">
      {humanize(name)}
      {choices ? (
        <select className="select" value={String(value)} onChange={(e) => onChange(e.target.value)}>
          {choices.map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </select>
      ) : (
        <input
          className="input"
          type={typeof value === "number" ? "number" : "text"}
          value={value}
          onChange={(e) => onChange(typeof value === "number" ? Number(e.target.value) : e.target.value)}
        />
      )}
    </label>
  );
}

function CopyUrl({ url }: { url: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(url);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };
  return (
    <div className="copyurl">
      <code>{url}</code>
      <Button size="sm" variant="ghost" icon={copied ? "check" : "copy"} onClick={copy}>
        {copied ? "Copied" : "Copy"}
      </Button>
    </div>
  );
}

import { api } from "../../api/client";
import type { Connector, ConnectorKind } from "../../api/types";
import { ConnectorCard } from "./ConnectorCard";
import { SaveButton, Section, SectionLoading } from "./Section";
import { useDraft } from "./useDraft";

const INBOUND: ConnectorKind[] = ["webhook", "imap", "folder", "graph", "gmail"];

export function ConnectorsSection() {
  const draft = useDraft(api.connectors, api.saveConnectors);
  const list = draft.draft;
  if (!list) return <SectionLoading error={draft.loadError} />;

  const card = (c: Connector) => (
    <ConnectorCard
      key={c.name}
      connector={c}
      unsaved={draft.dirty}
      onChange={(next) => draft.change(list.map((x) => (x === c ? next : x)))}
    />
  );
  const inbound = list.filter((c) => INBOUND.includes(c.kind));
  const outbound = list.filter((c) => !INBOUND.includes(c.kind));

  return (
    <Section
      title="Connectors"
      note="Secrets are never stored here: each is read from the environment variable its card names."
      actions={<SaveButton draft={draft} />}
    >
      {draft.error && <p className="alert sect__alert">{draft.error.message}</p>}
      <h2 className="sect__sub">Mail in</h2>
      <div className="cgrid">{inbound.map(card)}</div>
      <h2 className="sect__sub">Orders out</h2>
      <div className="cgrid">{outbound.map(card)}</div>
    </Section>
  );
}

import { Navigate, useParams } from "react-router-dom";
import { TabLink } from "../../components/Tabs";
import { STATIC } from "../../lib/env";
import { ConnectorsSection } from "./ConnectorsSection";
import { DataSection } from "./DataSection";
import { FieldsSection } from "./FieldsSection";
import { ModelSection } from "./ModelSection";
import { OutputsSection } from "./OutputsSection";
import "./settings.css";

const SECTIONS = [
  { id: "fields", label: "Fields", icon: "list", Page: FieldsSection },
  { id: "data", label: "Data", icon: "database", Page: DataSection },
  { id: "connectors", label: "Connectors", icon: "plug", Page: ConnectorsSection },
  { id: "outputs", label: "Outputs", icon: "outputs", Page: OutputsSection },
  { id: "model", label: "Model", icon: "cpu", Page: ModelSection },
] as const;

export function SettingsPage() {
  const { section } = useParams();
  const current = SECTIONS.find((s) => s.id === section);
  if (!current) return <Navigate to="/settings/fields" replace />;
  return (
    <div className="page">
      <div className="card settings">
        <nav className="strip" aria-label="Settings">
          <div className="ctabs">
            {SECTIONS.map((s) => (
              <TabLink key={s.id} to={`/settings/${s.id}`} icon={s.icon}>
                {s.label}
              </TabLink>
            ))}
          </div>
        </nav>
        {STATIC && (
          <p className="settings__sample">
            The sample desk's settings, read-only. Run Qperator with your own key (see the README) to add your tables
            under Data, connect your mailbox under Connectors, and send orders out as files or to a webhook.
          </p>
        )}
        <div className="settings__body">
          <current.Page key={current.id} />
        </div>
      </div>
    </div>
  );
}

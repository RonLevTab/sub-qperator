import { Navigate, useParams } from "react-router-dom";
import { TabLink } from "../../components/Tabs";
import { STATIC } from "../../lib/env";
import { ConnectorsSection } from "./ConnectorsSection";
import { DataSection } from "./DataSection";
import { FieldsSection } from "./FieldsSection";
import { ModelSection } from "./ModelSection";
import { OutputsSection } from "./OutputsSection";
import "./settings.css";

/** What the outputs look like and which model reads: set once, so they sit together under Advanced. */
function AdvancedSection() {
  return (
    <>
      <OutputsSection />
      <ModelSection />
    </>
  );
}

const SECTIONS = [
  { id: "fields", label: "Fields", icon: "list", Page: FieldsSection },
  { id: "data", label: "Data", icon: "database", Page: DataSection },
  { id: "connectors", label: "Connectors", icon: "plug", Page: ConnectorsSection },
  { id: "advanced", label: "Advanced", icon: "gear", Page: AdvancedSection },
] as const;

/** Addresses from before Advanced existed still open the right place. */
const MOVED: Record<string, string> = { outputs: "advanced", model: "advanced" };

export function SettingsPage() {
  const { section } = useParams();
  const current = SECTIONS.find((s) => s.id === section);
  if (!current) return <Navigate to={`/settings/${MOVED[section ?? ""] ?? "fields"}`} replace />;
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
            The sample desk's settings, read-only. Run SUB-Qperator with your own key (see the README) to add your tables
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

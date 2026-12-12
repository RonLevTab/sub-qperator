import { NavLink, Navigate, useParams } from "react-router-dom";
import { ConnectorsSection } from "./ConnectorsSection";
import { DataSection } from "./DataSection";
import { FieldsSection } from "./FieldsSection";
import { ModelSection } from "./ModelSection";
import { OutputsSection } from "./OutputsSection";
import "./settings.css";

const SECTIONS = [
  { id: "fields", label: "Fields", Page: FieldsSection },
  { id: "data", label: "Data", Page: DataSection },
  { id: "connectors", label: "Connectors", Page: ConnectorsSection },
  { id: "outputs", label: "Outputs", Page: OutputsSection },
  { id: "model", label: "Model", Page: ModelSection },
];

export function SettingsPage() {
  const { section } = useParams();
  const current = SECTIONS.find((s) => s.id === section);
  if (!current) return <Navigate to="/settings/fields" replace />;
  return (
    <div className="settings">
      <nav className="settings__nav" aria-label="Settings">
        {SECTIONS.map((s) => (
          <NavLink key={s.id} to={`/settings/${s.id}`}>
            {s.label}
          </NavLink>
        ))}
      </nav>
      <div className="settings__body">
        <current.Page key={current.id} />
      </div>
    </div>
  );
}

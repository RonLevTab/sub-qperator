import "./switch.css";

interface Props {
  checked: boolean;
  label: string;
  hideLabel?: boolean;
  onChange: (checked: boolean) => void;
}

export function Switch({ checked, label, hideLabel, onChange }: Props) {
  return (
    <label className="switch">
      <input type="checkbox" role="switch" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span className="switch__track" aria-hidden="true" />
      <span className={hideLabel ? "sr-only" : undefined}>{label}</span>
    </label>
  );
}

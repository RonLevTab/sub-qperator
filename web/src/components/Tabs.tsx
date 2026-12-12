import type { KeyboardEvent, ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { cx } from "../lib/cx";
import { Icon, type IconName } from "./Icon";
import "./tabs.css";

export interface Tab<T extends string> {
  id: T;
  label: string;
  icon?: IconName;
  count?: number;
}

interface Props<T extends string> {
  tabs: Tab<T>[];
  active: T;
  label: string;
  onChange: (id: T) => void;
}

/** Tabs that switch a panel in place; put them in a `.strip` above the panel. */
export function Tabs<T extends string>({ tabs, active, label, onChange }: Props<T>) {
  const move = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const at = tabs.findIndex((t) => t.id === active);
    const next = tabs[(at + step + tabs.length) % tabs.length];
    onChange(next.id);
    e.currentTarget.querySelector<HTMLElement>(`[data-tab="${next.id}"]`)?.focus();
  };
  return (
    <div className="ctabs" role="tablist" aria-label={label} onKeyDown={move}>
      {tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          data-tab={t.id}
          aria-selected={t.id === active}
          tabIndex={t.id === active ? 0 : -1}
          className={cx("ctab", t.id === active && "ctab--on")}
          onClick={() => onChange(t.id)}
        >
          {t.icon && <Icon name={t.icon} size={15} />}
          {t.label}
          {t.count !== undefined && <span className="ctab__count">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}

interface LinkProps {
  to: string;
  icon?: IconName;
  end?: boolean;
  active?: boolean;
  children: ReactNode;
}

/** A tab that is a page of its own. */
export function TabLink({ to, icon, end, active, children }: LinkProps) {
  return (
    <NavLink to={to} end={end} className={({ isActive }) => cx("ctab", (isActive || active) && "ctab--on")}>
      {icon && <Icon name={icon} size={15} />}
      {children}
    </NavLink>
  );
}

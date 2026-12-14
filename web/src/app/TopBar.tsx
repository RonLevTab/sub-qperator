import { useMatch } from "react-router-dom";
import { TabLink } from "../components/Tabs";
import { compact, formatInt, usd } from "../lib/format";
import { useHealth, useOffline } from "./health";
import { ThemeToggle } from "./ThemeToggle";

const MODE = { live: "Live", replay: "Replay", none: "No model" } as const;

export function TopBar() {
  const reviewing = useMatch("/orders/*");
  return (
    <header className="topbar strip">
      <span className="topbar__brand">Qperator</span>
      <nav className="ctabs" aria-label="Main">
        <TabLink to="/analytics" icon="pulse">
          Analytics
        </TabLink>
        <TabLink to="/" end icon="inbox" active={Boolean(reviewing)}>
          Orders
        </TabLink>
        <TabLink to="/notices" icon="list">
          Notices
        </TabLink>
        <TabLink to="/changes" icon="clock">
          What changed
        </TabLink>
        <TabLink to="/settings" icon="gear">
          Settings
        </TabLink>
        <TabLink to="/results" icon="chart">
          Results
        </TabLink>
      </nav>
      <div className="topbar__end">
        <HealthBadge />
        <ThemeToggle />
      </div>
    </header>
  );
}

function HealthBadge() {
  const h = useHealth();
  const offline = useOffline();
  if (!h)
    return (
      <span className="health health--none">
        {offline && (
          <>
            <span className="health__dot" aria-hidden="true" />
            Server not reachable
          </>
        )}
      </span>
    );
  const title = [
    `${h.model}, ${MODE[h.llm].toLowerCase()}.`,
    `The desk: ${formatInt(h.desk.rows)} past orders, about ${compact(h.desk.est_tokens)} tokens.`,
    `Spent ${usd(h.budget.spent)} of ${usd(h.budget.cap)} at list price${h.free ? ", not billed while the API is free" : ""}.`,
  ].join("\n");
  return (
    <span className={`health health--${h.llm}`} title={title}>
      <span className="health__dot" aria-hidden="true" />
      {MODE[h.llm]}
      <span className="health__model">{h.model}</span>
      <span className="health__budget">
        {usd(h.budget.spent)} of {usd(h.budget.cap)}
      </span>
    </span>
  );
}

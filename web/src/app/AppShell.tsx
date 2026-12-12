import { Outlet } from "react-router-dom";
import { STATIC } from "../lib/env";
import { HealthProvider } from "./health";
import { TopBar } from "./TopBar";
import "./app.css";

export function AppShell() {
  return (
    <HealthProvider>
      <div className="app">
        {STATIC && <p className="app__banner">Static demo: recorded Savant readings; run it yourself with Docker</p>}
        <TopBar />
        <main className="app__main">
          <Outlet />
        </main>
      </div>
    </HealthProvider>
  );
}

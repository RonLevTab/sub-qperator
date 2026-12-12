import { createContext, useContext, type ReactNode } from "react";
import { api } from "../api/client";
import type { Health } from "../api/types";
import { useInterval, useResource } from "../lib/hooks";

const HealthContext = createContext<{ health?: Health; offline: boolean }>({ offline: false });

export function HealthProvider({ children }: { children: ReactNode }) {
  const health = useResource(api.health, []);
  useInterval(health.reload, 30_000);
  return <HealthContext.Provider value={{ health: health.data, offline: Boolean(health.error) }}>{children}</HealthContext.Provider>;
}

export const useHealth = () => useContext(HealthContext).health;
export const useOffline = () => useContext(HealthContext).offline;

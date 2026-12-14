import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Navigate, RouterProvider, createBrowserRouter, createHashRouter, type RouteObject } from "react-router-dom";
import { AppShell } from "./app/AppShell";
import { STATIC } from "./lib/env";
import { ChangesPage } from "./pages/changes/ChangesPage";
import { RulesPage } from "./pages/rules/RulesPage";
import { OrdersPage } from "./pages/orders/OrdersPage";
import { ResultsPage } from "./pages/results/ResultsPage";
import { ReviewPage } from "./pages/review/ReviewPage";
import { TypedOrderPage } from "./pages/review/TypedOrderPage";
import { SettingsPage } from "./pages/settings/SettingsPage";
import "@fontsource/barlow/400.css";
import "@fontsource/barlow/500.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow-condensed/500.css";
import "@fontsource/barlow-condensed/600.css";
import "@fontsource/barlow-condensed/700.css";
import "@fontsource/jetbrains-mono/400.css";
import "@fontsource/jetbrains-mono/500.css";
import "@fontsource/jetbrains-mono/600.css";
import "./styles/tokens.css";
import "./styles/base.css";

const routes: RouteObject[] = [
  {
    element: <AppShell />,
    children: [
      { index: true, element: <OrdersPage /> },
      { path: "orders/new", element: <TypedOrderPage /> },
      { path: "orders/:id", element: <ReviewPage /> },
      { path: "settings", element: <Navigate to="/settings/fields" replace /> },
      { path: "settings/:section", element: <SettingsPage /> },
      { path: "changes", element: <ChangesPage /> },
      { path: "notices", element: <RulesPage /> },
      { path: "results", element: <ResultsPage /> },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
];

// The static demo runs on any file host, so it routes by hash.
const router = (STATIC ? createHashRouter : createBrowserRouter)(routes);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);

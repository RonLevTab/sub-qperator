import { useEffect, useState } from "react";
import { Button } from "../components/Button";

type Theme = "light" | "dark";
const KEY = "sub-qperator-theme";

export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem(KEY) === "dark" ? "dark" : "light"));
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem(KEY, theme);
  }, [theme]);
  const next = theme === "light" ? "dark" : "light";
  return (
    <Button
      variant="ghost"
      icon={theme === "light" ? "moon" : "sun"}
      aria-label={`Switch to the ${next} theme`}
      title={`Switch to the ${next} theme`}
      onClick={() => setTheme(next)}
    />
  );
}

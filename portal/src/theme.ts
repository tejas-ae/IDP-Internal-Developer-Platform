import { useEffect, useState } from "react";

const key = "idp.portal.theme";
/** Dark or light, for all pages together. */
export function useTheme() {
  const [theme, setTheme] = useState(() => localStorage.getItem(key) || "dark");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem(key, theme);
  }, [theme]);
  return [
    theme,
    () => setTheme((now) => (now === "dark" ? "light" : "dark")),
  ] as const;
}

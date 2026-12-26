import { useLayoutEffect, useState } from "react";
import { smoothly } from "./motion";

const key = "idp.theme";
/** Paper or black, for all pages together. index.html reads the same key before anything is drawn. */
export function useTheme() {
  const [theme, setTheme] = useState(
    () => localStorage.getItem(key) || "light",
  );
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem(key, theme);
  }, [theme]);
  return [
    theme,
    () =>
      smoothly("theme", () =>
        setTheme((now) => (now === "dark" ? "light" : "dark")),
      ),
  ] as const;
}

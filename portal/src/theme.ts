import { useLayoutEffect, useState } from "react";
import { smoothly } from "./motion";

/** Only what somebody has chosen is kept. index.html reads the same key before anything is drawn. */
export const key = "idp.chosen-theme";
/** White with navy, or black for whoever prefers it, for all pages together. */
export function useTheme() {
  const [theme, setTheme] = useState(
    () => localStorage.getItem(key) || "light",
  );
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    // On a phone, the browser around the page takes the same color.
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", theme === "dark" ? "#000000" : "#004474");
  }, [theme]);
  return [
    theme,
    () => {
      const next = theme === "dark" ? "light" : "dark";
      localStorage.setItem(key, next);
      smoothly("theme", () => setTheme(next));
    },
  ] as const;
}

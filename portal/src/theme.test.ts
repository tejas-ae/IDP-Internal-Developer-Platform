import { expect, it } from "vitest";
import page from "../index.html?raw";
import { key } from "./theme";

it("is light until somebody chooses black, from the first picture on", () => {
  // The page decides before the program is there. Both have to read the same place in the same way.
  expect(page).toContain(`localStorage.getItem("${key}") || "light"`);
  expect(page).toMatch(/html \{\s*background: #fff;/);
});

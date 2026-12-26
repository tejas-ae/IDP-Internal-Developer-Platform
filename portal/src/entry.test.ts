import { describe, expect, it } from "vitest";
import { portalAddress } from "./entry";

describe("which page an address opens", () => {
  const at = (pathname: string, search = "", hash = "") =>
    portalAddress({ pathname, search, hash });
  const link = "#workspace=local&mode=demo&page=Services";
  it("shows the home page at the root and for its own sections", () => {
    expect(at("/")).toBeNull();
    expect(at("/", "", "#")).toBeNull();
    expect(at("/", "", "#how-it-works")).toBeNull();
    expect(at("/", "?utm=1")).toBeNull();
  });
  it("keeps the portal under its own path", () => {
    expect(at("/app/")).toBe("/app/");
    expect(at("/app/", "", link)).toBe("/app/" + link);
  });
  it("sends older links and the answer of the sign-in page to the portal", () => {
    expect(at("/", "", link)).toBe("/app/" + link);
    expect(at("/", "", "#nonsense")).toBe("/app/#nonsense");
    expect(at("/", "?state=a&code=b")).toBe("/app/?state=a&code=b");
    expect(at("/", "?state=a&error=denied")).toBe("/app/?state=a&error=denied");
  });
});

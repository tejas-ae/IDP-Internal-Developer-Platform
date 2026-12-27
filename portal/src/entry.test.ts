import { describe, expect, it } from "vitest";
import { anotherDoor, entrance } from "./entry";

const at = (pathname: string, search = "", hash = "") =>
  entrance({ pathname, search, hash }).address;
const page = (pathname: string, search = "", hash = "") =>
  entrance({ pathname, search, hash }).page;
const demo = "#workspace=local&mode=demo&page=Services";
const live = "#workspace=local&mode=live&page=Services";

describe("which page an address opens", () => {
  it("shows the home page at the root and for every place on it", () => {
    for (const hash of ["", "#", "#how-it-works", "#nonsense"])
      expect(page("/", "", hash)).toBe("home");
    expect(page("/", "?utm=1")).toBe("home");
    expect(at("/", "?utm=1", "#recovery")).toBe("/?utm=1#recovery");
  });
  it.each([
    ["/demo/", "demo"],
    ["/login/", "login"],
    ["/app/", "app"],
  ])("gives every entrance its own address: %s", (path, name) => {
    expect(page(path)).toBe(name);
    expect(at(path)).toBe(path);
    // Somebody types it without the last slash.
    expect(page(path.slice(0, -1))).toBe(name);
    expect(at(path.slice(0, -1))).toBe(path);
  });
  it("never opens one of them for a similar name", () => {
    expect(page("/demonstration")).toBe("home");
    expect(page("/application/")).toBe("home");
  });
  it("follows a link into the demo or into the portal, wherever it is opened", () => {
    for (const path of ["/", "/app/", "/demo/"]) {
      expect(at(path, "", demo)).toBe("/demo/" + demo);
      expect(at(path, "", live)).toBe("/app/" + live);
    }
  });
  it("still understands links from before the entrances existed", () => {
    const example = "#service=00000000-0000-4000-8000-000000000001";
    const real = "#service=0d8a0368-82a8-4768-9da7-463d302d134a";
    expect(at("/", "", example)).toBe("/demo/" + example);
    expect(at("/app/", "", example)).toBe("/demo/" + example);
    expect(at("/", "", real)).toBe("/app/" + real);
    // The demo keeps its own services in the address too.
    expect(at("/demo/", "", real)).toBe("/demo/" + real);
  });
  it("lets the portal explain a broken link", () => {
    expect(at("/", "", "#workspace=local&mode=demo&page=Gone")).toBe(
      "/demo/#workspace=local&mode=demo&page=Gone",
    );
    expect(page("/", "", "#workspace=elsewhere")).toBe("app");
  });
  it("hands the answer of the identity server to the portal", () => {
    expect(at("/", "?state=a&code=b")).toBe("/app/?state=a&code=b");
    expect(at("/", "?state=a&error=denied")).toBe("/app/?state=a&error=denied");
  });
});

describe("which links lead to another door", () => {
  const here = { origin: "https://idp.example", pathname: "/" };
  const to = (href: string, pathname = "/") =>
    anotherDoor(href, { ...here, pathname })?.href.slice(here.origin.length);
  it("finds the doors of this site, with everything the link carries", () => {
    expect(to("/demo/")).toBe("/demo/");
    expect(to("/login/")).toBe("/login/");
    expect(to("/#recovery", "/login/")).toBe("/#recovery");
    expect(to("/" + demo, "/demo/")).toBe("/" + demo);
  });
  it("leaves the rest to the browser", () => {
    for (const href of [
      "/#recovery",
      "https://github.com/tejas-ae",
      "https://elsewhere.example/demo/",
      "/app/",
      "/favicon.svg",
      "mailto:somebody@idp.example",
    ])
      expect(to(href)).toBeUndefined();
  });
});

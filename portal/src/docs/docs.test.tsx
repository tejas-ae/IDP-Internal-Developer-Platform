import { existsSync, readdirSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { guides } from "virtual:guides";
import { anotherDoor, entrance } from "../entry";
import styles from "../plan/plan.css?raw";
import { scenes } from "../plan/scenes";
import { repository } from "../repository";
import Docs from "./Docs";
import { idOf, parse, target, Words } from "./markdown";
import { addressOf, groups, pageAt, pages } from "./pages";

const texts: Record<string, string> = {};
beforeAll(async () => {
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
  for (const { file } of pages) texts[file] = (await guides[file]()).default;
});
const root = "https://example.org";

describe("The addresses", () => {
  it("are one for each page, and all of them open", () => {
    expect(new Set(pages.map(addressOf)).size).toBe(pages.length);
    for (const page of pages) {
      const pathname = addressOf(page);
      expect(pageAt(pathname)).toBe(page);
      expect(pageAt(pathname.slice(0, -1))).toBe(page);
      expect(entrance({ pathname, search: "", hash: "#limits" })).toEqual({
        page: "docs",
        address: pathname + "#limits",
      });
    }
  });
  it("lead from one page to the next without a new page in between", () => {
    const here = { origin: root, pathname: "/docs/install/" };
    expect(anotherDoor("/docs/", here)?.pathname).toBe("/docs/");
    expect(anotherDoor("/docs/status/", here)?.pathname).toBe("/docs/status/");
    // A place on the same page is the task of the browser.
    expect(anotherDoor("/docs/install/#2-a-vault", here)).toBeNull();
    expect(anotherDoor(repository, here)).toBeNull();
  });
  it("send somebody with an old or wrong address to the overview", () =>
    expect(
      entrance({ pathname: "/docs/WRITER_PROBES.md", search: "", hash: "" }),
    ).toEqual({ page: "docs", address: "/docs/" }));
});

describe("The words", () => {
  const html = (text: string) => renderToStaticMarkup(<Words text={text} />);
  it("understand what the guides use", () => {
    expect(html("**Bold with `code`** and *more*")).toBe(
      "<strong>Bold with <code>code</code></strong> and <em>more</em>",
    );
    expect(html("[a](https://a.b/) and [`b`](DELETING.md#the-order)")).toBe(
      '<a href="https://a.b/">a</a> and <a href="/docs/deleting/#the-order"><code>b</code></a>',
    );
    expect(html("a < b & c")).toBe("a &lt; b &amp; c");
  });
  it("name the parts of a page as GitHub does", () => {
    expect(idOf("1. Your server")).toBe("1-your-server");
    expect(idOf("What an app has to do")).toBe("what-an-app-has-to-do");
    expect(idOf("Names, `rules` & more")).toBe("names-rules--more");
  });
  it("know the way out of the documentation", () => {
    expect(target("README.md")).toBe("/docs/");
    expect(target("../templates")).toBe(`${repository}/tree/main/templates`);
    expect(target("../SECURITY.md")).toBe(
      `${repository}/blob/main/SECURITY.md`,
    );
  });
});

describe.each(pages)("The page $title", (page) => {
  it("begins with its title and has a drawing with a picture for GitHub", () => {
    const [title, ...blocks] = parse(texts[page.file]);
    expect(title).toMatchObject({
      kind: "heading",
      level: 1,
      text: page.title,
    });
    const pictures = blocks.filter((block) => block.kind === "picture");
    expect(pictures.map(({ file }) => file)).toEqual(
      page.scene ? [`images/plan-${page.scene}.jpg`] : [],
    );
    for (const { file, words } of pictures) {
      expect(existsSync("../docs/" + file), file).toBe(true);
      expect(words.length).toBeGreaterThan(60);
    }
    expect(page.text.length).toBeGreaterThan(20);
    // Whoever wants to read for an hour is in the wrong place here.
    expect(texts[page.file].split(/\s+/).length).toBeLessThan(950);
  });
  it("has only links that lead somewhere", () => {
    const places = (file: string) =>
      parse(texts[file]).flatMap((one) =>
        one.kind === "heading" ? [one.id] : [],
      );
    for (const [, href] of texts[page.file].matchAll(/\]\(([^)\s]+)\)/g)) {
      const [path, part] = href.split("#");
      if (/^https?:/.test(href)) continue;
      if (path.startsWith("../") || path.startsWith("images/"))
        expect(existsSync("../docs/" + path), href).toBe(true);
      else {
        const file = path ? path.replace(/\.md$/, "") : page.file;
        expect(Object.keys(texts), href).toContain(file);
        if (part) expect(places(file), href).toContain(part);
      }
    }
  });
  it("shows everything, and leaves no sign of its source", () => {
    const html = renderToStaticMarkup(
      <Docs page={page} source={texts[page.file]} />,
    );
    expect(html.match(/<h1/g)).toHaveLength(1);
    expect(html).toContain('aria-current="page"');
    expect(html.includes('class="drawing"')).toBe(!!page.scene);
    const words = html.replace(/<(pre|code)[^>]*>.*?<\/\1>/gs, "");
    expect(words).not.toMatch(/\*\*|\]\(|^\||```/m);
    const ids = [...html.matchAll(/ id="([^"]+)"/g)].map(([, id]) => id);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

describe("The overview", () => {
  it("shows its small drawings finished, also to somebody who sees things move", () => {
    // A drawing hides what it has not drawn yet. Nothing ever draws the small ones, so they begin at the end.
    const waits = [...styles.matchAll(/\.plan[.\w]*:not\(\.([\w-]+)\)/g)];
    expect(new Set(waits.map(([, state]) => state))).toEqual(
      new Set(["drawn", "ready"]),
    );
    const page = renderToStaticMarkup(<Docs page={null} />);
    const small = [...page.matchAll(/class="([^"]*\bsketch\b[^"]*)"/g)];
    expect(small).toHaveLength(pages.length);
    for (const [, looks] of small)
      for (const [, state] of waits) expect(looks.split(" ")).toContain(state);
  });
  it("leads to every page, on the site and on GitHub", async () => {
    const html = renderToStaticMarkup(<Docs page={null} />);
    for (const page of pages) {
      expect(html).toContain(`href="${addressOf(page)}"`);
      expect(groups).toContain(page.group);
    }
    const used = pages.flatMap(({ scene }) => scene ?? []);
    expect(used.sort()).toEqual(Object.keys(scenes).sort());
  });
  it("knows every guide that is there", () => {
    const files = readdirSync("../docs").filter((name) => name.endsWith(".md"));
    const known = ["README.md", ...pages.map(({ file }) => file + ".md")];
    // Instructions for the final pictures. They go when the pictures are taken.
    expect(
      files.filter((name) => name !== "PORTAL_WALKTHROUGH.md").sort(),
    ).toEqual(known.sort());
  });
});

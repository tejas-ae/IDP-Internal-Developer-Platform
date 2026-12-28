import { ArrowLeft, ArrowRight } from "lucide-react";
import { useEffect, useMemo } from "react";
import { SiteFooter, SiteHeader } from "../home/Site";
import { SHEET } from "../plan/axo";
import { Picture, Plan } from "../plan/Plan";
import { scenes } from "../plan/scenes";
import { useTheme } from "../theme";
import { Blocks, parse } from "./markdown";
import type { Block } from "./markdown";
import { addressOf, docsPath, groups, overview, pages } from "./pages";
import type { Page } from "./pages";
import "./docs.css";

/** One moment of a drawing, small and without its names. */
function Sketch({ of: [scene, step] }: { of: Page["sketch"] }) {
  return (
    <span className="plan ready drawn sketch" aria-hidden="true">
      <span className="blueprint">
        <svg viewBox={`40 44 ${SHEET.w - 80} ${SHEET.h - 124}`}>
          <Picture scene={scenes[scene]} turn={1} step={step} refusal={null} />
        </svg>
      </span>
    </span>
  );
}

const inGroup = (group: string) => pages.filter((page) => page.group === group);

function Overview() {
  return (
    <main id="start" className="overview">
      <p className="number">{pages.length} pages</p>
      <h1>{overview.title}</h1>
      <p className="lead">
        Every page has a drawing that explains itself, and none takes longer
        than a few minutes.
      </p>
      {groups.map((group) => (
        <section key={group} aria-labelledby={"group-" + group}>
          <h2 id={"group-" + group}>{group}</h2>
          <ul>
            {inGroup(group).map((page) => (
              <li key={page.slug}>
                <a href={addressOf(page)}>
                  <Sketch of={page.sketch} />
                  <b>{pages.indexOf(page) + 1}.0</b>
                  <strong>{page.title}</strong>
                  <span>{page.text}</span>
                </a>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </main>
  );
}

function Article({ page, source }: { page: Page; source: string }) {
  const { lead, rest, parts } = useMemo(() => {
    const [, ...blocks] = parse(source);
    const drawing = blocks.findIndex(({ kind }) => kind === "picture");
    const first = blocks.findIndex(({ kind }) => kind !== "text");
    const cut = drawing >= 0 ? drawing : first;
    return {
      lead: blocks.slice(0, cut),
      rest: blocks.slice(drawing >= 0 ? cut + 1 : cut),
      parts: blocks.filter(
        (block): block is Extract<Block, { kind: "heading" }> =>
          block.kind === "heading" && block.level === 2,
      ),
    };
  }, [source]);
  const at = pages.indexOf(page);
  const [before, after] = [pages[at - 1], pages[at + 1]];
  return (
    <main id="start">
      <p className="number">
        {at + 1}.0 <span>{page.group}</span>
      </p>
      <h1>{page.title}</h1>
      <div className="lead">
        <Blocks blocks={lead} />
      </div>
      {page.scene && <Plan scene={scenes[page.scene]} heading="h2" />}
      <div className="reading">
        <div className="text">
          <Blocks blocks={rest} />
        </div>
        <nav className="parts" aria-label="On this page">
          <p>On this page</p>
          <ul>
            {parts.map(({ id, text }) => (
              <li key={id}>
                <a href={"#" + id}>{text}</a>
              </li>
            ))}
          </ul>
        </nav>
      </div>
      <nav className="turn" aria-label="More pages">
        {before && (
          <a href={addressOf(before)} rel="prev">
            <ArrowLeft size={16} />
            <span>Before</span>
            <strong>{before.title}</strong>
          </a>
        )}
        {after && (
          <a href={addressOf(after)} rel="next">
            <span>Next</span>
            <strong>{after.title}</strong>
            <ArrowRight size={16} />
          </a>
        )}
      </nav>
    </main>
  );
}

function Index({ page }: { page: Page | null }) {
  return (
    <>
      <a href={docsPath} aria-current={page ? undefined : "page"}>
        All pages
      </a>
      {groups.map((group) => (
        <div key={group}>
          <p>{group}</p>
          <ul>
            {inGroup(group).map((one) => (
              <li key={one.slug}>
                <a
                  href={addressOf(one)}
                  aria-current={one === page ? "page" : undefined}
                >
                  {one.title}
                </a>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </>
  );
}

/** The documentation. Without a page, it is the overview of all of them. */
export default function Docs({
  page,
  source = "",
}: {
  page: Page | null;
  source?: string;
}) {
  const [theme, toggleTheme] = useTheme();
  useEffect(() => {
    // The browser looks for the place in the address before this page exists.
    document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }, []);
  return (
    <div className="home docs">
      <a className="skip" href="#start">
        Skip to content
      </a>
      <SiteHeader page="docs" theme={theme} onTheme={toggleTheme} />
      <div className="wide sheets">
        <nav className="index" aria-label="Documentation">
          <Index page={page} />
        </nav>
        <details className="index-small">
          <summary>{page ? page.title : "All pages"}</summary>
          <nav aria-label="All pages">
            <Index page={page} />
          </nav>
        </details>
        {page ? <Article page={page} source={source} /> : <Overview />}
      </div>
      <SiteFooter />
    </div>
  );
}

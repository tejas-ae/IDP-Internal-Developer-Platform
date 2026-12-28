import { ArrowRight, Moon, Sun } from "lucide-react";
import type { ReactNode } from "react";
import { demoPath, loginPath } from "../entry";
import { docsPath } from "../docs/pages";
import { isPublic, repository } from "../repository";
import { maker } from "../titles";
import "../marks.css";
import "./home.css";

/** What all pages in front of the portal share: the top, the end and the two ways in. */
export function Brand() {
  return (
    <a className="brand" href="/" aria-label="IDP, home page">
      IDP
      <i aria-hidden="true" />
    </a>
  );
}

export function SiteHeader({
  page,
  theme,
  onTheme,
}: {
  page: "home" | "login" | "docs";
  theme: string;
  onTheme: () => void;
}) {
  const home = page === "home" ? "" : "/";
  return (
    <header>
      <div className="wide">
        <Brand />
        <nav aria-label="Home page">
          <a href={home + "#architecture"}>Architecture</a>
          <a href={home + "#how-it-works"}>How it works</a>
          <a href={home + "#agents"}>Coding agents</a>
          <a href={home + "#recovery"}>Recovery</a>
          <a href={home + "#removal"}>Deleting</a>
          <a href={home + "#ownership"}>What you need</a>
          <a
            href={docsPath}
            aria-current={page === "docs" ? "true" : undefined}
          >
            Docs
          </a>
        </nav>
        {/* Where there is no room for the menu, this one way stays. */}
        <a className="docs-door" href={docsPath}>
          Docs
        </a>
        <button
          className="theme"
          aria-label={
            theme === "dark" ? "Switch to light theme" : "Switch to dark theme"
          }
          onClick={onTheme}
        >
          {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
        </button>
        <div className="entrances">
          <a
            className="action quiet"
            href={loginPath}
            aria-current={page === "login" ? "page" : undefined}
          >
            Sign in
          </a>
          <a className="action" href={demoPath}>
            Try the demo
          </a>
        </div>
      </div>
    </header>
  );
}

export function SiteFooter({ children }: { children?: ReactNode }) {
  return (
    <footer>
      <div className="wide">
        <Brand />
        <nav aria-label="More">
          <a href={demoPath}>Demo</a>
          <a href={loginPath}>Sign in</a>
          <a href={docsPath}>Documentation</a>
          <a href={docsPath + "install/"}>Install guide</a>
          <a href={docsPath + "how-it-works/"}>Architecture</a>
          <a href={docsPath + "measured/"}>Evidence</a>
          {isPublic && <a href={repository}>Source</a>}
        </nav>
        <p className="maker">
          Built by <a href={maker.link}>{maker.name}</a>
        </p>
        {children}
      </div>
    </footer>
  );
}

/** Dotted like everything in the portal that is not established: the demo only plays. */
const play = (
  <>
    <circle cx="48" cy="48" r="36" strokeDasharray="0.1 7.54" />
    <path className="solid" d="M41 33l23 15l-23 15Z" />
  </>
);
const lock = (
  <>
    <circle cx="31" cy="48" r="19" />
    <circle className="solid" cx="31" cy="48" r="6" />
    <path d="M50 48h37M74 48v13M87 48v13" />
  </>
);

/** One way in: what it is, what it needs and what happens behind it. */
function Door({
  kind,
  needs,
  title,
  text,
  mark,
  to,
  children,
  main = false,
}: {
  kind: string;
  needs: string;
  title: string;
  text: string;
  mark: ReactNode;
  to: string;
  children: string;
  main?: boolean;
}) {
  return (
    <li className={"door" + (main ? " main" : "")}>
      <svg className="mark" viewBox="9 8 80 80" aria-hidden="true">
        {mark}
      </svg>
      <p className="kind">
        <b>{kind}</b>
        {needs}
      </p>
      <h2>{title}</h2>
      <p>{text}</p>
      <a href={to}>
        {children}
        <ArrowRight size={17} />
      </a>
    </li>
  );
}
export function DemoDoor() {
  return (
    <Door
      main
      kind="Demo"
      needs="No account needed"
      title="Try it yourself"
      text="Create a service, push a new version, delete it. Everything takes as long as it did on AWS, and nothing real is created."
      mark={play}
      to={demoPath}
    >
      Start the demo
    </Door>
  );
}
export function LoginDoor() {
  return (
    <Door
      kind="Team"
      needs="With your account"
      title="Open your platform"
      text="For the team that works with it. Requests are real, and they create resources on AWS."
      mark={lock}
      to={loginPath}
    >
      Sign in
    </Door>
  );
}

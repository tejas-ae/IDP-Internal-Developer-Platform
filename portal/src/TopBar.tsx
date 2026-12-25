import { useEffect, useRef } from "react";
import { Menu, Moon, Pause, Play, Plus, Search, Sun, X } from "lucide-react";

export const pages = [
  "Overview",
  "Services",
  "Requests",
  "Activity",
  "Architecture",
  "Documentation",
] as const;

export function TopBar({
  page,
  open,
  demo,
  workspace,
  connected,
  theme,
  still,
  motionLocked,
  mayCreate,
  onPage,
  onOpen,
  onClose,
  onSearch,
  onTheme,
  onMotion,
  onWorkspace,
  onNew,
}: {
  page: string;
  open: boolean;
  demo: boolean;
  workspace: string;
  connected: boolean;
  theme: string;
  still: boolean;
  /** The system asks for reduced motion, so there is nothing to switch. */
  motionLocked: boolean;
  mayCreate: boolean;
  onPage: (page: string) => void;
  onOpen: () => void;
  onClose: () => void;
  onSearch: () => void;
  onTheme: () => void;
  onMotion: () => void;
  onWorkspace: () => void;
  onNew: () => void;
}) {
  const nav = useRef<HTMLElement>(null);
  useEffect(() => {
    const place = () => {
      const active = nav.current?.querySelector<HTMLElement>(
        '[aria-current="page"]',
      );
      nav.current?.style.setProperty(
        "--mark-x",
        (active?.offsetLeft ?? 0) + "px",
      );
      nav.current?.style.setProperty(
        "--mark-w",
        (active?.offsetWidth ?? 0) + "px",
      );
    };
    place();
    document.fonts?.ready.then(place).catch(() => {});
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [page, open]);
  return (
    <header className="topbar">
      <a
        className="brand"
        href="#"
        aria-label="IDP, go to the overview"
        onClick={(e) => {
          e.preventDefault();
          onPage("Overview");
        }}
      >
        IDP
        <i
          className={demo ? "demo" : connected ? "live" : "off"}
          aria-hidden="true"
        />
      </a>
      <nav
        id="workspace-navigation"
        ref={nav}
        className={"navigation" + (open ? " open" : "")}
        aria-label="Main navigation"
        onKeyDown={(event) => {
          if (event.key === "Escape" && open) {
            event.preventDefault();
            event.stopPropagation();
            onClose();
          }
        }}
      >
        <button
          type="button"
          className="icon-btn mobile-navigation-close"
          aria-label="Close navigation"
          onClick={onClose}
        >
          <X size={22} strokeWidth={1.6} />
        </button>
        {pages.map((label) => (
          <button
            key={label}
            className="navigation-item"
            aria-current={page === label ? "page" : undefined}
            onClick={() => onPage(label)}
          >
            {label === "Documentation" ? "Docs" : label}
          </button>
        ))}
      </nav>
      <div className="top-actions">
        <button
          className="icon-btn"
          aria-label="Search workspace"
          aria-keyshortcuts="Meta+K Control+K"
          title="Search (⌘K)"
          onClick={onSearch}
        >
          <Search size={19} strokeWidth={1.6} />
        </button>
        {!motionLocked && (
          <button
            className="icon-btn motion-toggle"
            aria-label={still ? "Play motion" : "Pause motion"}
            title={still ? "Play motion" : "Pause motion"}
            onClick={onMotion}
          >
            {still ? (
              <Play size={18} strokeWidth={1.6} />
            ) : (
              <Pause size={18} strokeWidth={1.6} />
            )}
          </button>
        )}
        <button
          className="icon-btn"
          aria-label={
            theme === "dark" ? "Switch to light theme" : "Switch to dark theme"
          }
          title={theme === "dark" ? "Light theme" : "Dark theme"}
          onClick={onTheme}
        >
          {theme === "dark" ? (
            <Sun size={19} strokeWidth={1.6} />
          ) : (
            <Moon size={19} strokeWidth={1.6} />
          )}
        </button>
        <button className="workspace-pill" onClick={onWorkspace}>
          {workspace}
        </button>
        <button
          className="primary top-new"
          aria-label="New service"
          onClick={onNew}
          disabled={!mayCreate}
        >
          <Plus size={17} strokeWidth={2} />
          <span>New service</span>
        </button>
        <button
          className="icon-btn mobile-menu"
          onClick={() => (open ? onClose() : onOpen())}
          aria-label="Toggle navigation"
          aria-expanded={open}
          aria-controls="workspace-navigation"
        >
          <Menu size={22} strokeWidth={1.6} />
        </button>
      </div>
    </header>
  );
}

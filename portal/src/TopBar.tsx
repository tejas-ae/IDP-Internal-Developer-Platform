import {
  CircleUserRound,
  Menu,
  Moon,
  Plus,
  Search,
  Sun,
  X,
} from "lucide-react";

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
  account,
  theme,
  mayCreate,
  docs,
  onPage,
  onOpen,
  onClose,
  onSearch,
  onTheme,
  onAccount,
  onNew,
}: {
  page: string;
  open: boolean;
  demo: boolean;
  /** Who is signed in. The demo knows nobody. */
  account: string | null;
  theme: string;
  mayCreate: boolean;
  /** Whether there is a page with the guides. */
  docs: boolean;
  onPage: (page: string) => void;
  onOpen: () => void;
  onClose: () => void;
  onSearch: () => void;
  onTheme: () => void;
  onAccount: () => void;
  onNew: () => void;
}) {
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
        <i className={demo ? "demo" : "live"} aria-hidden="true" />
      </a>
      <nav
        id="workspace-navigation"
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
        <a className="navigation-item" href="/">
          Home page
        </a>
        {pages
          .filter((label) => docs || label !== "Documentation")
          .map((label) => (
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
        {account && (
          <button
            className="account-pill"
            aria-label={`Your account: ${account}`}
            onClick={onAccount}
          >
            <CircleUserRound size={18} strokeWidth={1.7} />
            <span>{account}</span>
          </button>
        )}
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

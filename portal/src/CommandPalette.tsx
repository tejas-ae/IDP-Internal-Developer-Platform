import { useEffect, useId, useRef, useState } from "react";
import { ArrowRight, Search } from "lucide-react";
import { matchingCommands, moveCommand } from "./navigationModel";
import type { NavigationCommand } from "./navigationModel";

export function CommandPalette({
  commands,
  onSelect,
}: {
  commands: NavigationCommand[];
  onSelect: (command: NavigationCommand) => void;
}) {
  const [query, setQuery] = useState(""),
    [index, setIndex] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const frame = requestAnimationFrame(() => input.current?.focus());
    return () => cancelAnimationFrame(frame);
  }, []);
  const id = useId(),
    matches = matchingCommands(commands, query),
    visible = matches.slice(0, 50),
    active = Math.min(index, Math.max(0, visible.length - 1));
  useEffect(() => {
    document
      .getElementById(`${id}-${active}`)
      ?.scrollIntoView({ block: "nearest" });
  }, [id, active, query]);
  return (
    <>
      <label className="input-search command-input">
        <Search size={18} />
        <input
          ref={input}
          autoFocus
          role="combobox"
          aria-label="Search workspace"
          aria-autocomplete="list"
          aria-expanded="true"
          aria-controls={id}
          aria-activedescendant={visible.length ? `${id}-${active}` : undefined}
          placeholder="Search loaded pages, services or requests…"
          maxLength={120}
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setIndex(0);
          }}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return;
            if (["ArrowDown", "ArrowUp"].includes(event.key)) {
              event.preventDefault();
              setIndex(
                moveCommand(
                  active,
                  event.key === "ArrowDown" ? 1 : -1,
                  visible.length,
                ),
              );
            }
            if (event.key === "Enter") {
              event.preventDefault();
              if (visible[active]) onSelect(visible[active]);
            }
          }}
        />
        <kbd>ESC</kbd>
      </label>
      <p className="muted small" role="status">
        {visible.length} of {matches.length} matches · loaded workspace records
        only. ↑/↓ choose · Enter opens · Escape closes.
      </p>
      <div
        className="command-results"
        role="listbox"
        aria-label="Workspace destinations"
        id={id}
      >
        {visible.map((command, i) => (
          <button
            role="option"
            aria-selected={active === i}
            tabIndex={-1}
            id={`${id}-${i}`}
            key={command.id}
            onMouseMove={() => setIndex(i)}
            onClick={() => onSelect(command)}
          >
            <Search size={15} />
            <span>
              <strong>{command.label}</strong>
              <small>
                {command.category} · {command.detail}
              </small>
            </span>
            <ArrowRight size={14} />
          </button>
        ))}
      </div>
      {!visible.length && (
        <p className="empty">
          No matching loaded destinations. Try a service name, request ID,
          generation or page. Nothing is created by search.
        </p>
      )}
    </>
  );
}

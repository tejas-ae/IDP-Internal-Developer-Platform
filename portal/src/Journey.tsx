import { useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { CircleArrowUp, Pause, Play, Trash2, Undo2, X } from "lucide-react";
import { isCancellable } from "./domain";
import type { Operation, Service, Status } from "./domain";
import { currentHealth } from "./health";
import { StepMark } from "./StepMark";
import { Badge, stateLabels } from "./ui";

export type DemoReplay = {
  open: boolean;
  playing: boolean;
  cursor: number;
  /** One title for each place that the slider can take. */
  events: { title: string }[];
  onToggle: () => void;
  onPlay: () => void;
  onSeek: (cursor: number) => void;
};

/** The line to the next step is only drawn through where both ends are on record. */
export function lineBetween(from: Status, to: Status) {
  if (from === "unknown" || to === "unknown") return "open";
  return to === "waiting" ? "ahead" : "done";
}

export function Journey({
  service,
  services,
  operation,
  status,
  sentence,
  titles,
  states,
  visible,
  selected,
  note,
  action,
  notice,
  historical,
  replay,
  copyable,
  onService,
  onStep,
  onCopy,
  onRelease,
  onDelete,
  onReturn,
  onGoBack = null,
  linkCommits = true,
  children,
}: {
  service?: Service;
  services: Service[];
  operation: Operation | null;
  status: { label: string; tone: Status };
  sentence: string;
  titles: string[];
  states: Status[];
  visible: number[];
  selected: number;
  /** What is happening right now, below the sentence. */
  note?: ReactNode;
  /** What somebody can or has to do next. */
  action?: ReactNode;
  notice: ReactNode;
  historical: ReactNode;
  replay: DemoReplay | null;
  /** Null where a link would lead to nothing, because the records exist only in this browser. */
  copyable: boolean | null;
  onService: (service: Service) => void;
  onStep: (step: number) => void;
  onCopy: () => void;
  /** Null when this service cannot be deleted right now. */
  onRelease: (() => void) | null;
  onDelete: (() => void) | null;
  onReturn: () => void;
  /** Null when the earlier version on this page cannot be put online again. */
  onGoBack?: (() => void) | null;
  /** The demo makes its commits up, so only the branch exists on GitHub. */
  linkCommits?: boolean;
  /** The details of the selected step. */
  children: ReactNode;
}) {
  const health = service && currentHealth(service);
  const source = service?.source;
  const commit = linkCommits && source && operation?.requested_source_commit;
  const remove = isCancellable(operation) ? "Cancel" : "Delete";
  const list = useRef<HTMLOListElement>(null);
  // The details come from the side where the new step is.
  const [last, setLast] = useState({ step: selected, from: "0" });
  if (last.step !== selected)
    setLast({ step: selected, from: selected > last.step ? "22px" : "-22px" });
  useEffect(() => {
    // On a narrow screen the steps scroll sideways. Keep the selected one in view without moving the page.
    const row = list.current;
    const step = row?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (!row || !step || row.scrollWidth <= row.clientWidth) return;
    row.scrollTo({
      left:
        (step.parentElement?.offsetLeft ?? 0) -
        (row.clientWidth - step.offsetWidth) / 2,
    });
  }, [selected, visible.length]);
  return (
    <section className="journey" aria-label="Request journey">
      <header className="page-heading">
        <div>
          <h1 tabIndex={-1}>{service?.name ?? "Your developer workspace"}</h1>
          {operation && (
            <p className="facts-line">
              <Badge tone={status.tone}>{status.label}</Badge>
              <span>
                {operation.kind}, generation {operation.generation}
              </span>
              {service && (
                <span>
                  {service.team} / {service.environment}
                </span>
              )}
              {source && (
                <a
                  className="link"
                  href={`https://github.com/${source.repository}/${commit ? "commit" : "tree"}/${commit || source.branch}`}
                  target="_blank"
                  rel="noreferrer"
                >
                  {source.repository} at{" "}
                  {commit ? commit.slice(0, 7) : source.branch}
                </a>
              )}
              {service?.every_push && <span>Every push is released</span>}
              {health && (
                <span className="health-now">
                  <Badge tone={health.tone}>{health.label}</Badge>{" "}
                  {health.detail}
                </span>
              )}
            </p>
          )}
        </div>
        <div className="heading-actions">
          <select
            aria-label="Select service journey"
            value={service?.id ?? ""}
            onChange={(e) => {
              const next = services.find((x) => x.id === e.target.value);
              if (next) onService(next);
            }}
          >
            {!services.length && <option value="">No service selected</option>}
            {services.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          {replay && (
            <button onClick={replay.onToggle} aria-expanded={replay.open}>
              {replay.open ? <X size={16} /> : <Play size={16} />}
              {replay.open ? "Exit replay" : "Watch replay"}
            </button>
          )}
          {copyable !== null && (
            <button className="copy-link" disabled={!copyable} onClick={onCopy}>
              Copy view link
            </button>
          )}
          {onRelease && service && (
            <button
              className="icon-btn release"
              aria-label={`Release ${service.name}`}
              title={`Release ${service.name}`}
              onClick={onRelease}
            >
              <CircleArrowUp size={19} strokeWidth={1.7} />
            </button>
          )}
          {onDelete && service && (
            <button
              className="icon-btn delete"
              aria-label={`${remove} ${service.name}`}
              title={`${remove} ${service.name}`}
              onClick={onDelete}
            >
              <Trash2 size={18} strokeWidth={1.7} />
            </button>
          )}
        </div>
      </header>
      {historical && (
        <div className="history-context">
          <p role="status">
            {historical}{" "}
            <button className="link" onClick={onReturn}>
              Return to current operation
            </button>
          </p>
          {onGoBack && (
            <button onClick={onGoBack}>
              <Undo2 size={16} />
              Go back to this version
            </button>
          )}
        </div>
      )}
      <div className="sheet" style={{ "--from": last.from } as CSSProperties}>
        <div className="now">
          <div>
            <p className="lead">{sentence}</p>
            {note}
          </div>
          {action}
        </div>
        {replay?.open && (
          <div className="replay">
            <button
              className="icon-btn"
              onClick={replay.onPlay}
              aria-label={
                replay.playing ? "Pause demo replay" : "Play demo replay"
              }
            >
              {replay.playing ? <Pause size={18} /> : <Play size={18} />}
            </button>
            <input
              type="range"
              aria-label="Demo replay position"
              aria-valuetext={`Line ${replay.cursor + 1} of ${replay.events.length}, ${replay.events[replay.cursor].title}`}
              min={0}
              max={replay.events.length - 1}
              value={replay.cursor}
              onChange={(e) => replay.onSeek(Number(e.target.value))}
            />
            <span role="status">
              <strong>{replay.events[replay.cursor].title}</strong> Line{" "}
              {replay.cursor + 1} of {replay.events.length}
            </span>
          </div>
        )}
        <ol
          // Another request draws its own line.
          key={operation?.id ?? "none"}
          className="steps"
          ref={list}
          aria-label="Interactive request journey"
          onKeyDown={(event) => {
            const by = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
            const next = visible[visible.indexOf(selected) + (by ?? 0)];
            if (!by || next === undefined) return;
            event.preventDefault();
            onStep(next);
            event.currentTarget
              .querySelectorAll("button")
              [visible.indexOf(next)]?.focus();
          }}
          style={
            {
              "--count": visible.length,
              "--at": visible.indexOf(selected),
            } as CSSProperties
          }
        >
          {visible.map((step, order) => (
            <li
              key={step}
              className={
                order < visible.length - 1
                  ? "line-" +
                    lineBetween(states[step], states[visible[order + 1]]) +
                    (states[visible[order + 1]] === "active" ? " flow" : "")
                  : undefined
              }
              style={{ "--order": order } as CSSProperties}
            >
              <button
                className="step tap"
                aria-pressed={selected === step}
                onClick={() => onStep(step)}
              >
                <StepMark step={step} state={states[step]} />
                <strong>{titles[step]}</strong>
                <Badge tone={states[step]}>{stateLabels[states[step]]}</Badge>
              </button>
            </li>
          ))}
        </ol>
        {children}
      </div>
      {notice}
    </section>
  );
}

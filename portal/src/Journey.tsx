import { useEffect, useRef } from "react";
import type { CSSProperties, ReactNode } from "react";
import { Pause, Play, Rocket, Trash2, X } from "lucide-react";
import type { JourneyEvent, Operation, Service, Status } from "./domain";
import { currentHealth } from "./health";
import { StepMark } from "./StepMark";
import { Badge, stateLabels } from "./ui";

export type DemoReplay = {
  open: boolean;
  playing: boolean;
  cursor: number;
  events: JourneyEvent[];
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
  notice: ReactNode;
  historical: ReactNode;
  replay: DemoReplay | null;
  copyable: boolean;
  onService: (service: Service) => void;
  onStep: (step: number) => void;
  onCopy: () => void;
  /** Null when this service cannot be deleted right now. */
  onRelease: (() => void) | null;
  onDelete: (() => void) | null;
  onReturn: () => void;
  /** The details of the selected step. */
  children: ReactNode;
}) {
  const health = service && currentHealth(service);
  const list = useRef<HTMLOListElement>(null);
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
          <button className="copy-link" disabled={!copyable} onClick={onCopy}>
            Copy view link
          </button>
          {onRelease && service && (
            <button
              className="icon-btn release"
              aria-label={`Release ${service.name}`}
              title={`Release ${service.name}`}
              onClick={onRelease}
            >
              <Rocket size={18} strokeWidth={1.7} />
            </button>
          )}
          {onDelete && service && (
            <button
              className="icon-btn delete"
              aria-label={`Delete ${service.name}`}
              title={`Delete ${service.name}`}
              onClick={onDelete}
            >
              <Trash2 size={18} strokeWidth={1.7} />
            </button>
          )}
        </div>
      </header>
      {historical && (
        <p className="history-context" role="status">
          {historical}{" "}
          <button className="link" onClick={onReturn}>
            Return to current operation
          </button>
        </p>
      )}
      <div className="sheet">
        <p className="lead">{sentence}</p>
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
              aria-valuetext={`Event ${replay.cursor + 1} of ${replay.events.length}, ${replay.events[replay.cursor].title}`}
              min={0}
              max={replay.events.length - 1}
              value={replay.cursor}
              onChange={(e) => replay.onSeek(Number(e.target.value))}
            />
            <span role="status">
              <strong>{replay.events[replay.cursor].title}</strong> Demo event{" "}
              {replay.cursor + 1} of {replay.events.length}
            </span>
          </div>
        )}
        <ol
          className="steps"
          ref={list}
          aria-label="Interactive request journey"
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
                    lineBetween(states[step], states[visible[order + 1]])
                  : undefined
              }
            >
              <button
                className="step"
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

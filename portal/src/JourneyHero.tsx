import { useEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode, RefObject } from "react";
import { Pause, Play, X } from "lucide-react";
import type { JourneyEvent, Operation, Service, Status } from "./domain";
import type { Stage } from "./scene/stage";
import { Badge, stateLabels } from "./ui";

type Step = { title: string; system: string };
export type DemoReplay = {
  open: boolean;
  playing: boolean;
  cursor: number;
  events: JourneyEvent[];
  onToggle: () => void;
  onPlay: () => void;
  onSeek: (cursor: number) => void;
};

/**
 * The first screen. The instruments behind it repeat the rail at the bottom:
 * the rail holds the real controls, and picking an instrument is a shortcut to them.
 */
export function JourneyHero({
  stage,
  service,
  services,
  operation,
  status,
  sentence,
  steps,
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
  onReturn,
  children,
}: {
  stage: RefObject<Stage | null>;
  service?: Service;
  services: Service[];
  operation: Operation | null;
  status: { label: string; tone: Status };
  sentence: string;
  steps: Step[];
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
  onReturn: () => void;
  children: ReactNode;
}) {
  const title = service?.name ?? "Your developer workspace";
  const [hovered, setHovered] = useState<number | null>(null);
  const grab = useRef<{ x: number; moved: number } | null>(null);
  const rail = useRef<HTMLOListElement>(null);
  useEffect(() => {
    // On a phone the rail scrolls sideways. Keep the inspected step in it without moving the page.
    const list = rail.current;
    const step = list?.querySelector<HTMLElement>('[aria-pressed="true"]');
    if (!list || !step || list.scrollWidth <= list.clientWidth) return;
    list.scrollTo({
      left:
        (step.parentElement?.offsetLeft ?? 0) -
        (list.clientWidth - step.offsetWidth) / 2,
      behavior:
        document.documentElement.dataset.motion === "full" ? "smooth" : "auto",
    });
  }, [selected, visible.length]);
  const free = (target: EventTarget) =>
    !(target as Element).closest(
      "button, a, select, input, label, aside, h1, p",
    );
  return (
    <section
      className="hero"
      aria-label="Request journey"
      data-hover={hovered !== null || undefined}
      onPointerDown={(e) => {
        if (e.button === 0 && free(e.target))
          grab.current = { x: e.clientX, moved: 0 };
      }}
      onPointerMove={(e) => {
        if (e.pointerType !== "mouse") return;
        if (grab.current) {
          const by = e.clientX - grab.current.x;
          grab.current = {
            x: e.clientX,
            moved: grab.current.moved + Math.abs(by),
          };
          stage.current?.drag(by);
          return;
        }
        const over = free(e.target)
          ? (stage.current?.pick(e.clientX, e.clientY) ?? null)
          : null;
        if (over !== hovered) setHovered(over);
      }}
      onPointerUp={(e) => {
        const start = grab.current;
        grab.current = null;
        if (!start || start.moved > 6 || !free(e.target)) return;
        const hit = stage.current?.pick(e.clientX, e.clientY) ?? null;
        if (hit !== null && visible.includes(hit)) onStep(hit);
      }}
      onPointerLeave={() => {
        grab.current = null;
        setHovered(null);
      }}
    >
      <div className="hero-copy">
        <h1
          tabIndex={-1}
          style={{ "--letters": title.length } as CSSProperties}
        >
          {title}
        </h1>
        {operation ? (
          <p className="hero-facts">
            <Badge tone={status.tone}>{status.label}</Badge>
            <span>
              {operation.kind}, generation {operation.generation}
            </span>
            {service && (
              <span>
                {service.team} / {service.environment}
              </span>
            )}
          </p>
        ) : null}
        <p className="hero-sentence">{sentence}</p>
        {historical && (
          <p className="history-context" role="status">
            {historical}{" "}
            <button className="link" onClick={onReturn}>
              Return to current operation
            </button>
          </p>
        )}
        <div className="hero-actions">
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
              {replay.open ? (
                <X size={15} strokeWidth={1.8} />
              ) : (
                <Play size={15} strokeWidth={1.8} />
              )}
              {replay.open ? "Exit replay" : "Watch replay"}
            </button>
          )}
          <button className="copy-link" disabled={!copyable} onClick={onCopy}>
            Copy view link
          </button>
        </div>
        {notice}
      </div>
      {children}
      <div className="rail-area">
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
          className="rail"
          ref={rail}
          aria-label="Interactive request journey"
        >
          {visible.map((i) => (
            <li key={i}>
              <button
                className={
                  "step " + states[i] + (hovered === i ? " hovered" : "")
                }
                aria-pressed={selected === i}
                onClick={() => onStep(i)}
              >
                <span className="step-track" aria-hidden="true">
                  <i />
                </span>
                <strong>{steps[i].title}</strong>
                <small>{steps[i].system}</small>
                <Badge tone={states[i]}>{stateLabels[states[i]]}</Badge>
              </button>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

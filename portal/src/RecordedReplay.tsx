import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Pause, Play, RotateCcw, X } from "lucide-react";
import type { Operation } from "./domain";
import type { WorkflowEvents } from "./workflowEvents";
import {
  eventNumber,
  replayDelay,
  replayFrame,
  replaySpeeds,
} from "./replayCursor";
import type { ReplaySpeed } from "./replayCursor";

export function RecordedReplay({
  operation,
  history,
  loading,
  error,
}: {
  operation: Operation | null;
  history: WorkflowEvents | null;
  loading: boolean;
  error: string;
}) {
  const available =
    operation &&
    history?.operation_id === operation.id &&
    history.coverage === "saved_workflow_history" &&
    history.events.length > 1;
  return (
    <section className="panel recorded-replay" aria-label="Recorded replay">
      <div className="panel-head">
        <div>
          <span className="eyebrow">TIME MACHINE</span>
          <h2>Recorded replay</h2>
        </div>
        <span className="badge unknown">Historical · read only</span>
      </div>
      {available ? (
        <ReplayControls
          key={operation.id + ":" + history.source_sha256}
          history={history}
          operation={operation}
        />
      ) : (
        <p className="panel-foot">
          {loading
            ? "Loading reviewed history…"
            : error
              ? "Reviewed history could not be loaded. Replay is unavailable."
              : "No reviewed saved workflow events for this operation. Replay is unavailable."}
        </p>
      )}
    </section>
  );
}

function ReplayControls({
  history,
  operation,
}: {
  history: WorkflowEvents;
  operation: Operation;
}) {
  const [open, setOpen] = useState(false);
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<ReplaySpeed>(1);
  const frame = replayFrame(history, index);
  useEffect(() => {
    const pause = () => {
      if (document.hidden) setPlaying(false);
    };
    document.addEventListener("visibilitychange", pause);
    return () => document.removeEventListener("visibilitychange", pause);
  }, []);
  useEffect(() => {
    if (!open || !playing) return;
    if (!frame || frame.last || document.hidden) {
      setPlaying(false);
      return;
    }
    const timer = setTimeout(() => {
      if (document.hidden) setPlaying(false);
      else setIndex(index + 1);
    }, replayDelay(speed));
    return () => clearTimeout(timer);
  }, [open, playing, index, speed, frame?.last]);
  function seek(next: number) {
    setPlaying(false);
    setIndex(next);
  }
  if (!frame) return <p className="panel-foot">Replay position unavailable.</p>;
  return (
    <>
      <div className="replay-intro">
        <p>
          {operation.kind} · g{operation.generation} · {history.events.length}{" "}
          of {history.raw_event_count} saved events included;{" "}
          {history.omitted_event_count} internal or unsupported events omitted.
        </p>
        <p className="muted small">
          Inspect recorded events in their original order. The current catalog,
          health, full timeline and final reports remain separate from replay.
        </p>
        <button
          className="mode-toggle"
          aria-expanded={open}
          onClick={() => {
            setOpen(!open);
            seek(0);
          }}
        >
          {open ? <X size={14} /> : <RotateCcw size={14} />}
          {open ? "Close recorded replay" : "Open recorded replay"}
        </button>
      </div>
      {open && (
        <div className="recorded-playback">
          <div
            className="recorded-replay-controls"
            aria-label="Replay controls"
          >
            <button
              className="icon-btn"
              aria-label="First recorded event"
              disabled={frame.first}
              onClick={() => seek(0)}
            >
              <RotateCcw size={16} />
            </button>
            <button
              className="icon-btn"
              aria-label="Previous recorded event"
              disabled={frame.first}
              onClick={() => seek(index - 1)}
            >
              <ArrowLeft size={16} />
            </button>
            <button
              className="mode-toggle"
              aria-label={
                playing ? "Pause recorded replay" : "Play recorded replay"
              }
              onClick={() => {
                if (frame.last) setIndex(0);
                setPlaying(!playing);
              }}
            >
              {playing ? <Pause size={16} /> : <Play size={16} />}
              {playing ? "Pause" : frame.last ? "Play again" : "Play"}
            </button>
            <button
              className="icon-btn"
              aria-label="Next recorded event"
              disabled={frame.last}
              onClick={() => seek(index + 1)}
            >
              <ArrowRight size={16} />
            </button>
            <label>
              Event pace{" "}
              <select
                aria-label="Recorded replay speed"
                value={speed}
                onChange={(e) =>
                  setSpeed(Number(e.target.value) as ReplaySpeed)
                }
              >
                {replaySpeeds.map((value) => (
                  <option key={value} value={value}>
                    {value}×
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="recorded-replay-position">
            <span>
              Included event {index + 1}/{history.events.length} · original
              event #{frame.number}
            </span>
            <input
              type="range"
              aria-label="Recorded replay position"
              aria-valuetext={`Included event ${index + 1} of ${history.events.length}, original event ${frame.number}, ${frame.event.title}`}
              min={0}
              max={history.events.length - 1}
              value={index}
              onChange={(e) => seek(Number(e.target.value))}
            />
          </label>
          <p className="muted small replay-pace-note">
            Event-by-event pacing. Recorded time gaps are skipped; speed
            controls reading pace, not deployment speed. Playback pauses when
            this tab is hidden.
          </p>
          <div className="replay-current" aria-label="Selected recorded event">
            <span className="eyebrow">
              SAVED WORKFLOW · EVENT #{frame.number}
            </span>
            <h3>{frame.event.title}</h3>
            <time dateTime={frame.event.time}>{frame.event.time}</time>
            <p>{frame.event.detail}</p>
            <p className="muted small">
              {frame.omittedThroughCursor} omitted original records through this
              cursor. Missing records are not reconstructed.
            </p>
          </div>
          <details className="replay-prefix">
            <summary>
              Included records through this cursor ({frame.included.length})
            </summary>
            <ol>
              {frame.included.map((event, position) => (
                <li key={event.id}>
                  <button
                    onClick={() => seek(position)}
                    aria-current={position === index ? "step" : undefined}
                  >
                    <span>
                      #{eventNumber(event)} · {event.title}
                    </span>
                    <time dateTime={event.time}>{event.time}</time>
                  </button>
                </li>
              ))}
            </ol>
          </details>
          <p className="panel-foot">
            Activity completion and signal receipt do not prove resource health.
            Recorded attempts do not supply missing earlier-attempt details.
            This view sends no execution, retry or lifecycle request.
          </p>
        </div>
      )}
    </>
  );
}

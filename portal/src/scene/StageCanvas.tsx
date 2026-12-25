import { useEffect, useRef, useState } from "react";
import type { Stage, StageView } from "./stage";

function supported() {
  try {
    return !!document.createElement("canvas").getContext("webgl2");
  } catch {
    return false;
  }
}

/**
 * The picture behind the page. It repeats what the page already says in words,
 * so it is hidden from assistive technology and nothing depends on it.
 */
export function StageCanvas({
  view,
  fadeOver = 0.8,
  onReady,
}: {
  view: StageView;
  /** Scroll distance, in viewport heights, after which the stage is gone. */
  fadeOver?: number;
  onReady?: (stage: Stage | null) => void;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const stage = useRef<Stage | null>(null);
  const latest = useRef(view);
  latest.current = view;
  const [state, setState] = useState<"loading" | "ready" | "plain">("loading");

  useEffect(() => {
    if (!supported()) {
      setState("plain");
      return;
    }
    let cancelled = false;
    let observer: ResizeObserver | undefined;
    const move = (event: PointerEvent) => {
      if (event.pointerType === "mouse")
        stage.current?.point(event.clientX, event.clientY);
    };
    import("./stage")
      .then(({ Stage }) => {
        if (cancelled || !canvas.current || !frame.current) return;
        const next = new Stage(canvas.current);
        stage.current = next;
        next.update(latest.current);
        observer = new ResizeObserver(() => next.resize());
        observer.observe(frame.current);
        window.addEventListener("pointermove", move, { passive: true });
        setState("ready");
        onReady?.(next);
      })
      .catch(() => {
        if (!cancelled) setState("plain");
      });
    return () => {
      cancelled = true;
      observer?.disconnect();
      window.removeEventListener("pointermove", move);
      onReady?.(null);
      stage.current?.dispose();
      stage.current = null;
    };
  }, []);

  useEffect(() => {
    stage.current?.update(view);
  }, [
    view.layout,
    view.selected,
    view.still,
    view.theme,
    view.distance,
    view.shift[0],
    view.shift[1],
    view.steps.map((step) => `${step.index}:${step.status}`).join(),
  ]);

  useEffect(() => {
    let queued = 0;
    const apply = () => {
      queued = 0;
      const seen = Math.max(
        0,
        1 - window.scrollY / (window.innerHeight * fadeOver),
      );
      if (frame.current) frame.current.style.opacity = String(seen);
      stage.current?.setShown(seen > 0.01);
    };
    const scroll = () => {
      if (!queued) queued = requestAnimationFrame(apply);
    };
    apply();
    window.addEventListener("scroll", scroll, { passive: true });
    return () => {
      cancelAnimationFrame(queued);
      window.removeEventListener("scroll", scroll);
    };
  }, [fadeOver, state]);

  return (
    <div className="stage" data-state={state} aria-hidden="true" ref={frame}>
      <canvas ref={canvas} />
    </div>
  );
}

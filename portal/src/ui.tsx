import { useEffect, useRef, useState } from "react";
import type { ReactNode, RefObject } from "react";
import { X } from "lucide-react";
import type { Status } from "./domain";

export const stateLabels: Record<Status, string> = {
  complete: "Recorded",
  active: "In progress",
  waiting: "Waiting",
  failed: "Needs attention",
  unknown: "Not established",
};

/** Shape, color and words say the same thing, so no reader depends on color. */
export function Badge({
  tone,
  children,
}: {
  tone: Status;
  children: ReactNode;
}) {
  return <span className={"badge " + tone}>{children}</span>;
}

/** The steps of one request at a glance. The badge next to it carries the words. */
export function StepGlyph({ states }: { states: Status[] }) {
  return (
    <span className="glyph" aria-hidden="true">
      {states.map((state, index) => (
        <i key={index} className={state} />
      ))}
    </span>
  );
}

export function Modal({
  title,
  wide = false,
  children,
  onClose,
}: {
  title: string;
  wide?: boolean;
  children: ReactNode;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [opener] = useState<HTMLElement | null>(() =>
    typeof document !== "undefined" &&
    document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null,
  );
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => {
      dialog?.close();
      if (opener?.isConnected && document.activeElement === document.body)
        opener.focus({ preventScroll: true });
    };
  }, [opener]);
  return (
    <dialog
      ref={ref}
      className={"modal" + (wide ? " wide" : "")}
      aria-labelledby="portal-dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      <div className="modal-title">
        <h2 id="portal-dialog-title">{title}</h2>
        <button
          className="icon-btn"
          onClick={onClose}
          aria-label="Close dialog"
        >
          <X size={20} strokeWidth={1.6} />
        </button>
      </div>
      {children}
    </dialog>
  );
}

const reducedMotion = "(prefers-reduced-motion: reduce)";
/** The system preference always wins. The reader can also stop the motion for this browser. */
export function useMotion() {
  const [reduced, setReduced] = useState(
    () =>
      typeof matchMedia !== "undefined" && matchMedia(reducedMotion).matches,
  );
  const [paused, setPaused] = useState(
    () => localStorage.getItem("idp.portal.motion") === "paused",
  );
  useEffect(() => {
    const query = matchMedia(reducedMotion);
    const update = () => setReduced(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  const still = reduced || paused;
  useEffect(() => {
    document.documentElement.dataset.motion = still ? "still" : "full";
  }, [still]);
  return {
    still,
    reduced,
    toggle: () => {
      const next = !paused;
      setPaused(next);
      localStorage.setItem("idp.portal.motion", next ? "paused" : "full");
    },
  };
}

/** Cards lean towards the pointer. One listener serves every card inside the element. */
export function useTilt(
  ref: RefObject<HTMLElement | null>,
  selector: string,
  still: boolean,
) {
  useEffect(() => {
    const root = ref.current;
    if (!root || still || !matchMedia("(hover: hover)").matches) return;
    let last: HTMLElement | null = null;
    const rest = () => {
      last?.style.removeProperty("--lean-x");
      last?.style.removeProperty("--lean-y");
      last = null;
    };
    const move = (event: PointerEvent) => {
      const card = (event.target as Element).closest<HTMLElement>(selector);
      if (card !== last) rest();
      if (!card) return;
      last = card;
      const box = card.getBoundingClientRect();
      const x = (event.clientX - box.left) / box.width,
        y = (event.clientY - box.top) / box.height;
      card.style.setProperty("--lean-x", (x - 0.5).toFixed(3));
      card.style.setProperty("--lean-y", (y - 0.5).toFixed(3));
      card.style.setProperty("--at-x", (x * 100).toFixed(1) + "%");
      card.style.setProperty("--at-y", (y * 100).toFixed(1) + "%");
    };
    root.addEventListener("pointermove", move, { passive: true });
    root.addEventListener("pointerleave", rest);
    return () => {
      rest();
      root.removeEventListener("pointermove", move);
      root.removeEventListener("pointerleave", rest);
    };
  }, [ref, selector, still]);
}

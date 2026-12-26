import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";
import { CheckCircle2, X } from "lucide-react";
import type { Status } from "./domain";
import { still } from "./motion";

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

/** A box that grows and shrinks with what is in it, but never at once. style.css says how fast. */
export function Glide({ children }: { children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const inner = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (typeof ResizeObserver !== "function") return;
    let last = 0,
      row = 0;
    const observer = new ResizeObserver(([{ contentRect }]) => {
      const now = performance.now(),
        { style } = box.current!;
      // Something in it may already move by itself, picture after picture. Then the box only follows.
      row = now - last < 40 ? row + 1 : 0;
      style.transitionDuration = row > 3 ? "0s" : "";
      style.height = `${contentRect.height}px`;
      last = now;
    });
    observer.observe(inner.current!);
    return () => observer.disconnect();
  }, []);
  return (
    <div className="glide" ref={box}>
      <div ref={inner}>{children}</div>
    </div>
  );
}

/** How long something takes to go, like --leave in style.css. */
const FAREWELL = 300;

/** Things that stand in the same place, one after the other. The last one fades while the next one comes. */
export function Swap({ id, children }: { id: string; children: ReactNode }) {
  const now = useRef({ id, children });
  const [past, setPast] = useState<typeof now.current | null>(null);
  if (now.current.id !== id) setPast(now.current);
  now.current = { id, children };
  useEffect(() => {
    if (!past) return;
    const timer = setTimeout(() => setPast(null), still() ? 0 : FAREWELL);
    return () => clearTimeout(timer);
  }, [past]);
  return (
    <div className="swap">
      {past && past.id !== id && (
        <div key={past.id} className="past" inert aria-hidden="true">
          {past.children}
        </div>
      )}
      <div key={id} className="present">
        {children}
      </div>
    </div>
  );
}

const Leaving = createContext(false);

/** What is not open any more still goes away in peace, looking as it did a moment ago. */
export function Farewell({
  open,
  children,
}: {
  open: boolean;
  children: ReactNode;
}) {
  const last = useRef<ReactNode>(null);
  const [, gone] = useState(0);
  if (open) last.current = children;
  useEffect(() => {
    if (open || !last.current) return;
    const id = setTimeout(
      () => {
        last.current = null;
        gone((n) => n + 1);
      },
      still() ? 0 : FAREWELL,
    );
    return () => clearTimeout(id);
  }, [open]);
  return <Leaving value={!open}>{last.current}</Leaving>;
}

export function Toast({ children }: { children: ReactNode }) {
  const leaving = useContext(Leaving);
  return (
    <div className={"toast" + (leaving ? " leaving" : "")} role="status">
      <CheckCircle2 size={16} />
      {children}
    </div>
  );
}

export function Modal({
  title,
  children,
  onClose,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
}) {
  const leaving = useContext(Leaving);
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
      className={"modal" + (leaving ? " leaving" : "")}
      // Nothing in here can be used any more, also not with the keyboard.
      inert={leaving}
      aria-labelledby="portal-dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
    >
      <Glide>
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
      </Glide>
    </dialog>
  );
}

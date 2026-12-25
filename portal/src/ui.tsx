import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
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
  children,
  onClose,
}: {
  title: string;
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
      className="modal"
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

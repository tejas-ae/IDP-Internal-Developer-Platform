import { useState } from "react";
import { Check, Minus, Trash2, X } from "lucide-react";
import type { Service } from "./domain";
import type { Template } from "./templates";
import { Badge, Modal } from "./ui";

const goes = [
  "Its address and its load balancer",
  "The running container and its images",
  "Its repository and its access roles",
];
const stays = [
  "The history of its requests",
  "Backups of its state and its Git history",
  "Other services and the shared platform",
];

export function Lines({
  title,
  items,
  kept = false,
}: {
  title: string;
  items: string[];
  kept?: boolean;
}) {
  return (
    <div>
      <h3>{title}</h3>
      <ul>
        {items.map((item) => (
          <li key={item}>
            {kept ? <Check size={15} /> : <Minus size={15} />}
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The last stop before something is gone. The name has to be typed, so nobody deletes by a slip. */
export function DeleteDialog({
  service,
  unstarted = false,
  template,
  demo,
  busy,
  error,
  allowed,
  onClose,
  onDelete,
}: {
  service: Service;
  /** Nobody works on the request yet, so there is nothing to delete. */
  unstarted?: boolean;
  /** A kind that only needs Terraform says itself what happens to its data. */
  template?: Template;
  demo: boolean;
  busy: boolean;
  error: string;
  allowed: boolean;
  onClose: () => void;
  onDelete: () => void;
}) {
  const [typed, setTyped] = useState("");
  const ready = allowed && !busy && (unstarted || typed === service.name);
  // The watching program starts these only when it was allowed to.
  const terraform = template?.delivery === "terraform";
  if (unstarted)
    return (
      <Modal
        title={`Cancel ${service.name}?`}
        onClose={() => !busy && onClose()}
      >
        <form
          className="confirm-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (ready) onDelete();
          }}
        >
          <p>
            Nothing has been created for this request yet. It ends now, and its
            name stays reserved.
          </p>
          {error && (
            <div className="form-error" role="alert">
              {error}
            </div>
          )}
          <div className="modal-actions">
            <button type="button" onClick={onClose} disabled={busy}>
              Keep it
            </button>
            <button className="danger solid" autoFocus disabled={!ready}>
              <X size={16} />
              {busy ? "Sending…" : "Cancel request"}
            </button>
          </div>
        </form>
      </Modal>
    );
  return (
    <Modal title={`Delete ${service.name}?`} onClose={() => !busy && onClose()}>
      <form
        className="confirm-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (ready) onDelete();
        }}
      >
        {demo && (
          <Badge tone="waiting">Demo, nothing leaves this browser</Badge>
        )}
        <p>
          {terraform
            ? "This deletes the service on AWS and cannot be undone. It may have to wait until an operator starts it."
            : "This deletes the service on AWS. It starts by itself and cannot be undone."}
        </p>
        {terraform ? (
          <p className="confirm-note">{template.removal}</p>
        ) : (
          <div className="confirm-lists">
            <Lines title="Goes" items={goes} />
            <Lines title="Stays" items={stays} kept />
          </div>
        )}
        <label>
          <span>
            Type <strong>{service.name}</strong> to confirm
          </span>
          <input
            autoFocus
            autoComplete="off"
            spellCheck={false}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
        </label>
        {error && (
          <div className="form-error" role="alert">
            {error}
          </div>
        )}
        <div className="modal-actions">
          <button type="button" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button className="danger solid" disabled={!ready}>
            <Trash2 size={16} />
            {busy ? "Sending…" : "Delete service"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

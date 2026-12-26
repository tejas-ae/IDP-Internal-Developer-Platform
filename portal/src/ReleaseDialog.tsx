import { CircleArrowUp } from "lucide-react";
import { Lines } from "./DeleteDialog";
import type { Service } from "./domain";
import { Badge, Modal } from "./ui";

const changes = ["The running container", "The version it answers with"];
const ownChanges = ["The running container", "The commit it was built from"];
const stays = [
  "Its address and its load balancer",
  "Its repository and its access roles",
  "The history of its requests",
];

/** Nobody has to know a commit. The program that builds takes the newest one that passed its checks. */
export function ReleaseDialog({
  service,
  demo,
  busy,
  error,
  allowed,
  onClose,
  onRelease,
}: {
  service: Service;
  demo: boolean;
  busy: boolean;
  error: string;
  allowed: boolean;
  onClose: () => void;
  onRelease: () => void;
}) {
  return (
    <Modal
      title={`Release ${service.name}?`}
      onClose={() => !busy && onClose()}
    >
      <form
        className="confirm-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (allowed && !busy) onRelease();
        }}
      >
        {demo && (
          <Badge tone="waiting">Demo, nothing leaves this browser</Badge>
        )}
        <p>
          {service.source ? (
            <>
              The newest commit of <strong>{service.source.branch}</strong> in{" "}
              {service.source.repository} is built and tested first. Only if it
              answers, it replaces the running version.{" "}
            </>
          ) : (
            "The newest version that passed all checks replaces the running one. "
          )}
          It starts by itself and takes a few minutes. The old version answers
          until the new one is ready.
        </p>
        <div className="confirm-lists">
          <Lines
            title="Changes"
            items={service.source ? ownChanges : changes}
          />
          <Lines title="Stays" items={stays} kept />
        </div>
        {error && (
          <div className="form-error" role="alert">
            {error}
          </div>
        )}
        <div className="modal-actions">
          <button type="button" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button className="primary" autoFocus disabled={busy || !allowed}>
            <CircleArrowUp size={17} />
            {busy ? "Sending…" : "Release newest version"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

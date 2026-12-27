import { useState } from "react";
import { CircleArrowUp, Undo2 } from "lucide-react";
import { Lines } from "./DeleteDialog";
import { VersionChoice } from "./demo/VersionChoice";
import type { Broken } from "./demo/world";
import { versionName } from "./domain";
import type { Operation, Service } from "./domain";
import { promise } from "./starts";
import type { Starts } from "./starts";
import { Badge, Modal } from "./ui";

const changes = ["The running container", "The version it answers with"];
const ownChanges = ["The running container", "The commit it was built from"];
const stays = [
  "Its address and its load balancer",
  "Its repository and its access roles",
  "The history of its requests",
];

/** Nobody has to know a commit. The program that builds takes the newest one that passed its checks, or the
 * image of an earlier version that somebody wants back. */
export function ReleaseDialog({
  service,
  earlier = null,
  pushed = null,
  starts,
  demo,
  busy,
  error,
  allowed,
  onClose,
  onRelease,
}: {
  service: Service;
  /** The request that brought the version online that should come back. */
  earlier?: Operation | null;
  /** The commit that waits on the branch. Only the demo knows it before somebody looks. */
  pushed?: string | null;
  /** Whether the release starts by itself. */
  starts?: Starts;
  demo: boolean;
  busy: boolean;
  error: string;
  allowed: boolean;
  onClose: () => void;
  /** In the demo, the new version can be broken on purpose. */
  onRelease: (broken?: Broken) => void;
}) {
  const [broken, setBroken] = useState<Broken>();
  const { source } = service;
  // In the demo nobody writes code. Without a commit that waits, it needs a new one.
  const invents = demo && !earlier && !pushed;
  const branch = <strong>{source?.branch}</strong>;
  const commit = invents ? (
    <>
      Nobody has pushed to {branch} since the last release, so the demo makes up
      a commit. It
    </>
  ) : pushed ? (
    <>
      Commit <strong>{pushed.slice(0, 7)}</strong>, the newest one of {branch}{" "}
      in {source?.repository},
    </>
  ) : (
    <>
      The newest commit of {branch} in {source?.repository}
    </>
  );
  return (
    <Modal
      title={
        earlier
          ? `Go back to version ${versionName(earlier)}?`
          : `Release ${service.name}?`
      }
      onClose={() => !busy && onClose()}
    >
      <form
        className="confirm-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (allowed && !busy) onRelease(broken);
        }}
      >
        {demo && (
          <Badge tone="waiting">Demo, nothing leaves this browser</Badge>
        )}
        {earlier ? (
          <p>
            <strong>{service.name}</strong> was online with this version before.
            Its image is still there, so nothing is built. It starts next to the
            running version and takes over when it is healthy, after about a
            minute.
            {service.every_push && " The next push is released again."}
          </p>
        ) : (
          <p>
            {source ? (
              <>
                {commit} is built and tested first. Only if it answers, it
                replaces the running version.{" "}
              </>
            ) : (
              "The newest version that passed all checks replaces the running one. "
            )}
            {promise(starts)} It takes a few minutes, and the old version
            answers until the new one is ready.
          </p>
        )}
        <div className="confirm-lists">
          <Lines title="Changes" items={source ? ownChanges : changes} />
          <Lines title="Stays" items={stays} kept />
        </div>
        {invents && source && (
          <VersionChoice value={broken} onChange={setBroken} />
        )}
        {invents && !source && (
          <label className="switch">
            <input
              type="checkbox"
              checked={!!broken}
              onChange={(e) =>
                setBroken(e.target.checked ? "early" : undefined)
              }
            />
            <span>
              Break this version on purpose
              <small>See that the running one stays online</small>
            </span>
          </label>
        )}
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
            {earlier ? <Undo2 size={17} /> : <CircleArrowUp size={17} />}
            {busy
              ? "Sending…"
              : earlier
                ? "Go back to this version"
                : "Release newest version"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

import { useState } from "react";
import { GitCommitHorizontal } from "lucide-react";
import { Badge, Modal } from "../ui";
import { VersionChoice } from "./VersionChoice";
import type { Broken, DemoService } from "./world";

/** The one thing that a developer does outside the portal: write a new version and push it. */
export function PushDialog({
  service,
  onClose,
  onPush,
}: {
  service: DemoService;
  onClose: () => void;
  onPush: (everyPush: boolean, broken?: Broken) => void;
}) {
  const [broken, setBroken] = useState<Broken>();
  const follows = service.everyPush !== undefined;
  const [follow, setFollow] = useState(true);
  const { repository, branch } = service.settings;
  return (
    <Modal title={`Push to ${service.name}`} onClose={onClose}>
      <form
        className="confirm-form"
        onSubmit={(e) => {
          e.preventDefault();
          onPush(follows || follow, broken);
        }}
      >
        <Badge tone="waiting">Demo, nothing leaves this browser</Badge>
        <p>
          Outside the demo, this is a <code>git push</code> from your editor.
          Here, the demo makes up a commit on <strong>{`${branch}`}</strong> of{" "}
          {`${repository}`}.
          {follows &&
            " The platform looks at the branch once a minute and does everything else by itself."}
        </p>
        <VersionChoice value={broken} onChange={setBroken} />
        {!follows && (
          <label className="switch">
            <input
              type="checkbox"
              checked={follow}
              onChange={(e) => setFollow(e.target.checked)}
            />
            <span>
              Release every push from now on
              <small>Without this, the commit waits until you release it</small>
            </span>
          </label>
        )}
        <div className="modal-actions">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button className="primary" autoFocus>
            <GitCommitHorizontal size={17} />
            Push this commit
          </button>
        </div>
      </form>
    </Modal>
  );
}

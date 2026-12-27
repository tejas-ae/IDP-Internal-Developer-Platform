import { ArrowUpRight, Bot } from "lucide-react";
import { dateLabel } from "./domain";
import type { Status } from "./domain";
import { headline, isOpen, outcome } from "./proposals";
import type { Proposal } from "./proposals";
import { price } from "./spending";
import { promise } from "./starts";
import type { Starts } from "./starts";
import { costText, isOwnApp, settingText } from "./templates";
import type { Template } from "./templates";
import { Badge, Modal } from "./ui";

/** Something waits for a yes or a no, so it stands above everything else. */
export function AgentAsks({
  proposals,
  templates,
  onOpen,
}: {
  proposals: Proposal[];
  templates: Template[];
  onOpen: (proposal: Proposal) => void;
}) {
  const [first, ...more] = proposals.filter((one) => isOpen(one));
  if (!first) return null;
  return (
    <section className="asks" aria-label="An agent asks">
      <Bot size={22} strokeWidth={1.6} aria-hidden="true" />
      <p role="status">
        <strong>{first.agent} asks for something.</strong>{" "}
        {headline(first, templates)}
        {first.monthly ? `, ${price(first.monthly)} a month` : ""}
        {more.length > 0 && `, and ${more.length} more`}
      </p>
      <button className="primary" onClick={() => onOpen(first)}>
        Look at it
      </button>
    </section>
  );
}

const tone: Record<Proposal["state"], Status> = {
  open: "active",
  confirmed: "complete",
  declined: "unknown",
  withdrawn: "unknown",
  expired: "unknown",
};
/** Everything that agents have asked for, with what became of it. */
export function ProposalList({
  proposals,
  templates,
  onOpen,
}: {
  proposals: Proposal[];
  templates: Template[];
  onOpen: (proposal: Proposal) => void;
}) {
  if (!proposals.length) return null;
  const open = proposals.filter((one) => isOpen(one));
  const over = proposals.filter((one) => !isOpen(one));
  const rows = (some: Proposal[]) => (
    <div className="events">
      {some.map((one) => (
        <button key={one.id} className="event" onClick={() => onOpen(one)}>
          <span>
            <strong>{headline(one, templates)}</strong>
            <span>
              {one.agent}, {dateLabel(one.proposed_at)}
            </span>
          </span>
          <Badge tone={tone[one.state]}>{outcome[one.state]}</Badge>
          <ArrowUpRight size={14} />
        </button>
      ))}
    </div>
  );
  return (
    <section className="panel" aria-label="What agents ask for">
      <div className="panel-head">
        <div>
          <h2>Asked for by agents</h2>
          <p className="muted">
            {open.length
              ? "Nothing starts before a person says yes"
              : "Nothing is waiting for a decision"}
          </p>
        </div>
      </div>
      {open.length > 0 && rows(open)}
      {over.length > 0 && (
        <details className="fold">
          <summary>
            {over.length} earlier {over.length === 1 ? "proposal" : "proposals"}
          </summary>
          {rows(over)}
        </details>
      )}
    </section>
  );
}

/** What exactly becomes a request, line by line. Nothing in here comes from the sentence of the agent. */
function Content({
  proposal,
  template,
  repository,
}: {
  proposal: Proposal;
  template?: Template;
  repository?: string;
}) {
  const { request, kind } = proposal;
  const settings = request.inputs ?? {};
  return (
    <dl>
      <dt>What</dt>
      <dd>{headline(proposal, template ? [template] : [])}</dd>
      <dt>Cost</dt>
      <dd>
        {kind !== "create"
          ? "Nothing on top"
          : template
            ? costText(template, settings)
            : "Not known here"}
      </dd>
      {request.commit && (
        <>
          <dt>Its code</dt>
          <dd>
            {repository ? (
              <a
                className="link"
                href={`https://github.com/${repository}/commit/${request.commit}`}
                target="_blank"
                rel="noreferrer"
              >
                Read this commit <ArrowUpRight size={14} />
              </a>
            ) : (
              <code>{request.commit}</code>
            )}
          </dd>
        </>
      )}
      <dt>Team</dt>
      <dd>{proposal.team}</dd>
      {kind === "create" &&
        template?.inputs.map((field) => (
          <div key={field.name}>
            <dt>{field.label}</dt>
            <dd>
              {field.name in settings
                ? settingText(field, settings[field.name])
                : "As usual"}
            </dd>
          </div>
        ))}
      {proposal.database && (
        <>
          <dt>Database</dt>
          <dd>{proposal.database}</dd>
        </>
      )}
      {kind !== "create" && (
        <>
          <dt>Instead of</dt>
          <dd>What runs now, generation {request.expected_generation}</dd>
        </>
      )}
    </dl>
  );
}

/** A person decides about exactly what stands here. */
export function ProposalDialog({
  proposal,
  template,
  repository,
  starts,
  demo,
  busy,
  error,
  allowed,
  onClose,
  onDecide,
  onFollow,
}: {
  proposal: Proposal;
  template?: Template;
  /** Whether the request starts by itself after the yes. */
  starts?: Starts;
  /** Where the code of the app is, so that a person can read what they say yes to. */
  repository?: string;
  demo: boolean;
  busy: boolean;
  error: string;
  /** A reader sees the proposal and leaves the decision to somebody else. */
  allowed: boolean;
  onClose: () => void;
  onDecide: (yes: boolean) => void;
  /** Only when a request came out of it. */
  onFollow?: () => void;
}) {
  const open = isOpen(proposal) || (demo && proposal.state === "open");
  return (
    <Modal title="An agent asks" onClose={() => !busy && onClose()}>
      <form
        className="confirm-form proposal"
        onSubmit={(e) => {
          e.preventDefault();
          if (open && allowed && !busy) onDecide(true);
        }}
      >
        {demo && (
          <Badge tone="waiting">Demo, nothing leaves this browser</Badge>
        )}
        <figure className="said">
          <blockquote>{proposal.reason}</blockquote>
          <figcaption>
            {proposal.agent}, an agent that works for{" "}
            {proposal.yours ? "you" : "a colleague"}
          </figcaption>
        </figure>
        <div className="review">
          <Content
            proposal={proposal}
            template={template}
            repository={repository}
          />
        </div>
        <p>
          {open
            ? `${kindNote(proposal)} ${promise(starts)}`.trim()
            : `${outcome[proposal.state]}. Nobody can change that any more.`}
        </p>
        {error && (
          <div className="form-error" role="alert">
            {error}
          </div>
        )}
        <div className="modal-actions">
          {open ? (
            <>
              <button
                type="button"
                onClick={() => onDecide(false)}
                disabled={busy || !allowed}
              >
                No
              </button>
              <button className="primary" disabled={busy || !allowed}>
                {busy ? "Sending…" : "Yes, request exactly this"}
              </button>
            </>
          ) : (
            <>
              {onFollow && (
                <button type="button" className="primary" onClick={onFollow}>
                  See what came out of it
                </button>
              )}
              <button type="button" onClick={onClose}>
                Close
              </button>
            </>
          )}
        </div>
        {open && !allowed && (
          <p className="fine">Only a writer of the team can decide.</p>
        )}
      </form>
    </Modal>
  );
}
const kindNote = ({ kind, request, expires_at }: Proposal) =>
  `Nothing has started yet. With a yes, exactly this becomes a request in your name${
    kind === "create" && isOwnApp(request.template ?? "")
      ? ", and the newest commit of the branch is built and tested first"
      : request.commit
        ? ". If somebody pushes again before the work starts, nothing goes online"
        : ""
  }. Without an answer, it ends on ${dateLabel(expires_at)}.`;

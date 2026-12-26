import { useEffect, useRef, useState } from "react";
import { ArrowRight, ArrowUpRight, ShieldCheck } from "lucide-react";
import { dateLabel, operationStatus } from "./domain";
import type { Operation, Service } from "./domain";
import type { OperationEvidence } from "./history";
import { sourceFor } from "./repository";
import type { WorkflowEvents } from "./workflowEvents";
import {
  architectureEdges,
  architectureGuide,
  architectureNodes,
  architecturePath,
  architecturePoint,
  architectureReferences,
  relatedArchitectureEvents,
  scopedArchitectureRequest,
} from "./architectureModel";
import type { ArchitectureMode } from "./architectureModel";
import { isApplication } from "./templates";
import { Glide, Swap } from "./ui";

const perspectives: [ArchitectureMode, string][] = [
  ["systems", "Systems"],
  ["trust", "Trust boundaries"],
  ["resources", "Resource scope"],
];
export function ArchitectureExplorer({
  services,
  service,
  operation,
  evidence,
  history,
  demo,
  onService,
  onHistory,
  onEvidence,
  onTimeline,
}: {
  services: Service[];
  service?: Service;
  operation: Operation | null;
  evidence: OperationEvidence | null;
  history: WorkflowEvents | null;
  demo: boolean;
  onService: (service: Service) => void;
  onHistory: () => void;
  onEvidence: () => void;
  onTimeline: () => void;
}) {
  const [mode, setMode] = useState<ArchitectureMode>("systems"),
    [selected, setSelected] = useState("api"),
    [relation, setRelation] = useState<number | null>(null);
  const inspector = useRef<HTMLHeadingElement>(null),
    [inspection, setInspection] = useState(0);
  const nodes = architectureNodes(mode, service?.template),
    request = scopedArchitectureRequest(service, operation),
    edges = architectureEdges(mode, request?.kind ?? null, service?.template);
  const node = nodes.find((n) => n.id === selected) ?? nodes[0],
    related = relatedArchitectureEvents(node, request, history),
    references = architectureReferences(request, evidence);
  const edge = relation !== null ? edges[relation] : undefined;
  useEffect(() => {
    if (inspection === 0) return;
    inspector.current?.focus({ preventScroll: true });
    inspector.current?.scrollIntoView({
      block: "nearest",
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : "smooth",
    });
  }, [inspection]);
  function choose(id: string, connection: number | null = null) {
    setSelected(id);
    setRelation(connection);
    setInspection((value) => value + 1);
  }
  const label =
    mode === "resources"
      ? "Expected resource categories"
      : mode === "trust"
        ? "Designed authority boundaries"
        : "System responsibilities";
  const limits =
    mode === "resources"
      ? "Expected scope only. Native identifiers, incarnations, ownership bindings and presence are not supplied by this API. No resource names are synthesized."
      : service && !isApplication(service.template)
        ? "This kind of service needs no build, no Git publication and no cluster. Trust relations describe the design; their present effectiveness is not established here."
        : "Roles may appear outside the selected operation's path. Release does not introduce a provisioning edge. Trust relations describe the design; their present effectiveness is not established here.";
  return (
    <section
      className="architecture-explorer"
      aria-label="Architecture explorer"
    >
      <div className="panel architecture-context">
        <div className="panel-head">
          <div
            className="architecture-perspectives"
            role="group"
            aria-label="Architecture perspective"
          >
            {perspectives.map(([key, title]) => (
              <button
                key={key}
                aria-pressed={mode === key}
                onClick={() => {
                  setMode(key);
                  setSelected(key === "resources" ? "service" : "api");
                  setRelation(null);
                }}
              >
                {title}
              </button>
            ))}
          </div>
          <div className="architecture-toolbar">
            <select
              aria-label="Architecture service"
              value={service?.id ?? ""}
              onChange={(e) => {
                const next = services.find((s) => s.id === e.target.value);
                if (next) onService(next);
              }}
            >
              {!services.length && <option value="">No service loaded</option>}
              {services.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            <button onClick={onHistory}>Choose request</button>
          </div>
        </div>
        {request?.kind === "delete" && (
          <p className="architecture-warning">
            Removal remains a separately gated path. These design relations
            establish no removal, resource absence or completed teardown.
          </p>
        )}
      </div>
      <div className="architecture-layout">
        <section
          className="panel architecture-map"
          data-mode={mode}
          aria-label={label}
        >
          <div className="architecture-map-viewport">
            <div className="architecture-canvas">
              <svg
                viewBox="0 0 900 540"
                preserveAspectRatio="none"
                aria-hidden="true"
              >
                <defs>
                  <marker
                    id="architecture-arrow"
                    viewBox="0 0 10 10"
                    refX="9"
                    refY="5"
                    markerWidth="6"
                    markerHeight="6"
                    orient="auto-start-reverse"
                  >
                    <path d="M 0 0 L 10 5 L 0 10 z" />
                  </marker>
                </defs>
                {edges.map((e, i) => {
                  const from = nodes.find((n) => n.id === e.from)!,
                    to = nodes.find((n) => n.id === e.to)!;
                  return (
                    <path
                      key={e.from + e.to}
                      d={architecturePath(from, to)}
                      markerEnd="url(#architecture-arrow)"
                      className={
                        "architecture-edge " +
                        (relation === i ||
                        e.from === node.id ||
                        e.to === node.id
                          ? "related"
                          : "")
                      }
                    />
                  );
                })}
              </svg>
              {nodes.map((n) => {
                const position = architecturePoint(n.slot);
                return (
                  <button
                    key={n.id}
                    className={
                      "architecture-node " +
                      (n.id === node.id ? "selected" : "")
                    }
                    style={{
                      left: `${position.x / 9}%`,
                      top: `${position.y / 5.4}%`,
                    }}
                    aria-pressed={n.id === node.id}
                    onClick={() => choose(n.id)}
                  >
                    <small>{n.group}</small>
                    <strong>{n.title}</strong>
                    <span>
                      {mode === "resources"
                        ? n.id === "service"
                          ? "Catalog metadata"
                          : "Ownership unavailable"
                        : "Design role"}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
          <div className="architecture-node-list">
            {nodes.map((n) => (
              <button
                key={n.id}
                aria-pressed={n.id === node.id}
                onClick={() => choose(n.id)}
              >
                <span>
                  <small>{n.group}</small>
                  <strong>{n.title}</strong>
                </span>
                <ArrowRight size={15} />
              </button>
            ))}
          </div>
          <details className="fold architecture-relations">
            <summary>How to read this drawing</summary>
            <p>
              Select a part to see what it does. The lines show how the parts
              are designed to work together. They are not live connections and
              not an order of steps.
            </p>
            <p>
              {request
                ? `Selected ${request.kind} · g${request.generation} · ${operationStatus(request).label}.`
                : "No matching operation loaded; only design roles are shown."}{" "}
              {service &&
                `Current catalog intent: g${service.generation}, ${service.desired_state}.`}
            </p>
            <p>{limits}</p>
            <ul>
              {edges.map((e, i) => (
                <li key={e.from + e.to}>
                  <button
                    aria-pressed={relation === i}
                    onClick={() => choose(e.to, i)}
                  >
                    <strong>
                      {nodes.find((n) => n.id === e.from)!.title} →{" "}
                      {nodes.find((n) => n.id === e.to)!.title}
                    </strong>
                    <span>{e.label}</span>
                  </button>
                </li>
              ))}
            </ul>
          </details>
        </section>
        <aside
          className="panel architecture-inspector"
          aria-label="Component inspector"
        >
          <Glide>
            <Swap id={`${mode}:${node.id}:${relation}`}>
              <div className="inspected">
                <span className="inspector-step">{node.group}</span>
                <h2 ref={inspector} tabIndex={-1}>
                  {node.title}
                </h2>
                {edge && (
                  <p className="architecture-warning">
                    Selected relation: {edge.label}. This is a design
                    relationship.
                  </p>
                )}
                <h3>
                  {mode === "trust" ? "Authority boundary" : "Responsibility"}
                </h3>
                <p>{mode === "trust" ? node.boundary : node.role}</p>
                {mode !== "trust" && (
                  <>
                    <h3>Authority boundary</h3>
                    <p>{node.boundary}</p>
                  </>
                )}
                <p className="architecture-warning">
                  <ShieldCheck size={15} />
                  {node.limit}
                </p>
                {mode === "resources" && node.id !== "service" ? (
                  <dl className="control-facts">
                    <dt>Native identifier</dt>
                    <dd>Unavailable</dd>
                    <dt>Owner binding</dt>
                    <dd>Unverified</dd>
                    <dt>Current presence</dt>
                    <dd>Not supplied by this API</dd>
                  </dl>
                ) : null}
                {sourceFor(!demo) && (
                  <a
                    className="link"
                    href={architectureGuide(node)}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Read component guide <ArrowUpRight size={13} />
                  </a>
                )}
              </div>
            </Swap>
            <details className="fold">
              <summary>What is recorded about it</summary>
              {service && (
                <>
                  <h3>
                    {demo ? "Illustrative catalog context" : "Catalog context"}
                  </h3>
                  <dl className="control-facts">
                    <dt>Owner team</dt>
                    <dd>{service.team}</dd>
                    <dt>Desired generation</dt>
                    <dd>g{service.generation}</dd>
                    <dt>Selected request</dt>
                    <dd>
                      {request
                        ? `${request.kind} · g${request.generation}`
                        : "Not loaded"}
                    </dd>
                  </dl>
                </>
              )}
              {mode !== "resources" && (
                <>
                  <h3>Related saved workflow records</h3>
                  <p className="muted small">
                    These are dated records mapped to this conceptual step. They
                    do not prove that every named system ran or that its
                    permissions are effective.
                  </p>
                  {related.slice(0, 4).map((event) => (
                    <div className="architecture-record" key={event.id}>
                      <strong>{event.title}</strong>
                      <time dateTime={event.time}>{event.time}</time>
                      <p>{event.detail}</p>
                    </div>
                  ))}
                  {!related.length && (
                    <p className="muted small">
                      No related records in the supplied projection. This does
                      not establish that no activity occurred.
                    </p>
                  )}
                  {related.length > 4 && (
                    <p className="muted small">
                      {related.length - 4} more related records remain in the
                      full request timeline.
                    </p>
                  )}
                </>
              )}
              <div className="architecture-references">
                <h3>References of the whole request</h3>
                <p className="muted small">
                  These belong to the selected operation as a whole. They do not
                  establish this component's current state.
                </p>
                {references.map((r) => (
                  <div key={r.id}>
                    <small>{r.label}</small>
                    <code>{r.value}</code>
                  </div>
                ))}
                {!references.length && (
                  <p className="muted small">
                    No matching recorded references available.
                  </p>
                )}
              </div>
              <div className="actions">
                <button onClick={onEvidence} disabled={!request}>
                  Open operation evidence
                </button>
                <button onClick={onTimeline} disabled={!request}>
                  Open full timeline
                </button>
              </div>
              {!demo && (
                <p className="muted small">
                  {history?.operation_id === request?.id &&
                  history?.coverage === "saved_workflow_history"
                    ? `${history.events.length} of ${history.raw_event_count} saved events included; ${history.omitted_event_count} omitted. Read ${dateLabel(history.observed_at)}.`
                    : "No reviewed saved history for this selection."}
                </p>
              )}
            </details>
          </Glide>
        </aside>
      </div>
    </section>
  );
}

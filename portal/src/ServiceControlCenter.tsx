import {
  ArrowUpRight,
  CircleArrowUp,
  GitCommitHorizontal,
  Trash2,
} from "lucide-react";
import {
  dateLabel,
  duration,
  isCancellable,
  isChangeable,
  isDeleted,
  isGone,
  operationStatus,
} from "./domain";
import type { Operation, Service } from "./domain";
import { currentHealth } from "./health";
import type { OperationEvidence } from "./history";
import { CostLine } from "./SpendingPage";
import type { Spending } from "./spending";
import { promise } from "./starts";
import type { Starts } from "./starts";
import { isApplication } from "./templates";
import { Outputs } from "./StepDetails";
import {
  currentReferences,
  currentRequest,
  observationAge,
} from "./controlCenter";

export function ServiceControlCenter({
  service,
  services,
  operation,
  kind,
  starts,
  spending,
  outputs,
  evidence,
  loading,
  error,
  canChange,
  switching,
  restriction,
  demo,
  now,
  onOpen,
  onService,
  onRequest,
  onEvidence,
  onEveryPush,
  onDatabase,
  onPush,
  onRelease,
  onDelete,
}: {
  service: Service;
  services: Service[];
  operation: Operation | null;
  /** The readable name of its template. */
  kind: string;
  /** Whether what is requested for this kind starts by itself. */
  starts?: Starts;
  /** Missing as long as nobody knows what the services cost. */
  spending?: Spending | null;
  outputs: { id: string; label: string; value: string }[];
  evidence: OperationEvidence | null;
  loading: boolean;
  error: string;
  canChange: boolean;
  /** The switch below was used, and the answer is not there yet. */
  switching: boolean;
  restriction: string;
  demo: boolean;
  /** The demo has a clock of its own. */
  now?: number;
  onOpen?: () => void;
  onService: (service: Service) => void;
  onRequest: () => void;
  onEvidence: () => void;
  onEveryPush: (enabled: boolean) => void;
  /** Only for an app, and only if the API knows about databases. */
  onDatabase?: () => void;
  /** Only in the demo. Everybody else pushes from their own editor. */
  onPush?: () => void;
  onRelease: () => void;
  onDelete: () => void;
}) {
  const current = currentRequest(service, operation);
  const health = currentHealth(service);
  const references = currentReferences(service, operation, evidence);
  const application = isApplication(service.template);
  return (
    <section
      className="panel service-control"
      aria-label="Service control center"
    >
      <div className="panel-head">
        <div>
          <h2>{service.name}</h2>
        </div>
        <select
          aria-label="Control center service"
          value={service.id}
          onChange={(e) => {
            const next = services.find((s) => s.id === e.target.value);
            if (next) onService(next);
          }}
        >
          {services.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
      </div>
      <div className="control-grid">
        <dl className="control-facts">
          <dt>Team</dt>
          <dd>
            {service.team}, {service.environment}
          </dd>
          <dt>Kind</dt>
          <dd>{kind}</dd>
          {service.source && (
            <>
              <dt>Your code</dt>
              <dd>
                <a
                  className="link"
                  href={`https://github.com/${service.source.repository}/tree/${service.source.branch}`}
                  target="_blank"
                  rel="noreferrer"
                >
                  {service.source.repository}, {service.source.branch}
                </a>
              </dd>
            </>
          )}
          {service.database !== undefined && (
            <>
              <dt>Database</dt>
              <dd>
                {service.database?.name ?? "None"}
                {onDatabase && canChange && isChangeable(current) && (
                  <>
                    {" · "}
                    <button className="link" onClick={onDatabase}>
                      {service.database ? "Change" : "Use one"}
                    </button>
                  </>
                )}
              </dd>
            </>
          )}
          {service.used_by && (
            <>
              <dt>Used by</dt>
              <dd>
                {service.used_by.map((a) => a.name).join(", ") || "No app yet"}
              </dd>
            </>
          )}
          <dt>Created</dt>
          <dd>{dateLabel(service.created_at)}</dd>
          {spending?.items.some((item) => item.id === service.id) && (
            <>
              <dt>Cost</dt>
              <dd>
                <CostLine spending={spending} service={service.id} />
              </dd>
            </>
          )}
        </dl>
        <dl className="control-facts">
          <dt>Health</dt>
          <dd>
            {health
              ? `${health.label}, ${health.detail}`
              : service.observed_health === "healthy"
                ? "Healthy when last seen"
                : (service.observed_health ?? "Not known yet")}
          </dd>
          {current && (
            <>
              <dt>Latest request</dt>
              <dd>
                <button className="link" onClick={onRequest}>
                  {current.kind}, generation {current.generation}
                </button>
              </dd>
              <dt>Its status</dt>
              <dd>
                {operationStatus(current).label}
                {/^\d/.test(duration(current)) && ` after ${duration(current)}`}
              </dd>
            </>
          )}
        </dl>
      </div>
      {!application && (
        <div className="control-usable">
          <h3>What you can use</h3>
          {outputs.length ? (
            <>
              <p className="muted small">
                Recorded when the current request was finished.
              </p>
              <Outputs items={outputs} onOpen={onOpen} />
            </>
          ) : (
            <p className="muted small">
              {loading
                ? "Loading the recorded results…"
                : "Names and addresses appear here when a request is finished."}
            </p>
          )}
        </div>
      )}
      {!isGone(current) && service.every_push != null && service.source && (
        <label className="switch every-push">
          <input
            type="checkbox"
            role="switch"
            checked={service.every_push}
            disabled={!canChange || switching}
            onChange={(e) => onEveryPush(e.target.checked)}
          />
          <span>
            <strong>Release every push</strong>
            <small>
              New commits on the branch <b>{service.source.branch}</b> go online
              by themselves, after the same test run. If one does not become
              healthy, the last good version comes back.
            </small>
          </span>
        </label>
      )}
      {!isGone(current) && (
        <div className="actions">
          {onPush && (
            <button onClick={onPush}>
              <GitCommitHorizontal size={17} />
              Push a commit
            </button>
          )}
          {application && (
            <button
              onClick={onRelease}
              disabled={!canChange || !isChangeable(current)}
            >
              <CircleArrowUp size={16} />
              Release newest version
            </button>
          )}
          <button
            className="danger"
            onClick={onDelete}
            disabled={
              !canChange || !(isChangeable(current) || isCancellable(current))
            }
          >
            <Trash2 size={15} />
            {isCancellable(current) ? "Cancel request" : "Delete service"}
          </button>
        </div>
      )}
      <p className="muted small">
        {restriction ||
          (isDeleted(current)
            ? "This service is deleted. Its name stays reserved."
            : isGone(current)
              ? "This request was cancelled. Its name stays reserved."
              : isChangeable(current)
                ? promise(starts, "What you request here")
                : isCancellable(current)
                  ? "Nobody works on this request yet, so you can still cancel it."
                  : "The next change is possible when the latest request is finished.")}
      </p>
      <details className="fold">
        <summary>Everything that is recorded</summary>
        <p className="muted small">
          {demo ? "Made up by the demo." : "Current service catalog snapshot."}{" "}
          Inspecting an older request does not replace these current service
          facts.
        </p>
        <div className="control-grid">
          <div>
            <h3>What was asked for</h3>
            <dl className="control-facts">
              <dt>Desired presence</dt>
              <dd>{service.desired_state}</dd>
              <dt>Desired generation</dt>
              <dd>g{service.generation}</dd>
            </dl>
          </div>
          <div>
            <h3>Health</h3>
            <dl className="control-facts">
              <dt>Asked automatically</dt>
              <dd>
                {health
                  ? `${health.label}, ${health.detail}`
                  : service.health_check
                    ? "No current answer"
                    : "Not possible for this service yet"}
              </dd>
              {service.health_check && (
                <>
                  <dt>Unchanged since</dt>
                  <dd>{dateLabel(service.health_check.since)}</dd>
                  <dt>Answers as</dt>
                  <dd>
                    {service.health_check.generation === null
                      ? "Nobody"
                      : `generation ${service.health_check.generation}`}
                  </dd>
                </>
              )}
              <dt>Recorded health</dt>
              <dd>{service.observed_health ?? "Unknown"}</dd>
              <dt>Recorded at</dt>
              <dd>{dateLabel(service.observed_at)}</dd>
              <dt>Observation age</dt>
              <dd>{observationAge(service.observed_at, now)}</dd>
              <dt>Resource presence</dt>
              <dd>Not supplied by this API</dd>
              <dt>Resource inventory</dt>
              <dd>Not supplied by this API</dd>
            </dl>
          </div>
        </div>
        <p className="control-boundary">
          The automatic check asks the service itself. It says that the service
          answers, not that everything it does is right. A recorded healthy
          value is older, dated evidence.
        </p>
        <div className="control-grid">
          <div>
            <h3>Latest request · current generation</h3>
            {current ? (
              <>
                <dl className="control-facts">
                  <dt>Request</dt>
                  <dd>
                    {current.kind} · g{current.generation}
                  </dd>
                  <dt>Recorded status</dt>
                  <dd>{operationStatus(current).label}</dd>
                  <dt>Accepted</dt>
                  <dd>{dateLabel(current.accepted_at)}</dd>
                  <dt>Finished</dt>
                  <dd>
                    {current.finished_at
                      ? dateLabel(current.finished_at)
                      : "Not recorded"}
                  </dd>
                  <dt>Recorded interval</dt>
                  <dd>{duration(current)}</dd>
                </dl>
              </>
            ) : (
              <p className="muted small">
                Current request details have not been loaded. Older generations
                are not substituted.
              </p>
            )}
          </div>
          {application && (
            <div>
              <h3>Recorded source and image</h3>
              <p className="muted small">
                References belong to the current request result. They are not a
                fresh workload readback.
              </p>
              {references.length ? (
                <dl className="control-references">
                  {references.map((r) => (
                    <div key={r.id}>
                      <dt>{r.label}</dt>
                      <dd>
                        <code>{r.value}</code>
                        {r.href && (
                          <a
                            className="link"
                            href={r.href}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {r.id.endsWith(":app_source")
                              ? "Open this commit"
                              : "Inspect executor source"}{" "}
                            <ArrowUpRight size={12} />
                          </a>
                        )}
                      </dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="muted small">
                  {loading
                    ? "Loading recorded references…"
                    : error
                      ? "Recorded references unavailable."
                      : "No recorded source or image references for this request."}
                </p>
              )}
            </div>
          )}
        </div>
        {current && (
          <div className="actions">
            <button onClick={onEvidence}>Inspect proof</button>
          </div>
        )}
        <details className="control-identities">
          <summary>Catalog and workflow identities</summary>
          <dl className="control-facts">
            <dt>Service</dt>
            <dd>
              <code>{service.id}</code>
            </dd>
            <dt>Current operation</dt>
            <dd>
              <code>{current?.id ?? "Not loaded"}</code>
            </dd>
            <dt>Workflow</dt>
            <dd>
              <code>{current?.workflow_id ?? "Not recorded"}</code>
            </dd>
            <dt>Original run</dt>
            <dd>
              <code>{current?.workflow_run_id ?? "Not recorded"}</code>
            </dd>
          </dl>
        </details>
      </details>
    </section>
  );
}

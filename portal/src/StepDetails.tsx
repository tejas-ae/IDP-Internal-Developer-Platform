import { ExternalLink } from "lucide-react";
import { dateLabel } from "./domain";
import type { JourneyEvent, Operation } from "./domain";
import type { OperationEvidence } from "./history";
import type { ArtifactView } from "./reportArtifacts";
import { OperationArtifacts } from "./OperationArtifacts";
import { Glide, Swap } from "./ui";

const tabs = ["Overview", "Activity", "Technical", "Evidence"];
type Read<T> = { value: T | null; loading: boolean; error: string };

/** The names and addresses that a finished service gives its owner. */
export function Outputs({
  items,
  onOpen,
}: {
  items: { id: string; label: string; value: string }[];
  /** The addresses of the demo lead to a page of the demo. */
  onOpen?: () => void;
}) {
  return (
    <dl className="facts outputs">
      {items.map((item) => (
        <div key={item.id}>
          <dt>{item.label}</dt>
          <dd>
            {onOpen && /^http:/.test(item.value) ? (
              <button className="link" onClick={onOpen}>
                {item.value}
              </button>
            ) : !onOpen && /^https?:\/\//.test(item.value) ? (
              <a
                className="link"
                href={item.value}
                target="_blank"
                rel="noreferrer"
              >
                {item.value}
              </a>
            ) : (
              <code>{item.value}</code>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function StepDetails({
  step,
  number,
  title,
  system,
  description,
  condition,
  tab,
  events,
  operation,
  demo,
  evidence,
  outputs,
  artifacts,
  repository,
  onTab,
  onOpen,
}: {
  step: number;
  /** Its place among the steps that this kind of request has. */
  number: number;
  title: string;
  system: string;
  description: string;
  condition: string;
  tab: string;
  events: JourneyEvent[];
  operation: Operation | null;
  demo: boolean;
  evidence: Read<OperationEvidence>;
  outputs: { id: string; label: string; value: string }[];
  artifacts: Read<ArtifactView>;
  /** Missing where nobody could open it. */
  repository: string | null;
  onTab: (tab: string) => void;
  onOpen?: () => void;
}) {
  const related = events.filter((e) => e.node === step);
  const records =
    evidence.value?.records.filter((r) => r.node === null || r.node === step) ??
    [];
  return (
    <div className="details" aria-label="Step details" role="group">
      <div className="details-head">
        <span className="step-number">Step {number}</span>
        <h2>{title}</h2>
        <p className="muted">{system}</p>
      </div>
      <div className="details-body">
        <div className="tabs" role="tablist" aria-label="Step details">
          {tabs.map((t, index) => (
            <button
              key={t}
              role="tab"
              id={`step-tab-${t.toLowerCase()}`}
              aria-controls="step-detail-panel"
              tabIndex={t === tab ? 0 : -1}
              aria-selected={t === tab}
              onKeyDown={(e) => {
                let next = index;
                if (e.key === "ArrowRight") next = (index + 1) % tabs.length;
                else if (e.key === "ArrowLeft")
                  next = (index + tabs.length - 1) % tabs.length;
                else if (e.key === "Home") next = 0;
                else if (e.key === "End") next = tabs.length - 1;
                else return;
                e.preventDefault();
                onTab(tabs[next]);
                (
                  e.currentTarget.parentElement?.children[next] as HTMLElement
                )?.focus();
              }}
              onClick={() => onTab(t)}
            >
              {t}
            </button>
          ))}
        </div>
        <Glide>
          <Swap id={`${operation?.id ?? "none"}:${step}:${tab}`}>
            <div
              className="details-content"
              id="step-detail-panel"
              role="tabpanel"
              aria-labelledby={`step-tab-${tab.toLowerCase()}`}
              tabIndex={0}
            >
              {tab === "Overview" ? (
                <div className="two">
                  <div>
                    <h3>What happens</h3>
                    <p>{description}</p>
                  </div>
                  <div>
                    <h3>Done when</h3>
                    <p>{condition}</p>
                  </div>
                  {step === 5 && outputs.length > 0 && (
                    <div className="wide">
                      <h3>What you can use</h3>
                      <Outputs items={outputs} onOpen={onOpen} />
                    </div>
                  )}
                  <p className="fine">
                    {demo
                      ? "The demo plays every step. In the portal of a real platform, a filled step has a record of its own."
                      : "A current catalog snapshot. A filled step has a record of its own."}
                  </p>
                </div>
              ) : tab === "Activity" ? (
                <>
                  {related.map((e) => (
                    <div className="detail-event" key={e.id}>
                      <strong>{e.title}</strong>
                      <p>{e.detail}</p>
                      <small>
                        {e.source === "saved_history"
                          ? "Saved workflow"
                          : demo
                            ? "Demo"
                            : "Catalog"}
                        , {dateLabel(e.time)}
                      </small>
                    </div>
                  ))}
                  {!related.length && (
                    <p>
                      No step-level event is available. Missing history is not a
                      failed step.
                    </p>
                  )}
                </>
              ) : tab === "Technical" ? (
                <dl className="facts">
                  <dt>Executor step</dt>
                  <dd>{operation?.execution_step ?? "Unavailable"}</dd>
                  <dt>Request state</dt>
                  <dd>{operation?.state ?? "Unavailable"}</dd>
                  <dt>Delivery</dt>
                  <dd>{operation?.delivery_status ?? "Unavailable"}</dd>
                  <dt>Attempts</dt>
                  <dd>{operation?.delivery_attempts ?? "Unavailable"}</dd>
                  <dt>Operation ID</dt>
                  <dd>
                    <code>{operation?.id ?? "Unavailable"}</code>
                  </dd>
                  <dt>Workflow ID</dt>
                  <dd>
                    <code>{operation?.workflow_id ?? "Unavailable"}</code>
                  </dd>
                </dl>
              ) : (
                <>
                  <p>
                    {demo
                      ? "The demo made these records up. They look like the real ones and prove nothing about AWS."
                      : "Catalog timestamps and operation references only. Intermediate step artifacts and current workload health are not established here."}
                  </p>
                  {!demo && evidence.loading && (
                    <p role="status">Loading recorded evidence…</p>
                  )}
                  {!demo && evidence.error && (
                    <p role="alert">{evidence.error}</p>
                  )}
                  {evidence.value && (
                    <>
                      <small className="block muted">
                        Observed {dateLabel(evidence.value.observed_at)},
                        catalog summary
                      </small>
                      {records.map((r) => (
                        <div className="evidence-record" key={r.id}>
                          <strong>{r.label}</strong>
                          {r.recorded_at && (
                            <time>{dateLabel(r.recorded_at)}</time>
                          )}
                          <code>{r.value}</code>
                          {r.href && (
                            <a
                              className="link"
                              href={r.href}
                              target="_blank"
                              rel="noreferrer"
                            >
                              Inspect recorded source <ExternalLink size={13} />
                            </a>
                          )}
                        </div>
                      ))}
                      {!records.length && (
                        <p>No evidence reference is recorded for this step.</p>
                      )}
                      <p className="fine">
                        Source links identify code. They do not independently
                        prove that a step ran.
                      </p>
                    </>
                  )}
                  {!demo && (
                    <OperationArtifacts
                      value={artifacts.value}
                      loading={artifacts.loading}
                      error={artifacts.error}
                    />
                  )}
                  {repository && (
                    <>
                      <a
                        className="link"
                        href={repository + "/tree/main/evidence"}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Browse platform evidence <ExternalLink size={13} />
                      </a>
                      <p className="fine">
                        Historical platform records are separate from this
                        selected request.
                      </p>
                    </>
                  )}
                </>
              )}
            </div>
          </Swap>
        </Glide>
      </div>
    </div>
  );
}

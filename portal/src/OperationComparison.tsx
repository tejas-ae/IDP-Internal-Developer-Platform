import { useState } from "react";
import type { Operation, Service } from "./domain";
import { dateLabel, operationStatus } from "./domain";
import type { OperationEvidence, OperationPage } from "./history";
import type { api } from "./api";
import { useOperationEvidence } from "./useOperationRecords";
import {
  comparisonOperations,
  comparisonPair,
  comparisonReference,
  comparisonReferenceLabels,
  deliveryAttempts,
  intervalLabel,
  recordedInterval,
  referenceDifference,
} from "./comparisonModel";

export function OperationComparison({
  service,
  page,
  loading,
  error,
  active,
  proofOf,
  client,
  onInspect,
}: {
  service?: Service;
  page: OperationPage | null;
  loading: boolean;
  error: string;
  active: boolean;
  /** The demo has its records at hand and asks nobody for them. */
  proofOf?: (operation: Operation) => OperationEvidence | null;
  client: typeof api;
  onInspect: (operation: Operation) => void;
}) {
  const [open, setOpen] = useState(false),
    [leftId, setLeft] = useState(""),
    [rightId, setRight] = useState("");
  const items = comparisonOperations(service, page);
  const pair = comparisonPair(
    items,
    leftId || items[0]?.id || "",
    rightId || items[1]?.id || "",
  );
  const left = pair?.[0] ?? null,
    right = pair?.[1] ?? null;
  const read = active && open && !proofOf;
  const [first, second] = [
    useOperationEvidence(left, read, client),
    useOperationEvidence(right, read, client),
  ].map((loaded, i) => {
    const operation = pair?.[i];
    return proofOf && operation
      ? { ...loaded, value: proofOf(operation) }
      : loaded;
  });
  const canInspect = !!pair && active;
  function renderValue(value: string | null, source?: string) {
    if (value === null) return <span className="muted">Not supplied</span>;
    return source === "executor_source" ? (
      <a
        className="comparison-reference"
        href={`https://github.com/tejas-ae/IDP-Internal-Developer-Platform/commit/${value}`}
        target="_blank"
        rel="noreferrer"
      >
        {value}
      </a>
    ) : (
      <code className="comparison-reference">{value}</code>
    );
  }
  return (
    <section
      className="panel request-comparison"
      aria-label="Request comparison"
    >
      <details
        open={open}
        onToggle={(event) => setOpen(event.currentTarget.open)}
      >
        <summary>
          <strong>Compare requests</strong>
          <span className="muted small">
            Same service · loaded history only
          </span>
        </summary>
        <div className="comparison-body">
          <p className="muted">
            Compare two stored requests without changing the selected Journey,
            service intent or running environment. These are historical catalog
            facts and operation-wide references.
          </p>
          <p className="small">
            {`${items.length} eligible operations loaded for ${service?.name ?? "this service"}. Newest history page observed ${dateLabel(page?.observed_at ?? null)}. Load older records or refresh in Service operation history above.`}
          </p>
          {loading && (
            <p role="status">
              History loading; any retained rows keep their original observation
              time.
            </p>
          )}
          {error && (
            <p role="alert">
              {page
                ? "History refresh unavailable. Last loaded records may be older."
                : "History unavailable for this scope; no comparison rows are displayed."}
            </p>
          )}
          {items.length >= 2 ? (
            <>
              <div className="comparison-selectors">
                <label>
                  Request A
                  <select
                    aria-label="Compare request A"
                    value={leftId || items[0]?.id || ""}
                    onChange={(event) => setLeft(event.target.value)}
                  >
                    {leftId && !items.some((o) => o.id === leftId) && (
                      <option value={leftId}>
                        Selected request no longer loaded
                      </option>
                    )}
                    {items.map((o) => (
                      <option
                        key={o.id}
                        value={o.id}
                      >{`g${o.generation} · ${o.kind} · ${operationStatus(o).label}`}</option>
                    ))}
                  </select>
                </label>
                <button
                  disabled={!pair}
                  onClick={() => {
                    if (pair) {
                      setLeft(pair[1].id);
                      setRight(pair[0].id);
                    }
                  }}
                >
                  Swap requests
                </button>
                <label>
                  Request B
                  <select
                    aria-label="Compare request B"
                    value={rightId || items[1]?.id || ""}
                    onChange={(event) => setRight(event.target.value)}
                  >
                    {rightId && !items.some((o) => o.id === rightId) && (
                      <option value={rightId}>
                        Selected request no longer loaded
                      </option>
                    )}
                    {items.map((o) => (
                      <option
                        key={o.id}
                        value={o.id}
                      >{`g${o.generation} · ${o.kind} · ${operationStatus(o).label}`}</option>
                    ))}
                  </select>
                </label>
              </div>
              {!pair && (
                <p role="status">
                  Choose two different loaded generations for the same service.
                  No evidence is read for an invalid pair.
                </p>
              )}
              {pair && left && right && (
                <>
                  {left.kind !== right.kind && (
                    <p className="comparison-notice">
                      Different request kinds: {left.kind} and {right.kind}.
                      Their responsibilities and waiting periods differ; this is
                      not a like-for-like performance comparison.
                    </p>
                  )}
                  <div
                    className="comparison-table-wrap"
                    role="region"
                    aria-label="Recorded request differences"
                    tabIndex={0}
                  >
                    <table>
                      <caption>
                        Request A: g{left.generation} {left.kind} · Request B: g
                        {right.generation} {right.kind}
                      </caption>
                      <thead>
                        <tr>
                          <th scope="col">Recorded fact</th>
                          <th scope="col">Request A</th>
                          <th scope="col">Request B</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          <th scope="row">Operation ID</th>
                          <td>{renderValue(left.id)}</td>
                          <td>{renderValue(right.id)}</td>
                        </tr>
                        <tr>
                          <th scope="row">Outcome / status</th>
                          <td>{operationStatus(left).label}</td>
                          <td>{operationStatus(right).label}</td>
                        </tr>
                        <tr>
                          <th scope="row">Execution snapshot</th>
                          <td>{left.execution_step}</td>
                          <td>{right.execution_step}</td>
                        </tr>
                        <tr>
                          <th scope="row">Accepted at</th>
                          <td>
                            <time dateTime={left.accepted_at}>
                              {left.accepted_at}
                            </time>
                          </td>
                          <td>
                            <time dateTime={right.accepted_at}>
                              {right.accepted_at}
                            </time>
                          </td>
                        </tr>
                        <tr>
                          <th scope="row">Finished at</th>
                          <td>{left.finished_at ?? "Not recorded"}</td>
                          <td>{right.finished_at ?? "Not recorded"}</td>
                        </tr>
                        <tr>
                          <th scope="row">
                            Recorded acceptance-to-finish interval
                          </th>
                          <td>{intervalLabel(recordedInterval(left))}</td>
                          <td>{intervalLabel(recordedInterval(right))}</td>
                        </tr>
                        <tr>
                          <th scope="row">Catalog delivery attempts</th>
                          <td>{deliveryAttempts(left)}</td>
                          <td>{deliveryAttempts(right)}</td>
                        </tr>
                        {comparisonReferenceLabels.map(([key, label]) => {
                          const a = comparisonReference(left, first.value, key),
                            b = comparisonReference(right, second.value, key);
                          return (
                            <tr key={key}>
                              <th scope="row">
                                {label}
                                <small>{referenceDifference(a, b)}</small>
                              </th>
                              <td>{renderValue(a, key)}</td>
                              <td>{renderValue(b, key)}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                  <p className="small muted" role="status">
                    {first.loading || second.loading
                      ? "Reading selected-operation references…"
                      : first.error || second.error
                        ? "Some references are unavailable. Missing values are not treated as equal or different."
                        : `Reference reads: A ${dateLabel(first.value?.observed_at ?? null)} · B ${dateLabel(second.value?.observed_at ?? null)}.`}
                  </p>
                  <div className="comparison-actions">
                    <button
                      disabled={!canInspect}
                      onClick={() => onInspect(left)}
                    >
                      Inspect request A
                    </button>
                    <button
                      disabled={!canInspect}
                      onClick={() => onInspect(right)}
                    >
                      Inspect request B
                    </button>
                  </div>
                  <p className="comparison-notice">
                    Intervals include operator holds, dispatch and other waits
                    between recorded catalog timestamps. They are not
                    deployment-only durations. Delivery attempts count catalog
                    handoff attempts, not workflow activity retries. Two
                    selected requests establish no trend, bottleneck, speedup or
                    reliability objective. Source/image changes do not establish
                    changed file contents, effective policies, live image or
                    current health.
                  </p>
                </>
              )}
            </>
          ) : (
            <div className="empty">
              Two different generations are needed. No extra request is created
              to populate this view.
            </div>
          )}
        </div>
      </details>
    </section>
  );
}

import { ArrowDown, RefreshCw } from "lucide-react";
import { dateLabel, duration, operationStatus, versionName } from "./domain";
import type { Operation, Service } from "./domain";
import type { OperationPage } from "./history";

/** Which version a request was about, and who asked for it. */
function origin(o: Operation) {
  if (o.trigger === "database")
    return ` · Version ${versionName(o)}, ${o.chosen_database ? `with the database ${o.chosen_database}` : "without a database"}`;
  if (o.version_of)
    return ` · Back to ${versionName(o)}${o.trigger === "return" ? ", by itself" : ""}`;
  const commit = o.requested_source_commit
    ? ` · Version ${versionName(o)}`
    : "";
  return commit + (o.trigger === "push" ? ", after a push" : "");
}

export function OperationHistory({
  services,
  service,
  page,
  selectedId,
  loading,
  error,
  onService,
  onSelect,
  onRefresh,
  onOlder,
}: {
  services: Service[];
  service?: Service;
  page: OperationPage | null;
  selectedId?: string;
  loading: boolean;
  error: string;
  onService: (service: Service) => void;
  onSelect: (operation: Operation) => void;
  onRefresh: () => void;
  onOlder: () => void;
}) {
  return (
    <section
      className="panel operation-history"
      aria-label="Service operation history"
    >
      <div className="panel-head">
        <div>
          <h2>Service operation history</h2>
        </div>
        <button
          className="mode-toggle"
          onClick={onRefresh}
          disabled={loading || !service}
        >
          <RefreshCw size={14} />
          {loading ? "Loading…" : "Refresh history"}
        </button>
      </div>
      <div className="history-tools">
        <label>
          Service{" "}
          <select
            aria-label="History service"
            value={service?.id ?? ""}
            onChange={(e) => {
              const s = services.find((s) => s.id === e.target.value);
              if (s) onService(s);
            }}
          >
            {!services.length && (
              <option value="">No services available</option>
            )}
            {services.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </label>
        <small className="muted">
          Newest generation first · Newest page observed{" "}
          {dateLabel(page?.observed_at ?? null)}
        </small>
      </div>
      {error && (
        <p className="history-error" role="alert">
          {error}{" "}
          {page
            ? "Last loaded records are retained."
            : "No history is displayed."}
        </p>
      )}
      <div className="events">
        {page?.items.map((o) => (
          <button
            key={o.id}
            className={
              "event history-row " + (o.id === selectedId ? "selected-row" : "")
            }
            aria-pressed={o.id === selectedId}
            onClick={() => onSelect(o)}
          >
            <span className="history-generation">g{o.generation}</span>
            <span>
              <strong>
                {o.kind}{" "}
                {o.generation === service?.generation
                  ? "· Current"
                  : "· Earlier operation"}
              </strong>
              <span>
                {dateLabel(o.accepted_at)} · Recorded interval: {duration(o)}
                {origin(o)}
                {o.proposed_by && ` · Proposed by ${o.proposed_by}`}
              </span>
            </span>
            <span className={"badge " + operationStatus(o).tone}>
              {operationStatus(o).label}
            </span>
          </button>
        ))}
        {!page?.items.length && (
          <div className="empty">
            {loading
              ? "Loading recorded operations…"
              : "No operation snapshots loaded."}
          </div>
        )}
      </div>
      {page?.next_before_generation !== null && page && (
        <div className="history-more">
          <button
            className="mode-toggle"
            disabled={loading || page.items.length >= 200}
            onClick={onOlder}
          >
            <ArrowDown size={14} />
            Load older operations
          </button>
          {page.items.length >= 200 && (
            <small>
              200 records loaded. Refresh to start a new viewing window.
            </small>
          )}
        </div>
      )}
      <p className="panel-foot">
        Stored operation snapshots, up to 200 per viewing window. Reviewed
        workflow events appear separately in the timeline when available.
        Recorded replay is available only for reviewed saved workflow events.
        Selecting an earlier operation does not change the service.
      </p>
    </section>
  );
}

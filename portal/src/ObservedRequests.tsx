import { ArrowUpRight } from "lucide-react";
import { dateLabel, operationStatus } from "./domain";
import type { Operation, Service } from "./domain";
import { loadedRequests, matchesRequest } from "./controlCenter";
import type { RequestFilter } from "./controlCenter";

export function ObservedRequests({
  services,
  operations,
  filter,
  onFilter,
  onSelect,
  demo = false,
}: {
  services: Service[];
  operations: Operation[];
  filter: RequestFilter;
  onFilter: (filter: RequestFilter) => void;
  onSelect: (service: Service) => void;
  demo?: boolean;
}) {
  const loaded = loadedRequests(services, operations),
    shown = loaded.filter((o) => matchesRequest(o, filter));
  return (
    <section
      className="panel observed-requests"
      aria-label="Loaded current requests"
    >
      <div className="panel-head">
        <div>
          <span className="eyebrow">OBSERVED REQUESTS</span>
          <h2>{demo ? "Demo current requests" : "Loaded current requests"}</h2>
        </div>
        <select
          aria-label="Loaded request filter"
          value={filter}
          onChange={(e) => onFilter(e.target.value as RequestFilter)}
        >
          <option value="all">All loaded</option>
          <option value="operator">Awaiting operator</option>
          <option value="attention">Needs attention</option>
        </select>
      </div>
      <p className="panel-foot">
        {demo && "Illustrative demo records. "}
        {loaded.length} current request snapshots loaded for {services.length}{" "}
        services on this catalog page. Other services may have unread requests.
        This is not a global request feed.
      </p>
      <div className="events">
        {shown.map((o) => {
          const service = services.find((s) => s.id === o.service_id)!;
          const status = operationStatus(o);
          return (
            <button
              key={o.id}
              className="event"
              onClick={() => onSelect(service)}
            >
              <span className={"event-dot " + status.tone} />
              <span>
                <strong>
                  {service.name} · {o.kind} · g{o.generation}
                </strong>
                <span>Accepted {dateLabel(o.accepted_at)}</span>
              </span>
              <span className={"badge " + status.tone}>{status.label}</span>
              <ArrowUpRight size={14} />
            </button>
          );
        })}
        {!shown.length && (
          <p className="empty">
            No matching loaded request snapshots. This does not establish that
            the team has no matching requests.
          </p>
        )}
      </div>
    </section>
  );
}

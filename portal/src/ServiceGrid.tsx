import { ArrowRight, Plus } from "lucide-react";
import { dateLabel, operationStatus } from "./domain";
import type { Operation, Service, Status } from "./domain";
import { templateTitle } from "./templates";
import type { Template } from "./templates";
import { Badge, StepGlyph } from "./ui";

export function ServiceGrid({
  services,
  operations,
  selected,
  recorded,
  demo,
  connected,
  mayCreate,
  error,
  templates,
  statesFor,
  onOpen,
  onNew,
  onConnect,
  paging,
}: {
  services: Service[];
  operations: Operation[];
  selected?: string;
  recorded: boolean;
  demo: boolean;
  connected: boolean;
  mayCreate: boolean;
  error: string;
  templates: Template[];
  /** One entry for each step that the current request has. */
  statesFor: (service: Service, operation: Operation | null) => Status[];
  onOpen: (service: Service) => void;
  onNew: () => void;
  onConnect: () => void;
  paging: { page: number; onPrevious?: () => void; onNext?: () => void } | null;
}) {
  return (
    <section className="services" aria-label="Services">
      {services.length > 0 && (
        <ul className="service-grid">
          {services.map((s) => {
            const current =
              operations.find(
                (x) => x.service_id === s.id && x.generation === s.generation,
              ) ?? null;
            const status = current
              ? operationStatus(current)
              : { label: "Select to inspect", tone: "unknown" as Status };
            return (
              <li key={s.id}>
                <button
                  className={
                    "service-card" + (s.id === selected ? " selected" : "")
                  }
                  onClick={() => onOpen(s)}
                >
                  <span className="card-line">
                    <span>
                      {s.team} / {templateTitle(s.template, templates)}
                    </span>
                    <span>Generation {s.generation}</span>
                  </span>
                  <strong>{s.name}</strong>
                  <StepGlyph states={statesFor(s, current)} />
                  <span className="card-line">
                    <Badge tone={status.tone}>{status.label}</Badge>
                    <span>{recorded ? "AWS (recorded)" : "Development"}</span>
                  </span>
                  <span className="card-health">
                    {s.observed_health && s.observed_at
                      ? `${recorded ? "Recorded" : "Last seen"} ${s.observed_health}, ${dateLabel(s.observed_at)}`
                      : "No health observation"}
                    {s.desired_state === "absent" && " · Absence requested"}
                  </span>
                </button>
              </li>
            );
          })}
          {mayCreate && (
            <li>
              <button className="service-card new" onClick={onNew}>
                <Plus size={30} strokeWidth={1.2} />
                <strong>New service</strong>
                <span className="card-health">
                  {templates.length > 1
                    ? `Choose from ${templates.length} kinds`
                    : "Start with the web service"}
                </span>
              </button>
            </li>
          )}
        </ul>
      )}
      {!services.length && (
        <div className="empty">
          <h2>
            {demo
              ? "Your services will appear here"
              : connected
                ? "No services yet"
                : "Connect your team workspace"}
          </h2>
          <p>
            {error ||
              "Choose what you need, answer a few questions and send the request."}
          </p>
          {!connected || mayCreate ? (
            <button
              className="primary"
              onClick={demo || connected ? onNew : onConnect}
            >
              {demo
                ? "Create a demo service"
                : connected
                  ? "Create your first service"
                  : "Connect workspace"}
              <ArrowRight size={16} />
            </button>
          ) : (
            <p className="small muted">
              Read-only access. A team writer can submit a service request.
            </p>
          )}
        </div>
      )}
      {paging && (
        <div className="pagination">
          <span>
            Page {paging.page}, {services.length}{" "}
            {services.length === 1 ? "service" : "services"} loaded
          </span>
          <button disabled={!paging.onPrevious} onClick={paging.onPrevious}>
            Previous
          </button>
          <button disabled={!paging.onNext} onClick={paging.onNext}>
            Next
          </button>
        </div>
      )}
    </section>
  );
}

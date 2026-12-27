import { useRef, useState } from "react";
import {
  Archive as ArchiveIcon,
  ArrowRight,
  CircleArrowUp,
  Plus,
  Trash2,
} from "lucide-react";
import { isCancellable, isGone, operationStatus } from "./domain";
import type { Operation, Service, Status } from "./domain";
import { currentHealth, healthLine } from "./health";
import { ServiceArchive } from "./ServiceArchive";
import type { Archive } from "./ServiceArchive";
import { CostLine } from "./SpendingPage";
import type { Spending } from "./spending";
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
  spending,
  archive,
  statesFor,
  mayRelease,
  mayDelete,
  onOpen,
  onNew,
  onRelease,
  onDelete,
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
  /** Missing as long as nobody knows what the services cost. */
  spending?: Spending | null;
  /** Missing where nothing can be moved. */
  archive?: Archive;
  /** One entry for each step that the current request has. */
  statesFor: (service: Service, operation: Operation | null) => Status[];
  mayRelease: (service: Service, operation: Operation | null) => boolean;
  mayDelete: (service: Service, operation: Operation | null) => boolean;
  onOpen: (service: Service) => void;
  onNew: () => void;
  onRelease: (service: Service) => void;
  onDelete: (service: Service) => void;
  onConnect: () => void;
  paging: { page: number; onPrevious?: () => void; onNext?: () => void } | null;
}) {
  const [showDeleted, setShowDeleted] = useState(false);
  const fold = useRef<HTMLDetailsElement>(null);
  const latest = (s: Service) =>
    operations.find(
      (x) => x.service_id === s.id && x.generation === s.generation,
    ) ?? null;
  const gone = services.filter((s) => isGone(latest(s)));
  const cancelled = gone.some((s) => latest(s)?.state === "cancelled");
  const movable = gone.filter((s) => archive?.may(s));
  /** The button goes with the service, so whoever uses a keyboard goes on where it is now. */
  const move = (chosen: Service[]) =>
    archive
      ?.onMove(chosen, true)
      .then(() => fold.current?.querySelector("summary")?.focus());
  const shown = showDeleted
    ? services
    : services.filter((s) => !gone.includes(s));
  return (
    <section className="services" aria-label="Services">
      {services.length > 0 && (
        <ul className="service-grid">
          {shown.map((s) => {
            const current = latest(s);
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
                  </span>
                  <strong>{s.name}</strong>
                  <StepGlyph states={statesFor(s, current)} />
                  <span className="card-line">
                    <Badge tone={status.tone}>{status.label}</Badge>
                    <span>
                      {recorded && "AWS (recorded) · "}Generation {s.generation}
                    </span>
                  </span>
                  <span
                    className={
                      "card-health " + (currentHealth(s)?.tone ?? "recorded")
                    }
                  >
                    {healthLine(s, recorded)}
                  </span>
                  {spending && (
                    <span className="card-health">
                      <CostLine spending={spending} service={s.id} />
                    </span>
                  )}
                </button>
                <div className="card-actions">
                  {movable.includes(s) && (
                    <button
                      className="icon-btn release"
                      aria-label={`Archive ${s.name}`}
                      title={`Archive ${s.name}`}
                      disabled={archive!.busy}
                      onClick={() => move([s])}
                    >
                      <ArchiveIcon size={18} strokeWidth={1.7} />
                    </button>
                  )}
                  {mayRelease(s, current) && (
                    <button
                      className="icon-btn release"
                      aria-label={`Release ${s.name}`}
                      title={`Release ${s.name}`}
                      onClick={() => onRelease(s)}
                    >
                      <CircleArrowUp size={19} strokeWidth={1.7} />
                    </button>
                  )}
                  {mayDelete(s, current) && (
                    <button
                      className="icon-btn delete"
                      aria-label={`${isCancellable(current) ? "Cancel" : "Delete"} ${s.name}`}
                      title={`${isCancellable(current) ? "Cancel" : "Delete"} ${s.name}`}
                      onClick={() => onDelete(s)}
                    >
                      <Trash2 size={18} strokeWidth={1.7} />
                    </button>
                  )}
                </div>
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
      {gone.length > 0 && (
        <p className="deleted-note">
          {gone.length} {cancelled ? "deleted or cancelled" : "deleted"}{" "}
          {gone.length === 1 ? "service" : "services"}.{" "}
          <button
            className="link"
            aria-expanded={showDeleted}
            onClick={() => setShowDeleted(!showDeleted)}
          >
            {showDeleted ? "Hide" : "Show"}
          </button>
          {movable.length > 0 && (
            <button
              className="link"
              disabled={archive!.busy}
              onClick={() => move(movable)}
            >
              Move {movable.length === 1 ? "it" : "all"} to the archive
            </button>
          )}
        </p>
      )}
      {!services.length && (
        <div className="empty">
          <h2>
            {demo
              ? "Your services will appear here"
              : connected
                ? "No services right now"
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
                  ? "Create a service"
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
      {archive && (
        <ServiceArchive archive={archive} templates={templates} fold={fold} />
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

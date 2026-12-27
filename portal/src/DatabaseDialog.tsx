import { useState } from "react";
import type { Service } from "./domain";
import { DATABASE } from "./templates";
import { Badge, Modal } from "./ui";

/** The databases of the same team that are ready. Only these can be chosen, and the catalog checks it again. */
export const readyDatabases = (services: Service[], team: string) =>
  services.filter(
    (s) =>
      s.template === DATABASE &&
      s.team === team &&
      s.desired_state === "present" &&
      s.observed_health === "healthy",
  );

const others = (names: string[]) =>
  names.length ? `Also used by ${names.join(", ")}` : "No app uses it yet";

/** Which database an app uses, or that it uses none. Either way its running version is started once more. */
export function DatabaseDialog({
  service,
  databases,
  demo = false,
  busy,
  error,
  allowed,
  onClose,
  onNew,
  onChoose,
}: {
  service: Service;
  databases: Service[];
  demo?: boolean;
  busy: boolean;
  error: string;
  allowed: boolean;
  onClose: () => void;
  /** To the form for a new service. A team without a database needs one first. */
  onNew: () => void;
  onChoose: (database: string | null) => void;
}) {
  const now = service.database?.id ?? "";
  // With only one database and none in use, there is no doubt what somebody came for.
  const [chosen, setChosen] = useState(
    now || (databases.length === 1 ? databases[0].id : ""),
  );
  const choices = databases.map((d) => ({
    id: d.id,
    name: d.name,
    note: others(
      (d.used_by ?? []).filter((a) => a.id !== service.id).map((a) => a.name),
    ),
  }));
  return (
    <Modal
      title={`The database of ${service.name}`}
      onClose={() => !busy && onClose()}
    >
      <form
        className="confirm-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (allowed && !busy && chosen !== now) onChoose(chosen || null);
        }}
      >
        {demo && (
          <Badge tone="waiting">Demo, nothing leaves this browser</Badge>
        )}
        {databases.length || now ? (
          <>
            <p>
              The app gets a user and a database of its own there and finds the
              address in <code>DATABASE_URL</code>. Its running version is
              started once more. If it is not healthy then, the one from before
              comes back by itself.
            </p>
            <fieldset className="choices" disabled={busy}>
              <legend>Use</legend>
              {choices.map((choice) => (
                <label key={choice.id}>
                  <input
                    type="radio"
                    name="database"
                    checked={chosen === choice.id}
                    onChange={() => setChosen(choice.id)}
                  />
                  <span>
                    <strong>{choice.name}</strong>
                    <small>{choice.note}</small>
                  </span>
                </label>
              ))}
              <label>
                <input
                  type="radio"
                  name="database"
                  checked={chosen === ""}
                  onChange={() => setChosen("")}
                />
                <span>
                  <strong>No database</strong>
                  <small>
                    {now
                      ? "Its user is locked. Its data stays there, and it is found again if you come back"
                      : "As it is now"}
                  </small>
                </span>
              </label>
            </fieldset>
          </>
        ) : (
          <p>
            Your team has no database that is ready. Create a PostgreSQL
            database first. Several apps can share it.
          </p>
        )}
        {error && (
          <div className="form-error" role="alert">
            {error}
          </div>
        )}
        <div className="modal-actions">
          <button type="button" onClick={onClose} disabled={busy}>
            Close
          </button>
          {databases.length || now ? (
            <button
              className="primary"
              disabled={busy || !allowed || chosen === now}
            >
              {busy
                ? "Saving…"
                : chosen
                  ? "Use this database"
                  : "Use no database"}
            </button>
          ) : (
            <button type="button" className="primary" onClick={onNew}>
              New service
            </button>
          )}
        </div>
      </form>
    </Modal>
  );
}

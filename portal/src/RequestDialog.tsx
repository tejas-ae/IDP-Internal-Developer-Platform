import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Info } from "lucide-react";
import type { PendingRequest } from "./api";
import { validCommit, validName } from "./domain";
import type { Service } from "./domain";
import { TemplateMark } from "./TemplateMark";
import {
  costText,
  isApplication,
  readSetting,
  readSettings,
  settingText,
  startingDraft,
  templateTitle,
} from "./templates";
import type { Draft, Settings, Template, TemplateInput } from "./templates";
import { Badge, Modal } from "./ui";

export type RequestKind = "new" | "release" | "delete";
export type RequestDraft = {
  name: string;
  team: string;
  template: string;
  settings: Settings;
  commit: string;
};
const titles: Record<RequestKind, string> = {
  new: "Create a service",
  release: "Request a release",
  delete: "Request service deletion",
};

/** One field of the form. The template describes it, so a new kind needs no code here. */
function SettingField({
  field,
  draft,
  onChange,
}: {
  field: TemplateInput;
  draft: Draft;
  onChange: (value: string | boolean) => void;
}) {
  const value = draft[field.name];
  if (field.type === "switch")
    return (
      <label className="switch">
        <input
          type="checkbox"
          checked={value === true}
          onChange={(e) => onChange(e.target.checked)}
        />
        {field.label}
      </label>
    );
  return (
    <label>
      {field.label}
      {field.type === "choice" ? (
        <select value={`${value}`} onChange={(e) => onChange(e.target.value)}>
          {field.options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      ) : (
        <>
          <input
            inputMode="numeric"
            maxLength={7}
            value={`${value}`}
            aria-invalid={readSetting(field, draft) === null}
            onChange={(e) => onChange(e.target.value)}
          />
          <small>
            {field.min} to {field.max} {field.unit}
          </small>
        </>
      )}
    </label>
  );
}

export function RequestDialog({
  kind,
  demo,
  service,
  templates,
  teams,
  pending,
  busy,
  error,
  maySubmit,
  onClose,
  onSubmit,
}: {
  kind: RequestKind;
  demo: boolean;
  service?: Service;
  templates: Template[];
  /** The teams for which this person may ask. */
  teams: string[];
  pending: PendingRequest | null;
  busy: boolean;
  error: string;
  maySubmit: (team: string) => boolean;
  onClose: () => void;
  onSubmit: (request: RequestDraft) => void;
}) {
  const [step, setStep] = useState(0);
  const [template, setTemplate] = useState<Template | null>(null);
  const [draft, setDraft] = useState<Draft>({});
  const [name, setName] = useState("");
  const [chosenTeam, setTeam] = useState("");
  const [commit, setCommit] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Each step replaces the last one, so the keyboard continues at its beginning.
    body.current?.querySelector<HTMLElement>("[data-first]")?.focus();
  }, [step]);
  // A membership can end while the form is open.
  const team = teams.includes(chosenTeam) ? chosenTeam : (teams[0] ?? "");
  const settings = template && readSettings(template, draft);
  const creating = kind === "new" && !pending;
  const configured = !!settings && validName(name) && !!team;
  const ready =
    !!pending ||
    (kind === "new"
      ? configured
      : kind === "release"
        ? validCommit(commit)
        : confirmation === service?.name);
  const removal =
    service &&
    !isApplication(service.template) &&
    templates.find((t) => t.name === service.template)?.removal;
  function choose(next: Template) {
    if (next.name !== template?.name) setDraft(startingDraft(next));
    setTemplate(next);
    setStep(1);
  }
  return (
    <Modal title={titles[kind]} onClose={() => !busy && onClose()}>
      <div className="form-mode">
        {demo ? (
          <Badge tone="waiting">Demo, nothing leaves this browser</Badge>
        ) : (
          <Badge tone="active">Live request</Badge>
        )}
      </div>
      <div ref={body}>
        {pending ? (
          <div className="pending-notice">
            <Info size={19} />
            <div>
              <strong>Previous request retained</strong>
              <p>
                {pending.label} · {pending.method}. Retrying uses the same
                immutable inputs and request key.
              </p>
              <code>{pending.key}</code>
            </div>
          </div>
        ) : kind === "new" ? (
          <>
            <ol className="wizard-steps" aria-label="Progress">
              {["Template", "Configure", "Review"].map((label, i) => (
                <li
                  key={label}
                  className={step === i ? "current" : ""}
                  aria-current={step === i ? "step" : undefined}
                >
                  {step > i ? <Check size={12} aria-label="Done" /> : i + 1}
                  <b>{label}</b>
                </li>
              ))}
            </ol>
            {step === 0 || !template ? (
              <ul className="template-list" aria-label="Kinds of services">
                {templates.map((t, i) => (
                  <li key={t.name}>
                    <button
                      className="template-choice"
                      data-first={i === 0 ? "" : undefined}
                      onClick={() => choose(t)}
                    >
                      <TemplateMark name={t.name} />
                      <span>
                        <strong>{t.title}</strong>
                        <span>{t.summary}</span>
                        <small>{t.cost}</small>
                      </span>
                      <ArrowRight size={18} strokeWidth={1.6} />
                    </button>
                  </li>
                ))}
              </ul>
            ) : step === 1 ? (
              <div className="form-fields">
                <p className="chosen-template">
                  <TemplateMark name={template.name} />
                  <strong>{template.title}</strong>
                </p>
                <label>
                  Service name
                  <input
                    data-first=""
                    value={name}
                    onChange={(e) =>
                      setName(e.target.value.trim().toLowerCase())
                    }
                    placeholder="e.g. inventory"
                    maxLength={40}
                  />
                  <small>
                    2 to 40 lowercase letters, digits or hyphens. Start with a
                    letter.
                  </small>
                </label>
                <label>
                  Owner team
                  <select
                    value={team}
                    onChange={(e) => setTeam(e.target.value)}
                  >
                    {teams.map((slug) => (
                      <option key={slug}>{slug}</option>
                    ))}
                  </select>
                </label>
                {template.inputs.map((field) => (
                  <SettingField
                    key={field.name}
                    field={field}
                    draft={draft}
                    onChange={(value) =>
                      setDraft((all) => ({ ...all, [field.name]: value }))
                    }
                  />
                ))}
                <p className="form-cost" aria-live="polite">
                  {costText(template, settings)}
                </p>
              </div>
            ) : (
              <div className="review">
                <h3 tabIndex={-1} data-first="">
                  Review your request
                </h3>
                <dl>
                  <dt>Service</dt>
                  <dd>{template.title}</dd>
                  <dt>Name</dt>
                  <dd>{name}</dd>
                  <dt>Team</dt>
                  <dd>{team}</dd>
                  <dt>Environment</dt>
                  <dd>Development</dd>
                  {settings &&
                    template.inputs.map((field) => (
                      <div key={field.name}>
                        <dt>{field.label}</dt>
                        <dd>{settingText(field, settings[field.name])}</dd>
                      </div>
                    ))}
                  <dt>Cost</dt>
                  <dd>{costText(template, settings)}</dd>
                  <dt>When you remove it</dt>
                  <dd>{template.removal}</dd>
                </dl>
                <p>
                  This saves your request. Nothing is created before its exact
                  plan has been checked.
                </p>
              </div>
            )}
          </>
        ) : kind === "release" ? (
          <div className="form-fields">
            <p>
              Release <strong>{service?.name}</strong> from generation{" "}
              {service?.generation}. The executor may remain held after
              acceptance.
            </p>
            <label>
              Source commit
              <input
                data-first=""
                value={commit}
                onChange={(e) => setCommit(e.target.value.trim())}
                placeholder="Full 40-character lowercase commit"
                maxLength={40}
              />
            </label>
          </div>
        ) : (
          <div className="form-fields">
            <div className="pending-notice">
              <Info size={20} />
              <p>
                This requests removal of <strong>{service?.name}</strong>
                {service &&
                  ` (${templateTitle(service.template, templates)})`}. {removal}{" "}
                Acceptance does not establish removal. Shared infrastructure is
                outside this action.
              </p>
            </div>
            <label>
              Type the service name to confirm
              <input
                data-first=""
                value={confirmation}
                onChange={(e) => setConfirmation(e.target.value)}
                placeholder={service?.name}
              />
            </label>
          </div>
        )}
      </div>
      {error && (
        <div className="form-error" role="alert">
          {error}
          {pending && (
            <p>
              The request identity has been retained. Inspect current state
              before creating another request.
            </p>
          )}
        </div>
      )}
      <div className="modal-actions" hidden={creating && step === 0}>
        {creating ? (
          <button onClick={() => setStep(step - 1)} disabled={busy}>
            <ArrowLeft size={14} />
            Back
          </button>
        ) : (
          <button onClick={onClose} disabled={busy}>
            Close
          </button>
        )}
        {creating && step === 1 && (
          <button
            key="continue"
            className="primary"
            disabled={!configured}
            onClick={() => setStep(2)}
          >
            Continue
            <ArrowRight size={14} />
          </button>
        )}
        {(!creating || step === 2) && (
          <button
            key="submit"
            className={kind === "delete" ? "danger" : "primary"}
            disabled={busy || !ready || !maySubmit(team)}
            onClick={() =>
              onSubmit({
                name,
                team,
                template: template?.name ?? "",
                settings: settings ?? {},
                commit,
              })
            }
          >
            {busy
              ? "Submitting…"
              : pending
                ? "Retry exact request"
                : "Submit request"}
            <ArrowRight size={14} />
          </button>
        )}
      </div>
    </Modal>
  );
}

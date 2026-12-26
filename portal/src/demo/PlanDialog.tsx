import { Check, X } from "lucide-react";
import {
  costText,
  readSettings,
  settingText,
  templateResources,
} from "../templates";
import type { Template } from "../templates";
import { Modal } from "../ui";
import type { Run } from "./run";
import { madeUp } from "./script";

/** What an operator reads before anything changes on AWS. In the demo, the visitor is the operator. */
export function PlanDialog({
  run,
  template,
  onApprove,
  onRefuse,
  onClose,
}: {
  run: Run;
  template: Template;
  onApprove: () => void;
  onRefuse: () => void;
  onClose: () => void;
}) {
  const { service, request } = run;
  const removal = request.kind === "delete";
  const addresses = templateResources(service.template);
  const settings = readSettings(
    template,
    Object.fromEntries(
      Object.entries(service.settings).map(([name, value]) => [
        name,
        typeof value === "number" ? `${value}` : value,
      ]),
    ),
  );
  return (
    <Modal
      title={removal ? "Read the plan of the removal" : "Read the plan"}
      onClose={onClose}
    >
      <div className="confirm-form">
        <p>
          You are the operator now. Terraform has written down what it would do
          for <strong>{service.name}</strong>. Nothing has changed yet, and only
          exactly this plan can be approved.
        </p>
        <ul className={"plan" + (removal ? " removal" : "")}>
          {addresses.map((address) => (
            <li key={address}>
              <b aria-hidden="true">{removal ? "-" : "+"}</b>
              <code>{address}</code>
              <span>{removal ? "delete" : "create"}</span>
            </li>
          ))}
        </ul>
        <dl className="facts">
          {template.inputs.map((field) => (
            <div key={field.name}>
              <dt>{field.label}</dt>
              <dd>{settingText(field, service.settings[field.name])}</dd>
            </div>
          ))}
          <div>
            <dt>{removal ? "What happens to the data" : "Cost"}</dt>
            <dd>{removal ? template.removal : costText(template, settings)}</dd>
          </div>
          <div>
            <dt>Checksum</dt>
            <dd>
              <code>{madeUp(`plan ${request.id}`, 16)}</code>
            </dd>
          </div>
        </dl>
        <div className="modal-actions">
          {removal ? (
            <button onClick={onClose}>Not now</button>
          ) : (
            <button onClick={onRefuse}>
              <X size={16} />
              Refuse it
            </button>
          )}
          <button className="primary" autoFocus onClick={onApprove}>
            <Check size={16} />
            Approve this plan
          </button>
        </div>
      </div>
    </Modal>
  );
}

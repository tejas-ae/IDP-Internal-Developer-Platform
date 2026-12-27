import { startsFrom } from "./starts";
import type { Starts } from "./starts";

/** Every kind of service is a folder under templates/. The form is built from its description. */
type Common = { name: string; label: string; unit?: string };
export type TemplateInput = Common &
  (
    | {
        type: "choice";
        default: string;
        options: { value: string; label: string; monthly?: number }[];
      }
    | {
        type: "number";
        default: number;
        min: number;
        max: number;
        /** Dollars a month for one unit. */
        monthly?: number;
      }
    | { type: "switch"; default: boolean }
    | {
        /** Never free text. The API accepts the same three formats. */
        type: "text";
        format: "repository" | "branch" | "path";
        /** Missing when only the developer can know it. */
        default?: string;
        example?: string;
        /** Whose repositories may be built here. */
        owners?: string[];
      }
  );
export type Template = {
  name: string;
  title: string;
  summary: string;
  cost: string;
  /** Dollars a month that do not depend on the settings. */
  monthly: number;
  removal: string;
  delivery: "application" | "terraform";
  inputs: TemplateInput[];
  /** How many resources an approved plan creates. */
  creates: number;
  /** Whether a request for it starts by itself on this platform. */
  starts: Starts;
};
export type Setting = string | number | boolean;
export type Settings = Record<string, Setting>;
/** What is in the form right now. A number stays text until it is checked. */
export type Draft = Record<string, string | boolean>;

/** The web services are built and deployed. Everything else is finished when Terraform is. */
export const APPLICATION = "python-http";
export const OWN_APP = "own-app";
export const DATABASE = "postgres-database";
const web = [APPLICATION, OWN_APP];
export const isApplication = (template: string) => web.includes(template);
export const isOwnApp = (template?: string) => template === OWN_APP;
const formats = {
  repository:
    /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\/[A-Za-z0-9._-]{1,100}$/,
  branch: /^[A-Za-z0-9](?:[A-Za-z0-9._/-]{0,98}[A-Za-z0-9])?$/,
  path: /^\/[A-Za-z0-9._~/-]{0,99}$/,
};
/** People copy the address of a repository from their browser. */
const cleaned = (value: string) =>
  value
    .trim()
    .replace(/^(https:\/\/)?(www\.)?github\.com\//, "")
    .replace(/\/$/, "")
    .replace(/\.git$/, "");

const text = (value: unknown, limit = 160): value is string =>
  typeof value === "string" && value.length > 0 && value.length <= limit;
const whole = (value: unknown): value is number => Number.isSafeInteger(value);
const money = (value: unknown) =>
  value === undefined ||
  (typeof value === "number" && value >= 0 && value <= 100_000);

export function accepts(field: TemplateInput, value: unknown): boolean {
  if (field.type === "switch") return typeof value === "boolean";
  if (field.type === "text")
    return (
      typeof value === "string" &&
      formats[field.format].test(value) &&
      !/\.\.|\/\/|\.lock$/.test(value) &&
      (!field.owners ||
        field.owners.some(
          (owner) => owner.toLowerCase() === value.split("/")[0].toLowerCase(),
        ))
    );
  if (field.type === "number")
    return whole(value) && value >= field.min && value <= field.max;
  return field.options.some((option) => option.value === value);
}
function normalizeInput(value: unknown): TemplateInput {
  const x = value as TemplateInput | null;
  const known =
    x?.type === "switch" ||
    (x?.type === "number" &&
      whole(x.min) &&
      whole(x.max) &&
      money(x.monthly)) ||
    (x?.type === "choice" &&
      Array.isArray(x.options) &&
      x.options.every(
        (o) => text(o?.value, 60) && text(o.label) && money(o.monthly),
      )) ||
    (x?.type === "text" &&
      Object.hasOwn(formats, x.format) &&
      (x.example === undefined || text(x.example)) &&
      (x.format === "repository") === Array.isArray(x.owners) &&
      (x.owners ?? []).every((owner) => text(owner, 40)));
  if (
    !x ||
    !known ||
    !/^[a-z][a-z0-9_]{0,30}$/.test(x.name) ||
    !text(x.label) ||
    (x.unit !== undefined && !text(x.unit, 40)) ||
    !(x.type === "text" && x.default === undefined
      ? true
      : accepts(x, x.default))
  )
    throw Error("Unsupported template form");
  return x;
}
export function normalizeTemplates(value: unknown): Template[] {
  if (!Array.isArray(value) || value.length > 100)
    throw Error("Unsupported template list");
  const templates = value.map((x): Template => {
    if (
      !/^[a-z][a-z0-9-]{1,39}$/.test(x?.name) ||
      ![x.title, x.summary, x.cost, x.removal].every((v) => text(v)) ||
      x.delivery !== (isApplication(x.name) ? "application" : "terraform") ||
      !Array.isArray(x.inputs) ||
      !whole(x.creates) ||
      typeof x.monthly !== "number" ||
      !money(x.monthly)
    )
      throw Error("Unsupported template");
    const { name, title, summary, cost, monthly, removal, delivery } = x;
    const inputs: TemplateInput[] = x.inputs.map(normalizeInput);
    return {
      name,
      title,
      summary,
      cost,
      monthly,
      removal,
      delivery,
      inputs,
      creates: x.creates,
      starts: startsFrom(x.starts),
    };
  });
  if (new Set(templates.map((t) => t.name)).size !== templates.length)
    throw Error("Repeated template");
  return templates;
}

const files = import.meta.glob<{
  name: string;
  title: string;
  creates: string[];
}>("../../templates/*/template.json", { eager: true, import: "default" });
/** What an approved plan of this kind creates, by its Terraform addresses. */
export const templateResources = (name: string) =>
  Object.values(files).find((file) => file.name === name)?.creates ?? [];
/** The same files that the API reads. The demo uses them, and they give a service its readable name. */
export const bundledTemplates = normalizeTemplates(
  Object.values(files)
    .map((file) => ({ ...file, creates: file.creates.length }))
    .sort((a, b) => {
      const place = (name: string) =>
        isApplication(name) ? web.indexOf(name) : web.length;
      return place(a.name) - place(b.name) || a.title.localeCompare(b.title);
    }),
);
/** Whose repositories may be built is a decision of every real platform. The demo builds nothing, so it takes any. */
export const demoTemplates = bundledTemplates.map((template) => ({
  ...template,
  starts: "by itself" as const,
  inputs: template.inputs.map((field) =>
    field.type === "text" && field.format === "repository"
      ? { ...field, owners: undefined, default: field.example }
      : field,
  ),
}));
/** What every version of the API can create. */
export const webService = bundledTemplates.filter(
  (t) => t.name === APPLICATION,
);

export function templateTitle(name: string, templates: Template[] = []) {
  return (
    [...templates, ...bundledTemplates].find((t) => t.name === name)?.title ??
    name
  );
}
export function startingDraft(template: Template): Draft {
  return Object.fromEntries(
    template.inputs.map((field) => [
      field.name,
      typeof field.default === "number"
        ? `${field.default}`
        : (field.default ?? ""),
    ]),
  );
}
/** One checked value, or null while the form holds something that is not offered. */
export function readSetting(field: TemplateInput, draft: Draft) {
  const raw = draft[field.name];
  const value =
    field.type === "number" && typeof raw === "string"
      ? /^\d{1,7}$/.test(raw.trim())
        ? Number(raw)
        : null
      : field.type === "text" && typeof raw === "string"
        ? field.format === "repository"
          ? cleaned(raw)
          : raw.trim()
        : raw;
  return accepts(field, value) ? (value as Setting) : null;
}
export function readSettings(template: Template, draft: Draft) {
  const settings: Settings = {};
  for (const field of template.inputs) {
    const value = readSetting(field, draft);
    if (value === null) return null;
    settings[field.name] = value;
  }
  return settings;
}
/** What a text field expects, in the words of the person who fills it in. */
export function textHint(field: TemplateInput) {
  if (field.type !== "text") return "";
  if (field.format === "repository")
    return field.owners
      ? `Public, with a Dockerfile at the top. Owner: ${field.owners.join(", ")}`
      : "Any public repository. The demo neither opens nor builds it";
  return field.format === "path"
    ? "It has to answer 200. Begin with /"
    : "The newest commit of this branch is built";
}
export function settingText(field: TemplateInput, value: Setting) {
  if (field.type === "switch") return value ? "Yes" : "No";
  if (field.type === "choice")
    return field.options.find((o) => o.value === value)?.label ?? `${value}`;
  const unit = value === 1 ? field.unit?.replace(/days$/, "day") : field.unit;
  return [value, unit].filter((part) => part !== undefined).join(" ");
}
/** Dollars a month while a service with these settings exists. What is paid by use is not part of it. */
export function priceOf(template: Template, settings: Settings | null) {
  return template.inputs.reduce((total, field) => {
    const value = settings?.[field.name];
    if (field.type === "number")
      return total + Number(value ?? field.default) * (field.monthly ?? 0);
    return field.type === "choice"
      ? total + (field.options.find((o) => o.value === value)?.monthly ?? 0)
      : total;
  }, template.monthly);
}
/** What these settings cost. Where use decides about the price, the sentence of the template stays. */
export function costText(template: Template, settings: Settings | null) {
  const varies = template.inputs.some(
    (field) =>
      (field.type === "number" && field.monthly) ||
      (field.type === "choice" && field.options.some((o) => o.monthly)),
  );
  return settings && varies
    ? `About $${Math.round(priceOf(template, settings))} a month with these settings`
    : template.cost;
}

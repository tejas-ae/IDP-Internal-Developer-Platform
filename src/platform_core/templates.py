"""Every kind of service is a folder under templates/: a form, a Terraform file and a list of what it may create.

A new kind needs a new folder and a review, but no change in the platform.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from platform_core.runner_contract import Rejected

APPLICATION = "python-http"
OWN_APP = "own-app"
# Both are built on GitHub, delivered with Argo CD and get a load balancer. Everything else is Terraform.
WEB = (APPLICATION, OWN_APP)
NAME = r"[a-z][a-z0-9-]{1,39}"
FIELD = r"[a-z][a-z0-9_]{0,30}"
ADDRESS = r"aws_[a-z0-9_]+\.[a-z][a-z0-9_]*"
# The platform sets these itself. A form must not offer them.
RESERVED = {"account_id", "service_id"}
FILES = ("template.json", "main.tf", ".terraform.lock.hcl")
OWNER_TAGS = {"Project": "idp", "ManagedBy": "terraform"}
# Text is never free. Each format allows only what the programs behind it can take literally.
FORMATS = {
    "repository": r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9._-]{1,100}",
    "branch": r"[A-Za-z0-9](?:[A-Za-z0-9._/-]{0,98}[A-Za-z0-9])?",
    "path": r"/[A-Za-z0-9._~/-]{0,99}",
}


@dataclass(frozen=True)
class Template:
    name: str
    title: str
    summary: str
    cost: str
    monthly: float
    removal: str
    delivery: str
    inputs: tuple
    creates: frozenset
    reads: frozenset
    outputs: tuple
    folder: Path

    def public(self) -> dict:
        """What a developer sees before asking for one."""
        return {
            "name": self.name,
            "title": self.title,
            "summary": self.summary,
            "cost": self.cost,
            "monthly": self.monthly,
            "removal": self.removal,
            "delivery": self.delivery,
            "inputs": list(self.inputs),
            "creates": len(self.creates),
        }

    def price(self, values: dict) -> float:
        """Dollars a month while the service exists. What is paid by use is not part of it."""
        total = self.monthly
        for field in self.inputs:
            value = values.get(field["name"], field.get("default"))
            if field["type"] == "number":
                total += value * field.get("monthly", 0)
            elif field["type"] == "choice":
                prices = {option["value"]: option.get("monthly", 0) for option in field["options"]}
                # A size that is not offered any more counts like the largest one.
                total += prices.get(value, max(prices.values()))
        return round(total, 2)

    def digest(self) -> str:
        """Changes with every file that decides what this template creates."""
        files = {name: hashlib.sha256((self.folder / name).read_bytes()).hexdigest() for name in FILES}
        return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def _require(condition, reason):
    if not condition:
        raise Rejected(reason)


def _text(value, limit=160):
    return isinstance(value, str) and 0 < len(value) <= limit


def _money(value):
    return type(value) in {int, float} and 0 <= value <= 100_000


def _field(field):
    _require(isinstance(field, dict), "template_input")
    kind = field.get("type")
    own = {
        "choice": {"options"},
        "number": {"min", "max", "monthly"},
        "switch": set(),
        "text": {"format", "owners", "example"},
    }
    allowed = {"name", "label", "type", "default", "unit"} | own.get(kind, set())
    _require(
        kind in own
        and set(field) <= allowed
        and isinstance(field.get("name"), str)
        and re.fullmatch(FIELD, field["name"])
        and field["name"] not in RESERVED
        and _text(field.get("label"))
        and ("unit" not in field or _text(field["unit"], 40)),
        "template_input",
    )
    if kind == "choice":
        options = field.get("options")
        _require(
            isinstance(options, list)
            and options
            and all(
                isinstance(o, dict)
                and set(o) in ({"value", "label"}, {"value", "label", "monthly"})
                and _money(o.get("monthly", 0))
                and _text(o["value"], 60)
                and _text(o["label"])
                for o in options
            )
            and len({o["value"] for o in options}) == len(options),
            "template_input_options",
        )
    if kind == "number":
        _require(
            type(field.get("min")) is int
            and type(field.get("max")) is int
            and field["min"] <= field["max"]
            and _money(field.get("monthly", 0)),
            "template_input_range",
        )
    if kind == "text":
        repository = field.get("format") == "repository"
        _require(
            field.get("format") in FORMATS
            and ("example" not in field or accepts(field, field["example"]))
            # Whose code is built and run here is a decision for a review, not for a form.
            and ("owners" in field) == repository
            and (not repository or (isinstance(field["owners"], list) and all(map(_text, field["owners"])))),
            "template_input_format",
        )
    # Only a text may stay without a default. Then the developer has to fill it in.
    _require(
        accepts(field, field["default"]) if "default" in field else kind == "text", "template_input_default"
    )


def cleaned(field, value):
    """People copy the address of a repository from their browser. What is stored is only owner/name."""
    if field["type"] != "text" or not isinstance(value, str):
        return value
    value = value.strip()
    if field["format"] == "repository":
        value = re.sub(r"^(https://)?(www\.)?github\.com/", "", value).removesuffix("/").removesuffix(".git")
    return value


def accepts(field, value) -> bool:
    if field["type"] == "text":
        owners = field.get("owners")
        return (
            isinstance(value, str)
            and re.fullmatch(FORMATS[field["format"]], value) is not None
            # Neither a way out of a folder nor a name that Git itself refuses.
            and ".." not in value
            and "//" not in value
            and not value.endswith(".lock")
            and (owners is None or value.split("/")[0].lower() in {owner.lower() for owner in owners})
        )
    if field["type"] == "switch":
        return type(value) is bool
    if field["type"] == "number":
        return type(value) is int and field["min"] <= value <= field["max"]
    return isinstance(value, str) and value in {option["value"] for option in field["options"]}


def load_template(folder: Path) -> Template:
    data = json.loads((folder / "template.json").read_text())
    texts = ("title", "summary", "cost", "removal")
    lists = ("inputs", "creates", "reads", "outputs")
    _require(
        isinstance(data, dict) and set(data) == {"name", "delivery", "monthly", *texts, *lists},
        "template_description",
    )
    _require(
        isinstance(data["name"], str) and re.fullmatch(NAME, data["name"]) and data["name"] == folder.name,
        "template_name",
    )
    _require(all(_text(data[key]) for key in texts), "template_text")
    _require(_money(data["monthly"]), "template_price")
    _require(all(isinstance(data[key], list) for key in lists), "template_description")
    _require(data["delivery"] == ("application" if data["name"] in WEB else "terraform"), "delivery")
    for field in data["inputs"]:
        _field(field)
        # Terraform gets only choices, numbers and switches.
        _require(field["type"] != "text" or data["delivery"] == "application", "template_input_text")
    _require(len({f["name"] for f in data["inputs"]}) == len(data["inputs"]), "template_input_repeated")
    for key in ("creates", "reads"):
        _require(
            all(isinstance(a, str) and re.fullmatch(ADDRESS, a) for a in data[key])
            and len(set(data[key])) == len(data[key]),
            "template_addresses",
        )
    _require(
        all(
            isinstance(o, dict)
            and set(o) == {"name", "label"}
            and isinstance(o["name"], str)
            and re.fullmatch(FIELD, o["name"])
            and _text(o["label"])
            for o in data["outputs"]
        ),
        "template_outputs",
    )
    _require(bool(data["creates"]) == (data["delivery"] == "terraform"), "template_creates_nothing")
    return Template(
        **{key: data[key] for key in ("name", "delivery", "monthly", *texts)},
        inputs=tuple(data["inputs"]),
        outputs=tuple(data["outputs"]),
        creates=frozenset(data["creates"]),
        reads=frozenset(data["reads"]),
        folder=folder,
    )


def load_templates(root: Path) -> dict[str, Template]:
    folders = sorted(p.parent for p in (Path(root) / "templates").glob("*/template.json"))
    found = {folder.name: load_template(folder) for folder in folders}
    _require(APPLICATION in found, "application_template_missing")
    # The web services come first, everything else in the order of its title.
    names = sorted(found, key=lambda name: (WEB.index(name) if name in WEB else len(WEB), found[name].title))
    return {name: found[name] for name in names}


def check_inputs(template: Template, values: dict) -> dict:
    """The complete, checked choices for one request. Nothing outside the form gets through."""
    fields = {field["name"]: field for field in template.inputs}
    unknown = set(values) - set(fields)
    if unknown:
        raise Rejected(f"{template.title} has no setting called {sorted(unknown)[0]}")
    chosen = {name: cleaned(field, values.get(name, field.get("default"))) for name, field in fields.items()}
    for name, field in fields.items():
        if chosen[name] is None:
            raise Rejected(f"{field['label']}: please fill this in")
        if not accepts(field, chosen[name]):
            raise Rejected(f"{field['label']}: {_refused(field)}")
    return chosen


def _refused(field):
    if field["type"] != "text":
        return "this value is not offered"
    if field["format"] == "repository":
        return f"use owner/name. This platform builds only repositories of {', '.join(field['owners'])}"
    return "use letters, digits and - _ . /" + (", with / in front" if field["format"] == "path" else "")


def validate_template_plan(plan: dict, template: Template, variables: dict, mode: str) -> list[dict]:
    """Accept a plan only if it creates, or removes, exactly what the template lists.

    Part of it may already be done, so a stopped apply can be planned again.
    """
    _require(
        mode in {"create", "delete"}
        and plan.get("terraform_version") == "1.15.8"
        and not plan.get("errored")
        and plan.get("complete") is not False,
        "template_plan_version_or_completeness",
    )
    _require(
        {name: value["value"] for name, value in plan.get("variables", {}).items()} == variables,
        "template_plan_variables",
    )
    module = plan.get("configuration", {}).get("root_module", {})
    providers = plan.get("configuration", {}).get("provider_config", {})
    _require(
        not module.get("module_calls")
        and {provider.get("name") for provider in providers.values()} == {"aws"}
        and not any(resource.get("provisioners") for resource in module.get("resources", [])),
        "template_plan_runs_something_else",
    )
    managed, changes = set(), []
    for row in plan.get("resource_changes", []):
        address, change = row["address"], row["change"]
        if row.get("mode") == "data":
            _require(
                address.removeprefix("data.") in template.reads
                and change["actions"] in [["read"], ["no-op"]],
                "template_plan_reads_something_else",
            )
            continue
        _require(address in template.creates and address not in managed, "template_plan_addresses")
        # A resource that failed while it was created is made again. Nobody has used it yet.
        half_made = (
            mode == "create"
            and change["actions"] == ["delete", "create"]
            and row.get("action_reason") == "replace_because_tainted"
        )
        _require(change["actions"] in [[mode], ["no-op"]] or half_made, "template_plan_update_or_replacement")
        managed.add(address)
        values = change["before" if mode == "delete" else "after"] or {}
        if "tags_all" in values:
            tags = values["tags_all"] or {}
            _require(
                tags.items() >= {**OWNER_TAGS, "ServiceId": variables["service_id"]}.items(),
                "template_plan_ownership",
            )
        changes.append({"address": address, "actions": change["actions"]})
    # A removal may find less than everything, because an earlier one was interrupted. Never more.
    _require(
        managed == template.creates if mode == "create" else managed <= template.creates,
        "template_plan_addresses",
    )
    return changes


def shown_outputs(template: Template, outputs: dict) -> list[dict]:
    """The results that a developer may see. Terraform marks secrets, and those never leave the state."""
    shown = []
    for output in template.outputs:
        found = outputs.get(output["name"], {})
        value = found.get("value")
        _require(found.get("sensitive") is False and _text(value, 400), "template_output")
        shown.append({"name": output["name"], "label": output["label"], "value": value})
    return shown

"""Project catalog references without serving raw worker results or arbitrary links."""

import re
from datetime import UTC, datetime

from platform_core.own_app import source_url
from platform_core.templates import FORMATS

SOURCE_REPOSITORY = "https://github.com/tejas-ae/IDP-Internal-Developer-Platform"
ADDRESS = re.compile(r"(http://[a-z0-9-]+(\.[a-z0-9-]+)*(:[0-9]{1,5})?)" + FORMATS["path"])


def recorded_steps(
    kind: str | None, state: str | None, run: str | None, result: dict | None, tested: bool = False
) -> list[int]:
    """The steps of a web service request for which the catalog keeps a fact of its own.

    Each step has one source, and nothing is concluded from the steps next to it. A finished result
    names what the catalog compared before it accepted the end of the request. `tested` says that the
    build of an own app is on record, long before anything of it runs in the cloud.
    """
    result = result if isinstance(result, dict) else {}
    verified = state == "succeeded" and result.get("status") == "verified"
    facts = [
        True,
        run,
        # A web service answered at its own load balancer. Everything else names the plan that was applied.
        verified and (result.get("environment") == "aws" or result.get("plan_sha256"))
        if kind == "create"
        else state == "succeeded",
        tested or (verified and result.get("image_digest") and result.get("git_commit")),
        verified and result.get("application_write_id"),
        state in {"succeeded", "failed", "cancelled"},
    ]
    shown = {"create": (0, 1, 2, 3, 4, 5), "release": (0, 1, 3, 4, 5), "delete": (0, 2, 5)}
    return [step for step in shown.get(kind, ()) if facts[step]]


def operation_evidence(operation: dict) -> dict:
    operation_id = str(operation["id"])
    records = []

    def record(key, label, value, kind, node=None, recorded_at=None, href=None):
        records.append(
            {
                "id": f"{operation_id}:{key}",
                "label": label,
                "value": value,
                "kind": kind,
                "node": node,
                "recorded_at": recorded_at,
                "href": href,
            }
        )

    record("acceptance", "Request acceptance", "accepted", "catalog", 0, operation["accepted_at"])
    # An agent asked, and the person who sent this request said yes. The agent has chosen its name itself.
    if operation.get("proposed_by"):
        record("proposed_by", "Proposed by an agent", operation["proposed_by"], "catalog", 0)
    if operation["finished_at"] and operation["state"] in {"succeeded", "failed", "cancelled"}:
        record("outcome", "Recorded outcome", operation["state"], "catalog", 5, operation["finished_at"])

    result = operation.get("result")
    result = result if isinstance(result, dict) else {}
    # An own app names a commit of the developer's repository, which everybody can read.
    source = operation.get("source")
    own = source_url(source["repository"]) if source else None
    for key, label, value in [
        ("app_source", "Commit of your app", operation.get("requested_source_commit"))
        if own
        else ("requested_source", "Requested application revision", operation.get("requested_source_commit")),
        ("executor_source", "Recorded executor source", result.get("source_commit")),
        ("application_revision", "Recorded application revision", result.get("git_commit")),
        ("image_digest", "Recorded image digest", result.get("image_digest")),
    ]:
        pattern = r"sha256:[a-f0-9]{64}" if key == "image_digest" else r"[a-f0-9]{40}"
        length = 71 if key == "image_digest" else 40
        if not isinstance(value, str) or len(value) != length or not re.fullmatch(pattern, value):
            continue
        repository = {"executor_source": SOURCE_REPOSITORY, "app_source": own}.get(key)
        href = f"{repository}/commit/{value}" if repository else None
        record(key, label, value, "source" if href else "reference", href=href)
    # What a request changes about the database of its app. Every other request keeps what was there.
    if operation.get("changes_database"):
        record("database", "Database", operation.get("chosen_database") or "None any more", "catalog", 0)
    # A request that an operator refused, a release that was closed before it changed anything, or one whose
    # version was not healthy. The release that brought the version from before back names the same reason.
    if (operation["state"], result.get("status")) in {
        ("cancelled", "refused"),
        ("failed", "unchanged"),
        ("failed", "returned"),
    }:
        record("reason", "Reason", result["reason"], "catalog", 5, operation["finished_at"])
    elif operation.get("because"):
        record("reason", "Reason", operation["because"], "catalog", 5, operation["accepted_at"])
    # What a developer needs to use a finished service, such as its bucket name or address.
    outputs = result.get("outputs")
    for output in outputs if isinstance(outputs, list) else []:
        record("output_" + output["name"], output["label"], output["value"], "output", 5)
    # Where a finished web service answers. Only its team can read this record.
    endpoint = result.get("endpoint")
    address = ADDRESS.fullmatch(endpoint) if isinstance(endpoint, str) else None
    if operation["state"] == "succeeded" and address:
        record("output_address", "Address", address[1], "output", 5)

    return {
        "operation_id": operation_id,
        "service_id": str(operation["service_id"]),
        "generation": operation["generation"],
        "observed_at": datetime.now(UTC),
        "coverage": "catalog_summary",
        "records": records,
        "limitations": [
            "Catalog timestamps and recorded references only; intermediate step history is unavailable.",
            "A source link identifies code, not execution or current workload health.",
            "Raw worker results, private logs and external proof artifacts are not served here.",
        ],
    }

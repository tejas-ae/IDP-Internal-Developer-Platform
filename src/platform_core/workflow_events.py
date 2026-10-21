"""Allowlisted events from a reviewed saved history, never a raw payload export."""

import base64
import binascii
import hashlib
import json
import re
from datetime import UTC, datetime

MAX_HISTORY_BYTES = 2_000_000
MAX_HISTORY_EVENTS = 5000
MAX_DISPLAY_EVENTS = 500
ACTIVITIES = {
    "begin_operation_v1": ("Begin operation", 1),
    "prepare_request_v1": ("Prepare request", 1),
    "provision_aws_repository_v1": ("Repository provisioning", 2),
    "reconcile_aws_repository_v1": ("Repository reconciliation", 2),
    "wait_for_deployment_v1": ("Record deployment wait", 4),
    "verify_aws_endpoint_v1": ("Verify endpoint", 5),
    "verify_aws_release_v1": ("Verify release", 5),
}
WORKFLOWS = {"create": "AwsServiceRequestWorkflowV1", "release": "AwsServiceReleaseWorkflowV1"}
WORKFLOW_KINDS = {
    "WORKFLOW_EXECUTION_STARTED": ("workflow_started", "Workflow started", "active", 1),
    "WORKFLOW_EXECUTION_COMPLETED": ("workflow_completed", "Workflow completed", "complete", 5),
    "WORKFLOW_EXECUTION_FAILED": ("workflow_failed", "Workflow failed", "failed", 5),
    "WORKFLOW_EXECUTION_TIMED_OUT": ("workflow_timed_out", "Workflow timed out", "failed", 5),
    "WORKFLOW_EXECUTION_CANCELED": ("workflow_canceled", "Workflow canceled", "unknown", 5),
    "WORKFLOW_EXECUTION_TERMINATED": ("workflow_terminated", "Workflow terminated", "unknown", 5),
}
ACTIVITY_KINDS = {
    "ACTIVITY_TASK_SCHEDULED": ("activity_scheduled", "scheduled", "waiting"),
    "ACTIVITY_TASK_STARTED": ("activity_started", "started", "active"),
    "ACTIVITY_TASK_COMPLETED": ("activity_completed", "completed", "complete"),
    "ACTIVITY_TASK_FAILED": ("activity_failed", "failed", "failed"),
    "ACTIVITY_TASK_TIMED_OUT": ("activity_timed_out", "timed out", "failed"),
    "ACTIVITY_TASK_CANCELED": ("activity_canceled", "canceled", "unknown"),
}
TERMINAL = set(WORKFLOW_KINDS) - {"WORKFLOW_EXECUTION_STARTED"}


def timestamp(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?Z", value
    ):
        raise ValueError("Invalid history timestamp")
    seconds, _, fraction = value[:-1].partition(".")
    return datetime.fromisoformat(seconds + "+00:00"), int(fraction.ljust(9, "0"))


def event_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,9}", value):
        raise ValueError("Invalid history event ID")
    return int(value)


def project_history(raw: bytes, operation: dict, digest: str) -> dict:
    if len(raw) > MAX_HISTORY_BYTES or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("History exceeds display limits")
    value = json.loads(raw)
    events = value["events"]
    if not isinstance(events, list) or not 2 <= len(events) <= MAX_HISTORY_EVENTS:
        raise ValueError("Incomplete or excessive saved history")
    first = events[0]
    start = first["workflowExecutionStartedEventAttributes"]
    if first["eventType"] != "EVENT_TYPE_WORKFLOW_EXECUTION_STARTED":
        raise ValueError("History must start with workflow execution")
    inputs = start["input"]["payloads"]
    if len(inputs) != 1 or inputs[0].get("metadata", {}).get("encoding") != "anNvbi9wbGFpbg==":
        raise ValueError("Unsupported workflow identity encoding")
    try:
        identity = json.loads(base64.b64decode(inputs[0]["data"], validate=True))
    except (binascii.Error, ValueError) as error:
        raise ValueError("Invalid workflow identity") from error
    if not (
        identity
        == {
            "operation_id": str(operation["id"]),
            "generation": operation["generation"],
            "workflow_id": operation["workflow_id"],
        }
        and start["workflowId"] == operation["workflow_id"]
        and start["originalExecutionRunId"] == operation["workflow_run_id"]
        and start["workflowType"]["name"] == WORKFLOWS.get(operation["kind"])
    ):
        raise ValueError("Saved history belongs to another execution")
    scheduled = {}
    started = {}
    records = []
    previous_time = None
    closed = False
    for index, event in enumerate(events, 1):
        eid = event_id(event["eventId"])
        observed = timestamp(event["eventTime"])
        if eid != index or (previous_time is not None and observed < previous_time) or closed:
            raise ValueError("Unordered or incomplete history")
        previous_time = observed
        event_type = event["eventType"]
        if not isinstance(event_type, str) or not event_type.startswith("EVENT_TYPE_"):
            raise ValueError("Invalid event type")
        name = event_type.removeprefix("EVENT_TYPE_")
        kind = title = status = None
        node = attempt = activity = None
        attrs = None
        if name in WORKFLOW_KINDS:
            kind, title, status, node = WORKFLOW_KINDS[name]
            closed = name in TERMINAL
            if name == "WORKFLOW_EXECUTION_STARTED" and eid != 1:
                raise ValueError("Duplicate workflow start")
        elif name in ACTIVITY_KINDS:
            key = (
                "".join([name.lower().split("_")[0]] + [part.title() for part in name.lower().split("_")[1:]])
                + "EventAttributes"
            )
            attrs = event[key]
            if name == "ACTIVITY_TASK_SCHEDULED":
                actual = attrs["activityType"]["name"]
                activity = actual if actual in ACTIVITIES else "other"
                scheduled[eid] = activity
            else:
                sid = event_id(attrs["scheduledEventId"])
                if sid not in scheduled or sid >= eid:
                    raise ValueError("Activity schedule reference missing")
                activity = scheduled[sid]
                if name == "ACTIVITY_TASK_STARTED":
                    attempt = attrs.get("attempt", 1)
                    if type(attempt) is not int or not 1 <= attempt <= 1_000_000:
                        raise ValueError("Invalid activity attempt")
                    started[eid] = sid
                elif attrs.get("startedEventId", "0") != "0":
                    if started.get(event_id(attrs["startedEventId"])) != sid:
                        raise ValueError("Activity start reference missing")
            kind, action, status = ACTIVITY_KINDS[name]
            label, node = ACTIVITIES.get(activity, ("Unmapped activity", None))
            title = f"{label} · {action}"
        elif name == "WORKFLOW_EXECUTION_SIGNALED":
            signal = event["workflowExecutionSignaledEventAttributes"]["signalName"]
            kind, status = "signal_received", "unknown"
            title, node = (
                ("Deployment signal received", 4)
                if signal == "deployment_ready"
                else ("Workflow signal received", 1)
            )
        if kind:
            records.append(
                {
                    "id": f"{operation['workflow_run_id']}:{eid}",
                    "event_id": eid,
                    "kind": kind,
                    "title": title,
                    "time": event["eventTime"],
                    "status": status,
                    "node": node,
                    "activity": activity,
                    "attempt": attempt,
                }
            )
    if not closed or len(records) > MAX_DISPLAY_EVENTS:
        raise ValueError("Incomplete or excessive saved event view")
    expected = {
        "succeeded": "WORKFLOW_EXECUTION_COMPLETED",
        "failed": "WORKFLOW_EXECUTION_FAILED",
        "cancelled": "WORKFLOW_EXECUTION_CANCELED",
    }.get(operation["state"])
    if events[-1]["eventType"] != "EVENT_TYPE_" + str(expected):
        raise ValueError("Catalog and saved workflow outcome differ")
    return {
        "operation_id": str(operation["id"]),
        "service_id": str(operation["service_id"]),
        "generation": operation["generation"],
        "workflow_id": operation["workflow_id"],
        "workflow_run_id": operation["workflow_run_id"],
        "observed_at": datetime.now(UTC),
        "coverage": "saved_workflow_history",
        "source_sha256": digest,
        "raw_event_count": len(events),
        "omitted_event_count": len(events) - len(records),
        "events": records,
    }


def unavailable_events(operation: dict) -> dict:
    return {
        "operation_id": str(operation["id"]),
        "service_id": str(operation["service_id"]),
        "generation": operation["generation"],
        "observed_at": datetime.now(UTC),
        "coverage": "unavailable",
        "events": [],
    }

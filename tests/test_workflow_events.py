"""Saved history fixtures contain deliberately private payloads that must never escape."""

import base64
import copy
import hashlib
import json
from dataclasses import replace
from uuid import uuid4

import pytest
from conftest import OUTSIDER, READER

from platform_api.retained import RetainedBinding, RetainedUnavailable
from platform_api.saved_history import SavedHistories
from platform_core.workflow_events import MAX_HISTORY_BYTES, project_history


@pytest.fixture
def history_fixture():
    operation = {
        "id": str(uuid4()),
        "service_id": str(uuid4()),
        "generation": 2,
        "kind": "release",
        "state": "succeeded",
        "workflow_id": "fixture-workflow",
        "workflow_run_id": str(uuid4()),
    }
    identity = {
        "operation_id": operation["id"],
        "generation": operation["generation"],
        "workflow_id": operation["workflow_id"],
    }

    def event(number, kind, attrs=None):
        row = {
            "eventId": str(number),
            "eventType": "EVENT_TYPE_" + kind,
            "eventTime": f"2026-10-20T00:00:0{number}.000000001Z",
        }
        if attrs:
            row.update(attrs)
        return row

    value = {
        "events": [
            event(
                1,
                "WORKFLOW_EXECUTION_STARTED",
                {
                    "workflowExecutionStartedEventAttributes": {
                        "workflowId": operation["workflow_id"],
                        "originalExecutionRunId": operation["workflow_run_id"],
                        "workflowType": {"name": "AwsServiceReleaseWorkflowV1"},
                        "identity": "private-worker-identity",
                        "memo": {"secret": "private-token"},
                        "input": {
                            "payloads": [
                                {
                                    "metadata": {"encoding": "anNvbi9wbGFpbg=="},
                                    "data": base64.b64encode(json.dumps(identity).encode()).decode(),
                                }
                            ]
                        },
                    }
                },
            ),
            event(
                2,
                "ACTIVITY_TASK_SCHEDULED",
                {
                    "activityTaskScheduledEventAttributes": {
                        "activityType": {"name": "verify_aws_release_v1"},
                        "input": {"secret": "private-token"},
                    }
                },
            ),
            event(
                3,
                "ACTIVITY_TASK_STARTED",
                {
                    "activityTaskStartedEventAttributes": {
                        "scheduledEventId": "2",
                        "attempt": 2,
                        "lastFailure": {"message": "private-token"},
                    }
                },
            ),
            event(
                4,
                "ACTIVITY_TASK_COMPLETED",
                {
                    "activityTaskCompletedEventAttributes": {
                        "scheduledEventId": "2",
                        "startedEventId": "3",
                        "result": {"secret": "private-token"},
                    }
                },
            ),
            event(
                5,
                "WORKFLOW_TASK_SCHEDULED",
                {"workflowTaskScheduledEventAttributes": {"secret": "private-token"}},
            ),
            event(
                6,
                "WORKFLOW_EXECUTION_SIGNALED",
                {
                    "workflowExecutionSignaledEventAttributes": {
                        "signalName": "deployment_ready",
                        "input": {"secret": "private-token"},
                    }
                },
            ),
            event(
                7,
                "WORKFLOW_EXECUTION_COMPLETED",
                {"workflowExecutionCompletedEventAttributes": {"result": {"secret": "private-token"}}},
            ),
        ]
    }
    return operation, value


def project(operation, value):
    raw = json.dumps(value).encode()
    return project_history(raw, operation, hashlib.sha256(raw).hexdigest())


def test_projection_preserves_source_ids_attempts_and_omission_count(history_fixture):
    operation, value = history_fixture
    view = project(operation, value)
    assert view["coverage"] == "saved_workflow_history"
    assert [e["event_id"] for e in view["events"]] == [1, 2, 3, 4, 6, 7]
    assert view["raw_event_count"] == 7 and view["omitted_event_count"] == 1
    assert view["events"][2]["attempt"] == 2
    assert view["events"][2]["time"] == "2026-10-20T00:00:03.000000001Z"
    assert all(e["id"].startswith(operation["workflow_run_id"] + ":") for e in view["events"])
    assert "private-token" not in str(view) and "private-worker-identity" not in str(view)
    assert not any(
        {"input", "result", "failure", "identity", "lastFailure"} & e.keys() for e in view["events"]
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", str(uuid4())),
        ("generation", 1),
        ("workflow_id", "another-workflow"),
        ("workflow_run_id", str(uuid4())),
        ("kind", "create"),
        ("state", "failed"),
    ],
    ids=["operation", "generation", "workflow", "workflow-run", "kind", "state"],
)
def test_projection_refuses_other_execution_or_outcome(history_fixture, field, value):
    operation, history = history_fixture
    with pytest.raises(ValueError):
        project({**operation, field: value}, history)


@pytest.mark.parametrize(
    "corruption",
    [
        "gap",
        "duplicate",
        "backwards",
        "nanosecond_backwards",
        "partial",
        "missing_schedule",
        "wrong_start",
        "invalid_attempt",
        "boolean_attempt",
        "invalid_encoding",
        "invalid_payload",
        "duplicate_start",
    ],
)
def test_projection_refuses_inconsistent_export(history_fixture, corruption):
    operation, original = history_fixture
    value = copy.deepcopy(original)
    events = value["events"]
    if corruption == "gap":
        events.pop(4)
    elif corruption == "duplicate":
        events[2]["eventId"] = "2"
    elif corruption == "backwards":
        events[3]["eventTime"] = "2026-10-19T00:00:04Z"
    elif corruption == "nanosecond_backwards":
        events[3]["eventTime"] = "2026-10-20T00:00:03.000000000Z"
    elif corruption == "partial":
        events.pop()
    elif corruption == "missing_schedule":
        events[2]["activityTaskStartedEventAttributes"]["scheduledEventId"] = "1"
    elif corruption == "wrong_start":
        events[3]["activityTaskCompletedEventAttributes"]["startedEventId"] = "1"
    elif corruption == "invalid_attempt":
        events[2]["activityTaskStartedEventAttributes"]["attempt"] = 0
    elif corruption == "boolean_attempt":
        events[2]["activityTaskStartedEventAttributes"]["attempt"] = True
    elif corruption == "invalid_encoding":
        events[0]["workflowExecutionStartedEventAttributes"]["input"]["payloads"][0]["metadata"][
            "encoding"
        ] = "unsupported"
    elif corruption == "invalid_payload":
        events[0]["workflowExecutionStartedEventAttributes"]["input"]["payloads"][0]["data"] = (
            "not valid base64!"
        )
    elif corruption == "duplicate_start":
        events[4] = {**events[0], "eventId": "5"}
    with pytest.raises((ValueError, KeyError)):
        project(operation, value)


def test_unknown_activity_and_signal_never_reflect_names(history_fixture):
    operation, value = history_fixture
    value["events"][1]["activityTaskScheduledEventAttributes"]["activityType"]["name"] = "private-token"
    value["events"][5]["workflowExecutionSignaledEventAttributes"]["signalName"] = "private-token"
    view = project(operation, value)
    assert "private-token" not in str(view)
    assert view["events"][1]["node"] is None
    assert view["events"][1]["activity"] == "other"


def test_size_and_digest_bounds(history_fixture):
    operation, value = history_fixture
    raw = json.dumps(value).encode()
    with pytest.raises(ValueError):
        project_history(raw, operation, "0" * 64)
    raw = b" " * (MAX_HISTORY_BYTES + 1)
    with pytest.raises(ValueError):
        project_history(raw, operation, hashlib.sha256(raw).hexdigest())


@pytest.fixture
def saved_histories(history_fixture, settings, tmp_path):
    operation, value = history_fixture
    private = tmp_path / ".local"
    private.mkdir()
    binding_file = private / "binding.json"
    binding_file.write_text("{}")
    binding = RetainedBinding(
        replace(settings, root=tmp_path),
        ((binding_file, hashlib.sha256(binding_file.read_bytes()).hexdigest()),),
        1,
        "fixture",
    )
    raw = json.dumps(value).encode()
    source = private / "source.json"
    source.write_bytes(raw)
    entry = {
        **{k: operation[k] for k in ["service_id", "generation", "workflow_id", "workflow_run_id"]},
        "path": ".local/source.json",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "classification": "saved_actual_aws_workflow_history",
    }
    path = private / "manifest.json"
    path.write_text(
        json.dumps(
            {"schema": 1, "catalog_binding_sha256": binding.files[0][1], "entries": {operation["id"]: entry}}
        )
    )
    return operation, SavedHistories(tmp_path, str(path), binding), path, source


def test_manifest_pins_sources_and_keeps_missing_export_explicit(saved_histories):
    operation, view, path, source = saved_histories
    assert view.read(operation)["coverage"] == "saved_workflow_history"
    assert view.read({**operation, "id": str(uuid4())})["coverage"] == "unavailable"
    source.write_bytes(source.read_bytes() + b"\n")
    with pytest.raises(RetainedUnavailable):
        view.read(operation)


@pytest.mark.parametrize("corruption", ["manifest", "binding", "service_id", "workflow_run_id"])
def test_manifest_refuses_changed_selection(saved_histories, corruption):
    operation, view, path, source = saved_histories
    if corruption == "manifest":
        path.write_text(path.read_text() + "\n")
    elif corruption == "binding":
        view.binding.files[0][0].write_text('{"changed":true}')
    else:
        operation[corruption] = str(uuid4())
    with pytest.raises(RetainedUnavailable):
        view.read(operation)


def test_manifest_cannot_read_outside_private_directory(saved_histories, tmp_path):
    _, view, path, source = saved_histories
    manifest = json.loads(path.read_text())
    entry = next(iter(manifest["entries"].values()))
    outside = tmp_path / "outside.json"
    outside.write_bytes(source.read_bytes())
    entry["path"] = str(outside)
    path.write_text(json.dumps(manifest))
    with pytest.raises(RetainedUnavailable):
        SavedHistories(tmp_path, str(path), view.binding)


@pytest.mark.integration
def test_local_events_require_scope_and_membership_without_fabricating_history(client, headers, token):
    accepted = client.post(
        "/v1/services", headers=headers, json={"name": "events-" + uuid4().hex[:12], "team": "demo-team"}
    ).json()
    path = "/v1/operations/" + accepted["operation_id"] + "/events"
    for user in [None, READER]:
        response = client.get(
            path, headers=headers if user is None else {"Authorization": "Bearer " + token(sub=user)}
        )
        assert response.status_code == 200 and response.json()["coverage"] == "unavailable"
        assert response.json()["events"] == []
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer " + token(sub=OUTSIDER)}).status_code == 404
    assert (
        client.get(path, headers={"Authorization": "Bearer " + token(scope="platform:write")}).status_code
        == 403
    )

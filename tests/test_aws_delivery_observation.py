from copy import deepcopy

import pytest

from scripts.aws_delivery_fixture import ready_active_pod


def pod(uid="current", ready=True, deleting=False):
    value = {
        "metadata": {"uid": uid},
        "status": {"conditions": [{"type": "Ready", "status": "True" if ready else "False"}]},
    }
    if deleting:
        value["metadata"]["deletionTimestamp"] = "2026-10-15T23:00:03Z"
    return value


def test_terminating_ready_pod_does_not_hide_the_ready_replacement():
    current = pod()
    assert ready_active_pod([pod("old", deleting=True), current]) == current


def test_replacement_must_have_a_different_uid():
    assert ready_active_pod([pod()], "current") is None
    assert ready_active_pod([pod()], "old") == pod()


@pytest.mark.parametrize("rows", [[], [pod(deleting=True)], [pod(ready=False)], [pod(), pod("other")]])
def test_absence_not_ready_and_multiple_active_pods_keep_waiting(rows):
    assert ready_active_pod(rows) is None


def test_a_pod_without_a_ready_condition_keeps_waiting():
    value = deepcopy(pod())
    value["status"] = {}
    assert ready_active_pod([value]) is None

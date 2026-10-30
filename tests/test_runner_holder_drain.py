# ruff: noqa: F401, F811
"""Original drain plus actual reader checks over simulated running holder data."""

from copy import deepcopy
from uuid import uuid4

import pytest
from test_writer_pod import (
    acquisition_case,
    attachment_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    bootstrap_case,
    case,
    certificates,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
    running,
)
from test_writer_pod import setup as pod_case

from platform_core.runner_contract import Rejected
from platform_core.runner_drain import runner_work_preconditions


@pytest.fixture
def inventory(pod_case):
    s = pod_case
    sources = s["sources"]()
    running(s)
    binding = s["plan"].binding
    snapshot = s["catalog"].guard(binding)
    physical = sources.jobs.collect(binding["service_id"])
    physical["pods"]["items"].append(deepcopy(s["pod"]))
    return s, sources.runner_holder, binding, snapshot, physical


def test_exact_live_holder_stays_in_raw_inventory_without_claiming_it_terminated(inventory):
    s, holder, binding, snapshot, physical = inventory
    before = deepcopy(physical)
    result = runner_work_preconditions(binding, snapshot, physical, holder=holder)
    assert result["original_jobs"] == result["terminated_pods"] == result["original_live_holder_pods"] == 1
    assert physical == before and len(physical["pods"]["items"]) == 2
    assert result["checks"] == {
        "original_runner_jobs_complete": True,
        "retained_runner_pods_terminated": True,
    }


def test_name_and_labels_alone_never_exempt_a_holder_shaped_pod(inventory):
    _, _, binding, snapshot, physical = inventory
    with pytest.raises(Rejected, match="foreign_or_orphan"):
        runner_work_preconditions(binding, snapshot, physical)


@pytest.mark.parametrize("change", ["missing", "uid", "definition", "extra_orphan", "stopped", "pending"])
def test_missing_replaced_changed_or_unready_holder_blocks_the_inventory(inventory, change):
    s, holder, binding, snapshot, physical = inventory
    pod = physical["pods"]["items"][-1]
    if change == "missing":
        physical["pods"]["items"].pop()
    elif change == "uid":
        pod["metadata"]["uid"] = str(uuid4())
    elif change == "definition":
        pod["spec"]["containers"][0]["image"] = "example.invalid/other@sha256:" + "a" * 64
    elif change == "extra_orphan":
        other = deepcopy(pod)
        other["metadata"].update(uid=str(uuid4()), name="other-holder")
        physical["pods"]["items"].append(other)
    else:
        s["pod"]["status"]["phase"] = "Succeeded" if change == "stopped" else "Pending"
    with pytest.raises(Rejected):
        runner_work_preconditions(binding, snapshot, physical, holder=holder)


@pytest.mark.parametrize("value", [{"verified": True}, True, "holder"])
def test_plain_uploaded_assertions_cannot_identify_the_original_holder(inventory, value):
    _, _, binding, snapshot, physical = inventory
    with pytest.raises(Rejected, match="original_holder_required"):
        runner_work_preconditions(binding, snapshot, physical, holder=value)

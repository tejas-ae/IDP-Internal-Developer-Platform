"""Refuse changes to the exact approved diagnostic, without contacting AWS."""

import importlib.util
import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location(
    "scoped_diagnostic", SCRIPTS / "publication_fence_scoped_diagnostic.py"
)
diagnostic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diagnostic)


def case():
    proposal = json.loads(diagnostic.PROPOSAL.read_text())
    selected = {"service_id": proposal["service_id"], "repository": {"name": "isolated-test"}}
    request = {"repositoryName": "isolated-test", "policyText": json.dumps(proposal["proposed_policy"])}
    proposal.update(target_sha256=checksum(selected), request_sha256=checksum(request))
    return proposal, selected, request, proposal["previous_failed_report_sha256"]


def test_exact_proposal_contract():
    diagnostic.validate(*case())


@pytest.mark.parametrize(
    "change", ["target", "request", "resource", "actions", "calls", "cleanup", "identity", "predecessor"]
)
def test_refuse_approval_scope_changes(change):
    proposal, selected, request, previous = deepcopy(case())
    if change == "target":
        selected["repository"]["name"] = "other"
    elif change == "request":
        request["repositoryName"] = "other"
    elif change == "resource":
        proposal["proposed_policy"]["Statement"][0]["Resource"] = "*"
    elif change == "actions":
        proposal["proposed_policy"]["Statement"][0]["Action"].append("ecr:DeleteRepository")
    elif change == "calls":
        proposal["maximum_set_repository_policy_calls"] = 2
    elif change == "cleanup":
        proposal["fixture_removal_authorized_by_this_proposal"] = True
    elif change == "identity":
        proposal["identity_policy_writes_permitted"] = True
    else:
        previous = "changed"
    with pytest.raises(Rejected):
        diagnostic.validate(proposal, selected, request, previous)


def test_existing_journal_refuses_before_any_cloud_call(tmp_path, monkeypatch):
    journal = tmp_path / "journal.json"
    journal.write_text('{"state":"dispatched"}')
    monkeypatch.setattr(diagnostic, "JOURNAL", journal)
    monkeypatch.setattr(diagnostic, "REPORT", tmp_path / "report.json")
    monkeypatch.setattr(diagnostic, "DIRECTORY", tmp_path / "diagnostic")
    monkeypatch.setattr(diagnostic.first, "call", lambda *a, **k: pytest.fail("cloud call after dispatch"))
    with pytest.raises(Rejected):
        diagnostic.run()
    assert journal.read_text() == '{"state":"dispatched"}'

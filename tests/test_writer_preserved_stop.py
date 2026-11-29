"""Read-only recovery intake for a stopped writer and an unstarted successor."""

from hashlib import sha256
from pathlib import Path

import pytest

from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_preserved_stop import PreservedStopCustody, review_preserved_stop
from platform_core.writer_stopped_preparation import StoppedPreparationReview


@pytest.fixture
def inputs(tmp_path):
    review = object.__new__(StoppedPreparationReview)
    review.runtime = tmp_path.resolve()
    review.binding = {"action": "fixture"}
    review.current = lambda: None
    review._json = lambda key: {"scope_sha256": "parent"}
    cloud = review.runtime / ".local/cloud"
    pinned = {}

    def retain(path, value=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        if value is None:
            path.touch(mode=0o600)
        else:
            durable_save(path, value)
        pinned[str(path)] = sha256(path.read_bytes()).hexdigest()

    child = cloud / "holder-creation-replacements" / checksum(review.binding) / "parent"
    installed = child.with_name("parent.installation.json")
    retain(installed, {"selected": {"pod": {"uid": "old-successor"}}})
    scope = {
        "installation_receipt_sha256": pinned[str(installed)],
        "preparation_scope_sha256": "original-operator",
        "successor": {"uid": "old-successor"},
        "cache": {"default_generation": 41},
    }
    digest = checksum(scope)
    key = "writer-preserved-window-" + scope["installation_receipt_sha256"]
    base = {"scope_sha256": digest}
    retain(cloud / (key + ".entry.json"), base)
    retain(
        cloud / (key + ".progress.json"),
        {
            **base,
            "state": "stopped_requires_review",
            "failed_stage": "verify_writers",
            "receipts": {"apply_cache": {}},
        },
    )
    creation = child / "creation.json"
    retain(
        creation,
        {
            "binding": review.binding,
            "slots": {
                "pod": {"acknowledged": {"uid": "old-successor"}},
                "secret": {"dispatched": True, "send_claimed": True, "acknowledged": None},
            },
        },
    )
    operator = cloud / "writer-preserved-preparations/fixture"
    receipt = {"binding": review.binding, "scope_sha256": scope["preparation_scope_sha256"]}
    retain(operator / "preparation.json", {**receipt, "created_at": "2026-11-28T12:01:00+00:00"})
    retain(operator / "operator.lock")
    for name in ("publisher-fence.json", "runner-fence.json"):
        retain(operator / name, {})
    claim = operator.with_name("fixture.claim.json")
    retain(claim, {"receipt": {**receipt, "created_at": "2026-11-28T12:00:00+00:00"}})
    delivery = operator.with_name("fixture.delivery") / "delivery.json"
    retain(
        delivery,
        {
            "binding": review.binding,
            "steps": {"secret": {}, "dispatch": {"state": "checked", "response": {"workflow_run_id": 17}}},
        },
    )
    folder = review.runtime / "evidence"
    restore_result = folder / ("restoration-only-" + digest[:12]) / "result.json"
    retain(restore_result, {"verified": True, "generation": 43})
    retain(
        folder / ("independent-post-restoration-readback-" + digest[:12] + ".json"),
        {
            "successor_identity_matches": True,
            "successor_never_started": True,
            "successor_configuration_present": False,
            "configuration_acknowledged": False,
            "configuration_slot_claimed": True,
            "cache_default_ready": True,
            "cache_generation": 43,
        },
    )
    key = checksum(
        {
            "binding": review.binding,
            "claim": pinned[str(claim)],
            "configuration": pinned[str(creation)],
            "delivery": pinned[str(delivery)],
        }
    )
    paths = {
        kind: str(cloud / name / key)
        for kind, name in (
            ("coordinator", "writer-preserved-successor-preparations"),
            ("configuration", "writer-preserved-successor-configurations"),
            ("delivery", "writer-preserved-successor-deliveries"),
        )
    }
    manifest = folder / "scope.json"
    durable_save(
        manifest,
        {
            "scope_sha256": digest,
            "pinned_files": pinned,
            "failed_holding_run": 17,
            "holding_job_diagnostic": "profile_fetch_deadline",
            "candidate_paths": paths,
            "current_cache_generation": 43,
            "successor_remains_unstarted": True,
            "original_configuration_claim_consumed": True,
            "execution_ready": False,
            "automatic_retry": False,
            "resource_removal": False,
            "shared_teardown": False,
        },
    )
    return review, scope, manifest, sha256(manifest.read_bytes()).hexdigest(), paths, creation


def test_read_only_intake_keeps_claim_and_derives_unused_paths(inputs):
    review, scope, manifest, digest, paths, creation = inputs
    before = creation.read_bytes()
    assert review_preserved_stop(review, scope, manifest, digest) == {
        "paths": paths,
        "failed_run": 17,
        "execution_ready": False,
    }
    assert creation.read_bytes() == before
    assert all(not Path(p).exists() for p in paths.values())


def test_bound_custody_refuses_a_later_change_to_the_consumed_claim(inputs):
    review, scope, manifest, digest, paths, creation = inputs
    custody = PreservedStopCustody(review, scope, manifest, digest)
    assert {name: str(custody.path(name)) for name in paths} == paths
    custody.current()
    creation.write_text("{}")
    with pytest.raises(Rejected, match="holder_attach_file_changed"):
        custody.current()


@pytest.mark.parametrize("change", ["consumed_slot", "occupied_path"])
def test_read_only_intake_rejects_changed_claim_or_occupied_path(inputs, change):
    review, scope, manifest, digest, paths, creation = inputs
    if change == "consumed_slot":
        creation.write_text("{}")
    else:
        Path(paths["configuration"]).mkdir(parents=True)
    with pytest.raises(Rejected):
        review_preserved_stop(review, scope, manifest, digest)

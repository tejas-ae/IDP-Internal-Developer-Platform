"""The portal refuses a proof that it does not know. So it has to know every one that the API sends."""

import re
from pathlib import Path

from platform_core.operation_evidence import operation_evidence

ROOT = Path(__file__).resolve().parents[1]
COMPLETE = {
    "id": "an-operation",
    "service_id": "a-service",
    "generation": 2,
    "kind": "release",
    "state": "failed",
    "accepted_at": "2026-12-27T12:00:00Z",
    "finished_at": "2026-12-27T12:05:00Z",
    "requested_source_commit": "a" * 40,
    "source": {"repository": "tejas-ae/idp-example-app", "branch": "main"},
    "changes_database": True,
    "chosen_database": "orders",
    "proposed_by": "Test editor",
    "result": {
        "status": "returned",
        "reason": "GET / answered 500",
        "source_commit": "b" * 40,
        "git_commit": "c" * 40,
        "image_digest": "sha256:" + "d" * 64,
        "outputs": [{"name": "bucket", "label": "Bucket", "value": "files"}],
    },
}


def test_the_portal_knows_every_proof_that_the_api_sends():
    source = (ROOT / "portal/src/history.ts").read_text()
    known = set(re.findall(r"^  ([a-z_]+): \"", source.split("const labels")[1].split("};")[0], re.M))
    without_app = COMPLETE | {"source": None}
    succeeded = COMPLETE | {
        "state": "succeeded",
        "result": COMPLETE["result"] | {"endpoint": "http://a.example/"},
    }
    sent = {
        record["id"].split(":")[1]: record
        for operation in (COMPLETE, without_app, succeeded)
        for record in operation_evidence(operation)["records"]
    }
    # Results have names of their own, and the portal takes any of them.
    named = {key for key in sent if not key.startswith("output_")}
    assert named == known, "Add the new proof to `labels` in portal/src/history.ts"
    # Only what was asked for comes without a time.
    assert {key for key in named if sent[key]["kind"] == "catalog" and not sent[key]["recorded_at"]} == {
        "database",
        "proposed_by",
    }

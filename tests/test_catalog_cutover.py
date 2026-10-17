"""Refuse worker rebinding, extra mounts and injected execution faults."""

from copy import deepcopy
from pathlib import Path

import pytest

from scripts.catalog_cutover import validate_worker, worker_mounts


def worker():
    return {
        "Id": "original",
        "Image": "pinned",
        "State": {"Running": True},
        "HostConfig": {"RestartPolicy": {"Name": "no"}},
        "Config": {
            "Entrypoint": ["python", "-m", "platform_worker.release"],
            "Env": ["CATALOG_DB=selected", "RELEASE_TEMPORAL_ADDRESS=idp-temporal-123456abcdef:7233"],
        },
        "NetworkSettings": {"Networks": {"idp-local_default": {}}},
    }


def test_original_worker_target_accepted():
    original = worker()
    assert (
        validate_worker(original, original, "release", "selected", "idp-temporal-123456abcdef")["CATALOG_DB"]
        == "selected"
    )


@pytest.mark.parametrize("field,value", [("Id", "replacement"), ("Image", "other")])
def test_replaced_worker_identity_refused(field, value):
    original = worker()
    changed = deepcopy(original)
    changed[field] = value
    with pytest.raises(RuntimeError, match="identity_changed"):
        validate_worker(changed, original, "release", "selected", "idp-temporal-123456abcdef")


@pytest.mark.parametrize("change", ["stopped", "restart", "entrypoint", "network"])
def test_unexpected_worker_runtime_refused(change):
    original = worker()
    changed = deepcopy(original)
    if change == "stopped":
        changed["State"]["Running"] = False
    elif change == "restart":
        changed["HostConfig"]["RestartPolicy"]["Name"] = "always"
    elif change == "entrypoint":
        changed["Config"]["Entrypoint"] = ["sh"]
    else:
        changed["NetworkSettings"]["Networks"]["other"] = {}
    with pytest.raises(RuntimeError, match="identity_changed"):
        validate_worker(changed, original, "release", "selected", "idp-temporal-123456abcdef")


@pytest.mark.parametrize(
    "extra",
    [
        "CATALOG_DB=other",
        "RELEASE_TEMPORAL_ADDRESS=another:7233",
        "RELEASE_CHECK_EXIT_AFTER_RESULT=1",
        "AWS_ACCESS_KEY_ID=injected",
        "KUBECONFIG=/injected",
    ],
)
def test_changed_target_fault_switch_or_credentials_refused(extra):
    original = worker()
    changed = deepcopy(original)
    changed["Config"]["Env"].append(extra)
    with pytest.raises(RuntimeError):
        validate_worker(changed, original, "release", "selected", "idp-temporal-123456abcdef")


def mounts(profile):
    root = Path("/selected")
    secret = "catalog-" + profile + "-worker-password"
    rows = [
        {
            "Type": "bind",
            "RW": False,
            "Source": str(root / ".local/secrets" / secret),
            "Destination": "/app/.local/secrets/" + secret,
        }
    ]
    if profile == "cloud":
        rows.append(
            {
                "Type": "bind",
                "RW": False,
                "Source": str(root / ".local/cloud/requests/original/worker/runner.json"),
                "Destination": "/run/idp/runner.json",
            }
        )
    return rows


@pytest.mark.parametrize("profile", ["cloud", "release"])
def test_only_original_profile_mounts_accepted(profile):
    rows = mounts(profile)
    assert worker_mounts({"Mounts": rows}, profile, Path("/selected"), "original") == rows


@pytest.mark.parametrize("change", ["writable", "source", "destination", "extra", "duplicate", "missing"])
def test_modified_or_additional_worker_mount_refused(change):
    rows = mounts("cloud")
    if change == "writable":
        rows[0]["RW"] = True
    elif change == "source":
        rows[0]["Source"] = "/another"
    elif change == "destination":
        rows[0]["Destination"] = "/another"
    elif change == "extra":
        rows.append(deepcopy(rows[0]))
    elif change == "duplicate":
        rows[1] = deepcopy(rows[0])
    else:
        rows.pop()
    with pytest.raises(RuntimeError, match="mount_changed"):
        worker_mounts({"Mounts": rows}, "cloud", Path("/selected"), "original")

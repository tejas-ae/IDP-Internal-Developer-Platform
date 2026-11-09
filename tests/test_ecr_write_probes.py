# ruff: noqa: F811
"""Real original journals/sessions and tar bytes; every AWS/issuer reply is simulated."""

import base64
import hashlib
import io
import json
import subprocess
import tarfile
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_delete_guard import case  # noqa: F401
from test_publication_action import setup as publication_case  # noqa: F401
from test_publication_fence import setup as policy_case  # noqa: F401
from test_writer_acquisition import setup as acquisition_case  # noqa: F401
from test_writer_barriers import setup as barriers_case  # noqa: F401
from test_writer_probe_credentials import setup as issuer_case  # noqa: F401

from platform_core import ecr_probe_journal, ecr_write_probes
from platform_core.ecr_probe_journal import EcrProbeJournal
from platform_core.ecr_write_probes import SIZE, EcrCli, PublisherWriteProbes
from platform_core.runner_contract import Rejected
from platform_core.web_identity import AwsFailure


def digest(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


class Registry:
    """Checks server-issued IDs, byte ranges, digests, consumption and tag conflicts."""

    def __init__(self, journal):
        self.journal = journal
        self.scope = {
            "registryId": journal.target["repository"]["arn"].split(":")[4],
            "repositoryName": journal.target["repository"]["name"],
        }
        self.uploads, self.tags, self.calls = {}, {}, []
        self.error, self.after, self.change = None, lambda: None, lambda value: value
        media = "application/vnd.oci.image.manifest.v1+json"
        raw = json.dumps(
            {
                "schemaVersion": 2,
                "mediaType": media,
                "config": {
                    "mediaType": "application/vnd.oci.image.config.v1+json",
                    "size": 2,
                    "digest": digest(b"{}"),
                },
                "layers": [
                    {
                        "mediaType": "application/vnd.oci.image.layer.v1.tar",
                        "size": SIZE,
                        "digest": digest(b"accepted-registry-layer"),
                    }
                ],
            },
            separators=(",", ":"),
        )
        self.image = self.scope | {
            "imageManifest": raw,
            "imageManifestMediaType": media,
            "imageId": {"imageDigest": digest(raw.encode())},
        }

    def __call__(self, operation, request, session, budget):
        saved = json.loads(self.journal.path.read_text())
        assert sum(row["state"] == "dispatched" for row in saved["requests"].values()) == 1
        assert all(request[k] == v for k, v in self.scope.items())
        self.calls.append((operation, deepcopy(request)))
        if self.error:
            raise AwsFailure(self.error)
        if operation == "InitiateLayerUpload":
            assert set(request) == set(self.scope)
            uid = str(uuid4())
            self.uploads[uid] = None
            value = {"uploadId": uid, "partSize": SIZE}
        elif operation == "UploadLayerPart":
            assert set(request) == set(self.scope) | {
                "uploadId",
                "partFirstByte",
                "partLastByte",
                "layerPartBlob",
            }
            uid = request["uploadId"]
            if uid not in self.uploads:
                raise AwsFailure("UploadNotFoundException")
            raw = base64.b64decode(request["layerPartBlob"], validate=True)
            if (
                len(raw) != SIZE
                or request["partFirstByte"] != 0
                or request["partLastByte"] != len(raw) - 1
                or self.uploads[uid] is not None
            ):
                raise AwsFailure("InvalidLayerPartException")
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
                assert len(archive.getmembers()) == 1 and archive.getmembers()[0].isfile()
            self.uploads[uid] = raw
            value = self.scope | {"uploadId": uid, "lastByteReceived": len(raw) - 1}
        elif operation == "CompleteLayerUpload":
            assert set(request) == set(self.scope) | {"uploadId", "layerDigests"}
            uid = request["uploadId"]
            raw = self.uploads.get(uid)
            if raw is None or request["layerDigests"] != [digest(raw)]:
                raise AwsFailure("InvalidLayerException")
            del self.uploads[uid]
            value = self.scope | {"uploadId": uid, "layerDigest": digest(raw)}
        elif operation == "BatchGetImage":
            assert request["imageIds"] == [self.image["imageId"]]
            value = {"images": [deepcopy(self.image)], "failures": []}
        elif operation == "DescribeImages":
            tag = request["imageIds"][0]["imageTag"]
            if tag not in self.tags:
                raise AwsFailure("ImageNotFoundException")
            value = {"imageDetails": [self.scope | {"imageDigest": self.tags[tag], "imageTags": [tag]}]}
        elif operation == "PutImage":
            assert set(request) == set(self.scope) | {"imageManifest", "imageManifestMediaType", "imageTag"}
            if (
                request["imageManifest"] != self.image["imageManifest"]
                or request["imageManifestMediaType"] != self.image["imageManifestMediaType"]
            ):
                raise AwsFailure("LayersNotFoundException")
            tag = request["imageTag"]
            if tag in self.tags:
                raise AwsFailure("ImageTagAlreadyExistsException")
            self.tags[tag] = self.image["imageId"]["imageDigest"]
            value = {"image": self.image | {"imageId": self.image["imageId"] | {"imageTag": tag}}}
        else:
            raise AssertionError(operation)
        self.after()
        return self.change(value)


@pytest.fixture
def setup(acquisition_case):
    a = acquisition_case
    session, _ = a["driver"].collect("publisher", "old", a["acquire"]("publisher"))
    journal = EcrProbeJournal(a["driver"], create=True)
    api = Registry(journal)
    probes = PublisherWriteProbes(journal, session, api=api, monotonic=lambda: 100.0)
    return SimpleNamespace(a=a, session=session, journal=journal, api=api, probes=probes)


def prepare(s, operation, name="probe"):
    if operation == "UploadLayerPart":
        s.probes.prepare_layer(name)
    elif operation == "CompleteLayerUpload":
        s.probes.prepare_layer(name, stage_part=True)
    elif operation == "PutImage":
        s.probes.prepare_manifest(name, s.api.image["imageId"]["imageDigest"])


def barrier(s, *, later=False, repository=False):
    s.a["s"]["publisher"].install("identity")
    session = s.session
    if later:
        session, _ = s.a["driver"].collect("publisher", "later", s.a["acquire"]("publisher"))
    if repository:
        s.a["s"]["publisher"].install("repository")
    return session


def test_allowed_baseline_uses_real_unique_tar_server_ids_and_a_new_manifest_tag(setup):
    s = setup
    result = s.probes.prepare_layer("baseline", stage_part=True, complete=True)
    s.probes.prepare_layer("pending")
    f = s.probes.fixtures["baseline"]
    assert result["state"] == "completed" and result["size"] == SIZE
    assert f["upload_id"] not in s.api.uploads
    assert f["digest"] != s.probes.fixtures["pending"]["digest"]
    assert len(f["raw"]) == SIZE
    s.probes.prepare_manifest("baseline", s.api.image["imageId"]["imageDigest"])
    receipt = s.probes.publish_baseline_manifest("baseline")
    assert receipt["outcome"] == "allowed" and not receipt["permission_denial_verified"]
    assert len(s.api.tags) == 1
    rows = s.journal.read()["requests"].values()
    assert all(row["state"] == "checked" for row in rows)
    assert {row["intent"]["operation"] for row in rows} == ecr_write_probes.WRITES | ecr_write_probes.READS
    saved = s.journal.path.read_text()
    for secret in [
        "fixture-secret",
        "fixture-access",
        "fixture-session",
        "layerPartBlob",
        "imageManifest",
        f["raw"][:128].hex(),
    ]:
        assert secret not in saved


@pytest.mark.parametrize("later", [False, True])
@pytest.mark.parametrize("repository", [False, True])
def test_four_valid_denials_keep_old_and_later_sessions_and_each_original_barrier_distinct(
    setup, later, repository
):
    s = setup
    for operation, name in [
        ("UploadLayerPart", "part"),
        ("CompleteLayerUpload", "completion"),
        ("PutImage", "manifest"),
    ]:
        prepare(s, operation, name)
    session = barrier(s, later=later, repository=repository)
    s.api.error = "AccessDeniedException"
    for operation, name in [
        ("InitiateLayerUpload", "begin"),
        ("UploadLayerPart", "part"),
        ("CompleteLayerUpload", "completion"),
        ("PutImage", "manifest"),
    ]:
        receipt = s.probes.deny(operation, name, session=session, sample="later" if later else "old")
        assert receipt["outcome"] == "denied" and not receipt["permission_denial_verified"]
    assert (
        s.session.verify()["session_sha256"]
        == s.a["journal"]()["slots"]["publisher:old"]["session"]["session_sha256"]
    )
    rows = [v for v in s.journal.read()["requests"].values() if v["intent"]["mode"] == "denial"]
    assert len(rows) == 4 and len({v["intent"]["context_sha256"] for v in rows}) == 1
    assert all(v["intent"]["sample"] == ("later" if later else "old") for v in rows)


@pytest.mark.parametrize(
    "code",
    [
        "ExpiredToken",
        "InvalidClientTokenId",
        "UploadNotFoundException",
        "InvalidLayerPartException",
        "InvalidLayerException",
        "LayerPartTooSmallException",
        "LayersNotFoundException",
        "ImageAlreadyExistsException",
        "ImageTagAlreadyExistsException",
        "ServerException",
        "ThrottlingException",
    ],
)
def test_invalid_expired_conflicting_and_throttled_requests_are_never_permission_denial(setup, code):
    s = setup
    barrier(s)
    s.api.error = code
    with pytest.raises(Rejected, match="unresolved_result_no_retry"):
        s.probes.deny("InitiateLayerUpload", "begin", session=s.session, sample="old")
    row = next(iter(s.journal.read()["requests"].values()))
    assert row["state"] == "returned" and row["result"]["outcome"] == "uncertain"
    original_count = len(s.api.calls)
    reopened = PublisherWriteProbes(EcrProbeJournal(s.a["driver"]), s.session, api=s.api)
    with pytest.raises(Rejected, match="unresolved_original_request"):
        reopened.deny("InitiateLayerUpload", "another", session=s.session, sample="old")
    assert len(s.api.calls) == original_count


@pytest.mark.parametrize("operation", sorted(ecr_write_probes.WRITES))
def test_unexpected_success_keeps_accepted_identifiers_and_stops_even_after_reopen(setup, operation):
    s = setup
    prepare(s, operation)
    barrier(s)
    with pytest.raises(Rejected, match="unexpected_result_preserved"):
        s.probes.deny(operation, "probe", session=s.session, sample="old")
    row = next(row for row in s.journal.read()["requests"].values() if row["intent"]["mode"] == "denial")
    assert row["state"] == "checked" and row["result"]["outcome"] == "allowed"
    assert row["result"]["response"] and row["result"]["response_sha256"]
    count = len(s.api.calls)
    reopened = PublisherWriteProbes(EcrProbeJournal(s.a["driver"]), s.session, api=s.api)
    with pytest.raises(Rejected, match="unresolved_original_request"):
        reopened.deny("InitiateLayerUpload", "another", session=s.session, sample="old")
    assert len(s.api.calls) == count


@pytest.mark.parametrize(
    "change",
    [
        lambda value: value | {"uploadId": "made-up"},
        lambda value: value | {"partSize": True},
        lambda value: value | {"partSize": SIZE - 1},
        lambda value: value | {"partSize": 20971521},
        lambda value: value | {"credential": "not-retained"},
    ],
)
def test_malformed_initiation_never_becomes_a_ready_upload_or_leaks_unknown_fields(setup, change):
    s = setup
    s.api.change = change
    with pytest.raises(Rejected, match="unresolved_result_no_retry"):
        s.probes.prepare_layer("bad")
    row = next(iter(s.journal.read()["requests"].values()))
    assert row["result"]["outcome"] == "invalid" and row["result"]["response"] is None
    assert s.probes.fixtures["bad"]["state"] == "pending"
    assert "not-retained" not in s.journal.path.read_text()


def test_lost_accepted_response_is_uncertain_and_never_reissued(setup):
    s = setup

    def lost():
        raise TimeoutError("simulated response lost after server accepted")

    s.api.after = lost
    with pytest.raises(Rejected, match="unresolved_result_no_retry"):
        s.probes.prepare_layer("lost")
    assert len(s.api.uploads) == 1
    row = next(iter(s.journal.read()["requests"].values()))
    assert row["state"] == "returned" and row["result"]["outcome"] == "uncertain"
    with pytest.raises(Rejected, match="uncertain_no_retry"):
        s.probes.prepare_layer("other")
    assert len(s.api.calls) == 1


@pytest.mark.parametrize("point", ["dispatched", "returned", "checked"])
def test_lost_save_acknowledgement_preserves_original_state_and_refuses_new_request(
    setup, monkeypatch, point
):
    s = setup
    save = ecr_probe_journal.durable_save

    def lost(path, value):
        save(path, value)
        if value["requests"] and list(value["requests"].values())[-1]["state"] == point:
            raise OSError("simulated durable acknowledgement lost")

    monkeypatch.setattr(ecr_probe_journal, "durable_save", lost)
    with pytest.raises(OSError):
        s.probes.prepare_layer("saved")
    monkeypatch.setattr(ecr_probe_journal, "durable_save", save)
    row = next(iter(s.journal.read()["requests"].values()))
    assert row["state"] == point and len(s.api.calls) == (0 if point == "dispatched" else 1)
    # Checked success can be read back, but its exact original logical request cannot replay.
    new = PublisherWriteProbes(EcrProbeJournal(s.a["driver"]), s.session, api=s.api)
    with pytest.raises(Rejected, match="replay_refused|unresolved_original_request"):
        new.prepare_layer("saved")
    assert len(s.api.calls) == (0 if point == "dispatched" else 1)


@pytest.mark.parametrize("change", ["generation", "role", "context", "expired", "unresolved"])
def test_changed_original_scope_or_session_blocks_before_ecr_io(setup, change):
    s = setup
    if change == "generation":
        s.a["s"]["catalog"]["service"]["generation"] += 1
    elif change == "role":
        s.a["s"]["p_api"].value["role"]["id"] = "AROA" + "Z" * 17
    elif change == "context":
        s.a["context_fault"] = "changed"
    elif change == "expired":
        s.a["issuer"].now += timedelta(hours=2)
    else:
        value = s.a["journal"]()
        row = deepcopy(value["slots"]["publisher:old"])
        row["state"] = "dispatched"
        del row["session"]
        value["slots"]["publisher:old"] = row
        s.a["driver"]._save(value)
    with pytest.raises(Rejected):
        s.probes.prepare_layer("blocked")
    assert not s.api.calls


@pytest.mark.parametrize("change", ["generation", "barrier", "deadline", "expired"])
def test_scope_or_lifetime_loss_after_acceptance_keeps_response_before_stopping(setup, change):
    s = setup

    def changed():
        if change == "generation":
            s.a["s"]["catalog"]["service"]["generation"] += 1
        elif change == "barrier":
            s.a["s"]["publisher"].journal["steps"]["identity"] = {"state": "dispatched"}
        else:
            s.a["issuer"].now += timedelta(seconds=31 if change == "deadline" else 7200)

    s.api.after = changed
    with pytest.raises(Rejected):
        s.probes.prepare_layer("accepted")
    row = next(iter(s.journal.read()["requests"].values()))
    assert row["state"] == "returned" and row["result"]["outcome"] == "allowed"
    assert row["result"]["response"]["upload_id"] in s.api.uploads


def test_fixture_preparation_after_barrier_and_denial_before_barrier_are_rejected(setup):
    s = setup
    with pytest.raises(Rejected, match="requires_barrier"):
        s.probes.deny("InitiateLayerUpload", "early", session=s.session, sample="old")
    barrier(s)
    with pytest.raises(Rejected, match="prepare_before_barriers"):
        s.probes.prepare_layer("late")
    assert not s.api.calls


@pytest.mark.parametrize("operation", ["UploadLayerPart", "CompleteLayerUpload", "PutImage"])
def test_arbitrary_missing_or_consumed_fixtures_cannot_be_used(setup, operation):
    s = setup
    prepare(s, operation)
    barrier(s)
    with pytest.raises(Rejected, match="fixture_required|manifest_required"):
        s.probes.deny(operation, "missing", session=s.session, sample="old")
    s.api.error = "AccessDenied"
    s.probes.deny(operation, "probe", session=s.session, sample="old")
    count = len(s.api.calls)
    with pytest.raises(Rejected, match="fixture_required|manifest_required"):
        s.probes.deny(operation, "probe", session=s.session, sample="old")
    assert len(s.api.calls) == count


def test_completed_baseline_upload_is_not_reused_for_completion_denial(setup):
    s = setup
    s.probes.prepare_layer("done", stage_part=True, complete=True)
    barrier(s)
    count = len(s.api.calls)
    with pytest.raises(Rejected, match="unconsumed_fixture_required"):
        s.probes.deny("CompleteLayerUpload", "done", session=s.session, sample="old")
    assert len(s.api.calls) == count


@pytest.mark.parametrize("bad", ["digest", "scope", "media", "descriptor", "extra-image", "failures"])
def test_unaccepted_manifest_does_not_create_put_fixture(setup, bad):
    s = setup

    def changed(value):
        image = value["images"][0]
        if bad == "digest":
            image["imageManifest"] += " "
        elif bad == "scope":
            image["repositoryName"] = "other"
        elif bad == "media":
            image["imageManifestMediaType"] = "text/plain"
        elif bad == "extra-image":
            value["images"].append(deepcopy(image))
        elif bad == "failures":
            value["failures"] = [{"failureCode": "ImageNotFound"}]
        return value

    if bad == "descriptor":
        body = json.loads(s.api.image["imageManifest"])
        body["layers"][0]["size"] = True
        s.api.image["imageManifest"] = json.dumps(body)
        s.api.image["imageId"]["imageDigest"] = digest(s.api.image["imageManifest"].encode())
    s.api.change = changed
    with pytest.raises(Rejected, match="unresolved_result_no_retry"):
        s.probes.prepare_manifest("invalid", s.api.image["imageId"]["imageDigest"])
    assert s.probes.manifests["invalid"]["state"] == "pending"
    assert [c[0] for c in s.api.calls] == ["BatchGetImage"]


def test_cli_uses_fixed_endpoint_base64_stdin_and_the_same_private_environment(setup, monkeypatch):
    s = setup
    s.probes.api = EcrCli()
    monkeypatch.setenv("HTTPS_PROXY", "https://wrong.invalid")
    monkeypatch.setenv("AWS_ENDPOINT_URL_ECR", "https://wrong.invalid")
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        assert args[:3] == ["aws", "ecr", "initiate-layer-upload"]
        assert args[args.index("--endpoint-url") + 1] == "https://api.ecr.us-east-1.amazonaws.com"
        assert args[args.index("--cli-input-json") + 1] == "file:///dev/stdin"
        assert args[args.index("--cli-binary-format") + 1] == "base64"
        assert 0 < kwargs["timeout"] <= 30
        assert json.loads(kwargs["input"]) == s.probes.scope
        env = kwargs["env"]
        assert env["AWS_MAX_ATTEMPTS"] == "1" and env["AWS_EC2_METADATA_DISABLED"] == "true"
        assert "HTTPS_PROXY" not in env and "AWS_ENDPOINT_URL_ECR" not in env
        assert "fixture-secret" not in " ".join(args) and "fixture-secret" not in kwargs["input"]
        return subprocess.CompletedProcess(
            args, 0, json.dumps({"uploadId": str(uuid4()), "partSize": SIZE}), ""
        )

    monkeypatch.setattr(ecr_write_probes.subprocess, "run", run)
    s.probes.prepare_layer("cli")
    assert len(calls) == 1


@pytest.mark.parametrize("failure", ["timeout", "unclassified", "expired", "oversize", "invalid-json"])
def test_cli_failures_keep_raw_bodies_out_of_records_and_do_not_retry(setup, monkeypatch, failure):
    s = setup
    s.probes.api = EcrCli()
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        if failure == "timeout":
            raise subprocess.TimeoutExpired(args, 30, output="private-body")
        if failure == "oversize":
            return subprocess.CompletedProcess(args, 0, "x" * 5000001, "private-body")
        if failure == "invalid-json":
            return subprocess.CompletedProcess(args, 0, "private-body", "")
        code = "ExpiredToken" if failure == "expired" else ""
        return subprocess.CompletedProcess(
            args, 1, "private-body", f"An error occurred ({code}) private-body"
        )

    monkeypatch.setattr(ecr_write_probes.subprocess, "run", run)
    with pytest.raises(Rejected, match="unresolved_result_no_retry") as error:
        s.probes.prepare_layer("failed")
    assert "private-body" not in str(error.value) + s.journal.path.read_text()
    assert len(calls) == 1


def test_scope_change_during_dispatch_persistence_prevents_ecr_io(setup, monkeypatch):
    s = setup
    save = ecr_probe_journal.durable_save

    def changed(path, value):
        save(path, value)
        if value["requests"]:
            s.a["s"]["catalog"]["service"]["generation"] += 1

    monkeypatch.setattr(ecr_probe_journal, "durable_save", changed)
    with pytest.raises(Rejected):
        s.probes.prepare_layer("changed")
    assert not s.api.calls
    assert next(iter(s.journal.read()["requests"].values()))["state"] == "dispatched"


def test_later_label_cannot_substitute_the_old_actual_session(setup):
    s = setup
    barrier(s, later=True)
    with pytest.raises(Rejected, match="original_acquisition_required"):
        s.probes.deny("InitiateLayerUpload", "wrong-session", session=s.session, sample="later")
    assert not s.api.calls


@pytest.mark.parametrize(
    "change", ["symlink", "hardlink", "public", "duplicate-json", "extra-intent", "extra-result"]
)
def test_changed_journal_files_and_unexpected_fields_are_rejected(setup, change, tmp_path):
    s = setup
    s.probes.prepare_layer("saved")
    path = s.journal.path
    original = path.read_bytes()
    if change in {"symlink", "hardlink"}:
        other = tmp_path / "original"
        path.rename(other)
        if change == "symlink":
            path.symlink_to(other)
        else:
            path.hardlink_to(other)
    elif change == "public":
        path.chmod(0o644)
    elif change == "duplicate-json":
        path.write_bytes(original.rstrip()[:-1] + b',"schema":1}')
    else:
        value = json.loads(original)
        key, row = next(iter(value["requests"].items()))
        if change == "extra-intent":
            row["intent"]["secret"] = "refuse-extra-field"
        else:
            row["result"]["response"]["secret"] = "refuse-extra-field"
        path.write_text(json.dumps(value))
    with pytest.raises((Rejected, OSError, ValueError)):
        s.journal.read()


def test_existing_tag_is_preserved_as_unexpected_success_instead_of_unused_proof(setup):
    s = setup
    api = s.api

    def occupied(operation, request, session, budget):
        if operation == "DescribeImages":
            api.tags[request["imageIds"][0]["imageTag"]] = api.image["imageId"]["imageDigest"]
        return api(operation, request, session, budget)

    s.probes.api = occupied
    with pytest.raises(Rejected, match="unexpected_result_preserved"):
        s.probes.prepare_manifest("occupied", api.image["imageId"]["imageDigest"])
    assert s.probes.manifests["occupied"]["state"] == "pending"
    row = next(
        row for row in s.journal.read()["requests"].values() if row["intent"]["operation"] == "DescribeImages"
    )
    assert row["result"]["outcome"] == "allowed" and row["result"]["response"]["image_tag"] in api.tags


def test_overlapping_operator_lock_prevents_dispatch(setup):
    s = setup
    with s.a["driver"]._lock():
        with pytest.raises(Rejected, match="busy"):
            s.probes.prepare_layer("busy")
    assert not s.api.calls and not s.journal.read()["requests"]


def test_frozen_credential_children_cannot_inherit_tls_key_logging(setup, monkeypatch):
    monkeypatch.setenv("SSLKEYLOGFILE", "/private/not-a-real-test-log")
    inherited = "SSLKEYLOGFILE" in setup.session.environment()
    assert inherited is False


def test_empty_bootstrap_defers_live_reads_but_real_probe_still_requires_them(acquisition_case, monkeypatch):
    a = acquisition_case
    c = a["driver"]
    called = []

    def refuse_snapshot():
        called.append("fresh_policy")
        raise Rejected("simulated-policy-read-required")

    monkeypatch.setattr(c.publisher.api, "snapshot", refuse_snapshot)
    journal = EcrProbeJournal(c, create=True, initialize_unacquired=True)
    assert called == [] and journal.read()["requests"] == {}
    with pytest.raises(Rejected, match="simulated-policy-read-required"):
        journal._context("old", 60, lambda: pytest.fail("No holder call before fresh policies"))
    assert called == ["fresh_policy"] and journal.read()["requests"] == {}


def test_normal_probe_journal_construction_keeps_live_checks(acquisition_case, monkeypatch):
    c = acquisition_case["driver"]

    def refuse():
        raise Rejected("simulated-live-check")

    monkeypatch.setattr(c.publisher.api, "snapshot", refuse)
    with pytest.raises(Rejected, match="simulated-live-check"):
        EcrProbeJournal(c, create=True)
    assert not (c.directory / "publisher-probes.json").exists()


@pytest.mark.parametrize("fault", ["poisoned", "held", "changed_context", "policy_intent", "catalog"])
def test_empty_bootstrap_refuses_progress_or_changed_scope(acquisition_case, fault):
    c = acquisition_case["driver"]
    if fault == "poisoned":
        c.poisoned = True
    elif fault == "held":
        c.held["publisher:old"] = object()
    elif fault == "changed_context":
        c.contexts["publisher"]["foreign"] = True
    elif fault == "policy_intent":
        c.publisher.journal["steps"]["identity"] = {"state": "intent"}
    else:

        def refuse(binding):
            raise Rejected("holder_startup_deadline")

        c.publisher.guard = c.runner.guard = refuse
    with pytest.raises(Rejected):
        EcrProbeJournal(c, create=True, initialize_unacquired=True)
    assert not (c.directory / "publisher-probes.json").exists()


@pytest.mark.parametrize("value,create", [(None, True), (1, True), ("yes", True), (True, False)])
def test_empty_bootstrap_mode_is_explicit_and_creation_only(acquisition_case, value, create):
    c = acquisition_case["driver"]
    with pytest.raises(Rejected, match="empty_initialization_mode"):
        EcrProbeJournal(c, create=create, initialize_unacquired=value)
    assert not (c.directory / "publisher-probes.json").exists()


def test_empty_bootstrap_refuses_recorded_samples_even_if_memory_is_empty(acquisition_case):
    a = acquisition_case
    c = a["driver"]
    c.collect("publisher", "old", a["acquire"]("publisher"))
    c.held.clear()
    with pytest.raises(Rejected, match="unacquired_preparation_required"):
        EcrProbeJournal(c, create=True, initialize_unacquired=True)
    assert not (c.directory / "publisher-probes.json").exists()


def test_real_probe_still_fetches_a_fresh_holder_context_after_empty_initialization(acquisition_case):
    c = acquisition_case["driver"]
    called = []

    def refuse(kind):
        called.append(kind)
        raise Rejected("simulated-fresh-holder-required")

    c.context_reader = refuse
    journal = EcrProbeJournal(c, create=True, initialize_unacquired=True)
    assert called == []
    with pytest.raises(Rejected, match="simulated-fresh-holder-required"):
        journal._context("old", 60, lambda: pytest.fail("No holder invocation before context validation"))
    assert called == ["publisher"] and journal.read()["requests"] == {}

"""Artifact scope and uncertain-write tests; registry replies are simulated."""

import base64
import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from platform_core.holder_registry import (
    MEDIA,
    PublicationAttempt,
    manifest_identity,
    publication_target,
    registry_auth,
    repository_identity,
)
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected


@pytest.fixture
def case():
    binding = {
        "service_id": str(uuid4()),
        "operation_id": str(uuid4()),
        "generation": 3,
        "plan_sha256": "a" * 64,
        "action_id": str(uuid4()),
        "step": "writers_fenced",
        "workflow_id": "original-test",
        "run_id": str(uuid4()),
        "namespace": "original-test",
        "evidence_mode": "aws",
    }
    image = {
        "source_commit": "b" * 40,
        "image_id": "sha256:" + "c" * 64,
        "success": True,
        "registry_upload_performed": False,
        "holders_installed": 0,
        "runtime_ready": False,
        "checks": {str(i): True for i in range(22)},
    }
    image["artifact_identity"] = {
        "engine_image_id": image["image_id"],
        "configuration_digest": image["image_id"],
        "manifest_digest": None,
        "manifest_media_type": None,
        "verified_layers": 1,
    }
    target = publication_target(binding, "111122223333", image)
    repository = {
        "registryId": target["account"],
        "repositoryName": target["repository"],
        "repositoryArn": target["repository_arn"],
        "repositoryUri": target["repository_uri"],
        "imageTagMutability": "IMMUTABLE",
        "encryptionConfiguration": {"encryptionType": "AES256"},
        "createdAt": datetime.now(UTC),
    }
    manifest = {
        "schemaVersion": 2,
        "mediaType": MEDIA[0],
        "config": {"digest": image["image_id"]},
        "layers": [{"digest": "sha256:" + "d" * 64}],
    }
    raw = json.dumps(manifest)
    response = {
        "images": [
            {
                "registryId": target["account"],
                "repositoryName": target["repository"],
                "imageId": {
                    "imageTag": target["tag"],
                    "imageDigest": "sha256:" + hashlib.sha256(raw.encode()).hexdigest(),
                },
                "imageManifest": raw,
                "imageManifestMediaType": MEDIA[0],
            }
        ],
        "failures": [],
    }
    token = base64.b64encode(b"AWS:offline-test-secret").decode()
    authorization = {
        "authorizationData": [
            {
                "proxyEndpoint": "https://" + target["registry"],
                "expiresAt": datetime.now(UTC) + timedelta(hours=1),
                "authorizationToken": token,
            }
        ]
    }
    return dict(
        binding=binding,
        image=image,
        target=target,
        repository=repository,
        response=response,
        authorization=authorization,
    )


def test_action_owned_target_is_separate_from_service_repository(case):
    t = case["target"]
    assert t["repository"] == "idp/holders/" + case["binding"]["action_id"]
    assert t["repository"] != "idp/services/" + case["binding"]["service_id"]
    assert t["tags"]["WriterAction"] == case["binding"]["action_id"]
    assert t["tag"] == "source-" + case["image"]["source_commit"]


@pytest.mark.parametrize(
    "key,value",
    [
        ("success", False),
        ("registry_upload_performed", True),
        ("holders_installed", 1),
        ("runtime_ready", True),
        ("source_commit", "main"),
        ("image_id", "latest"),
        ("checks", {"one": True}),
    ],
)
def test_unverified_or_previously_installed_image_refuses(case, key, value):
    image = case["image"] | {key: value}
    with pytest.raises(Rejected):
        publication_target(case["binding"], "111122223333", image)


@pytest.mark.parametrize(
    "key,value",
    [
        ("registryId", "999988887777"),
        ("repositoryName", "other"),
        ("repositoryUri", "other.invalid/image"),
        ("imageTagMutability", "MUTABLE"),
        ("encryptionConfiguration", {"encryptionType": "KMS"}),
        ("imageTagMutabilityExclusionFilters", [{"filter": "*"}]),
    ],
)
def test_repository_readback_cannot_change_scope_or_immutability(case, key, value):
    with pytest.raises(Rejected):
        repository_identity(case["target"], case["repository"] | {key: value})


def test_repository_created_at_is_part_of_retained_incarnation(case):
    first = repository_identity(case["target"], case["repository"])
    changed = case["repository"] | {"createdAt": case["repository"]["createdAt"] + timedelta(seconds=1)}
    assert first != repository_identity(case["target"], changed)


def test_returned_manifest_digest_matches_bytes_and_local_image_config(case):
    result = manifest_identity(case["target"], case["response"])
    assert result["image"] == case["target"]["repository_uri"] + "@" + result["manifest_digest"]


@pytest.mark.parametrize("change", ["digest", "config", "tag", "repository", "index", "failure", "duplicate"])
def test_digest_or_manifest_identity_mismatch_refuses(case, change):
    response = deepcopy(case["response"])
    image = response["images"][0]
    if change == "digest":
        image["imageId"]["imageDigest"] = "sha256:" + "e" * 64
    elif change == "config":
        value = json.loads(image["imageManifest"])
        value["config"]["digest"] = "sha256:" + "e" * 64
        image["imageManifest"] = json.dumps(value)
        image["imageId"]["imageDigest"] = (
            "sha256:" + hashlib.sha256(image["imageManifest"].encode()).hexdigest()
        )
    elif change == "tag":
        image["imageId"]["imageTag"] = "other"
    elif change == "repository":
        image["repositoryName"] = "other"
    elif change == "index":
        image["imageManifestMediaType"] = "application/vnd.oci.image.index.v1+json"
    elif change == "failure":
        response["failures"] = [{"failureCode": "ImageNotFound"}]
    else:
        response["images"].append(deepcopy(image))
    with pytest.raises(Rejected):
        manifest_identity(case["target"], response)


@pytest.mark.parametrize("change", ["registry", "expiry", "user", "encoding", "duplicate"])
def test_authorization_cannot_select_another_registry_or_expired_token(case, change):
    response = deepcopy(case["authorization"])
    value = response["authorizationData"][0]
    if change == "registry":
        value["proxyEndpoint"] = "https://other.invalid"
    elif change == "expiry":
        value["expiresAt"] = datetime.now(UTC) - timedelta(seconds=1)
    elif change == "user":
        value["authorizationToken"] = base64.b64encode(b"other:secret").decode()
    elif change == "encoding":
        value["authorizationToken"] = "not base64"
    else:
        response["authorizationData"].append(deepcopy(value))
    with pytest.raises((Rejected, ValueError)):
        registry_auth(case["target"], response)


def test_unknown_creation_is_never_retried_or_silently_acknowledged(case, tmp_path):
    path = tmp_path / "attempt.json"

    def save(record):
        durable_save(path, record)

    attempt = PublicationAttempt(case["target"], save, lambda _: None)
    attempt.dispatch("repository")
    reopened = PublicationAttempt(case["target"], save, lambda _: None, json.loads(path.read_text()))
    with pytest.raises(Rejected, match="no_resend"):
        reopened.dispatch("repository")
    with pytest.raises(Rejected, match="repository_required"):
        reopened.dispatch("push")
    assert "acknowledged" not in json.loads(path.read_text())["steps"]["repository"]


def test_save_reply_loss_keeps_dispatched_attempt_consumed(case, tmp_path):
    path = tmp_path / "attempt.json"

    def save(value):
        durable_save(path, value)
        if value["steps"]:
            raise OSError("saved but reply lost")

    attempt = PublicationAttempt(case["target"], save, lambda _: None)
    with pytest.raises(OSError):
        attempt.dispatch("repository")
    with pytest.raises(Rejected, match="attempt_changed"):
        attempt.dispatch("repository")
    reopened = PublicationAttempt(
        case["target"], lambda value: durable_save(path, value), lambda _: None, json.loads(path.read_text())
    )
    with pytest.raises(Rejected, match="no_resend"):
        reopened.dispatch("repository")


def test_push_reply_loss_never_authorizes_a_second_push(case, tmp_path):
    path = tmp_path / "attempt.json"
    attempt = PublicationAttempt(case["target"], lambda record: durable_save(path, record), lambda _: None)
    attempt.dispatch("repository")
    attempt.acknowledge("repository", case["repository"])
    attempt.dispatch("push")
    with pytest.raises(Rejected, match="no_resend"):
        attempt.dispatch("push")
    assert "acknowledged" not in json.loads(path.read_text())["steps"]["push"]


def test_registry_token_is_not_part_of_the_publication_journal(case, tmp_path):
    path = tmp_path / "attempt.json"
    attempt = PublicationAttempt(case["target"], lambda record: durable_save(path, record), lambda _: None)
    attempt.dispatch("repository")
    attempt.acknowledge("repository", case["repository"])
    config = registry_auth(case["target"], case["authorization"])
    assert (
        config["auths"][case["target"]["registry"]]["auth"]
        == case["authorization"]["authorizationData"][0]["authorizationToken"]
    )
    attempt.dispatch("push")
    attempt.acknowledge("push", case["response"])
    assert "offline-test-secret" not in path.read_text()
    assert case["authorization"]["authorizationData"][0]["authorizationToken"] not in path.read_text()


def test_creation_request_validates_against_the_installed_aws_api_model(case):
    from botocore.session import Session
    from botocore.validate import validate_parameters

    from platform_core.holder_registry import create_request

    shape = Session().get_service_model("ecr").operation_model("CreateRepository").input_shape
    validate_parameters(create_request(case["target"]), shape)


def test_replaced_local_lock_cannot_authorize_a_write(tmp_path):
    from scripts.publish_holder_image import locked

    directory = tmp_path / "publication"
    with locked(directory) as owned:
        (directory / "publication.lock").rename(directory / "old.lock")
        (directory / "publication.lock").touch(mode=0o600)
        with pytest.raises(Rejected, match="lock_changed"):
            owned()


def test_unknown_files_stop_publication_without_removing_them(tmp_path):
    from scripts.publish_holder_image import locked

    directory = tmp_path / "publication"
    with locked(directory) as owned:
        unexpected = directory / "unknown.json"
        unexpected.write_text("retained")
        with pytest.raises(Rejected, match="preserve_unknown"):
            owned()
    assert unexpected.read_text() == "retained"


def test_second_operator_cannot_acquire_the_same_publication_lock(tmp_path):
    from scripts.publish_holder_image import locked

    directory = tmp_path / "publication"
    with locked(directory):
        with pytest.raises(BlockingIOError):
            with locked(directory):
                pytest.fail("second operator entered")


def test_ecr_client_ignores_ambient_profiles_and_endpoint_overrides(monkeypatch):
    from types import SimpleNamespace

    from botocore.credentials import Credentials

    from scripts.publish_holder_image import ecr_client

    monkeypatch.setenv("AWS_PROFILE", "does-not-exist")
    monkeypatch.setenv("AWS_ENDPOINT_URL_ECR", "https://other.invalid")
    identity = SimpleNamespace(
        current=lambda: None, _credentials=Credentials("offline-key", "offline-secret")
    )
    client = ecr_client(identity)
    try:
        assert client.meta.endpoint_url == "https://api.ecr.us-east-1.amazonaws.com"
        assert client.meta.region_name == "us-east-1"
        assert client.meta.config.retries["total_max_attempts"] == 1
        assert client.meta.config.proxies == {}
        assert client._request_signer._credentials.access_key == "offline-key"
    finally:
        client.close()


@pytest.fixture
def command(case, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from botocore.exceptions import ClientError

    from scripts import publish_holder_image as pub

    target = case["target"]
    state = {
        "repository_created": False,
        "creates": 0,
        "pushes": 0,
        "temporary_configs": [],
        "failure": None,
        "clients": 0,
        "catalog_error": False,
        "selection_scope": "e" * 64,
        "selection_modes": [],
        "factory_calls": 0,
    }

    class Pool:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    class Catalog:
        def __init__(self, *args, **kwargs):
            self.binding = case["binding"]

        def inspect(self):
            return {"current_action_observed": True}

        def guard(self, binding):
            assert binding == case["binding"]

    class Reads:
        def __init__(self, *args, **kwargs):
            pass

        def _call(self, service, method):
            return {"Account": target["account"], "Arn": "original-actor"}

        def close(self):
            pass

    class Ecr:
        def __init__(self):
            state["clients"] += 1

        def describe_repositories(self, **kwargs):
            assert kwargs == {"registryId": target["account"], "repositoryNames": [target["repository"]]}
            if not state["repository_created"]:
                raise ClientError({"Error": {"Code": "RepositoryNotFoundException"}}, "DescribeRepositories")
            return {"repositories": [case["repository"]]}

        def create_repository(self, **kwargs):
            state["creates"] += 1
            state["repository_created"] = True
            if state["failure"] == "repository":
                raise TimeoutError("reply lost")
            return {"repository": case["repository"]}

        def list_tags_for_resource(self, **kwargs):
            return {"tags": [{"Key": k, "Value": v} for k, v in target["tags"].items()]}

        def get_authorization_token(self):
            return case["authorization"]

        def batch_get_image(self, **kwargs):
            return case["response"]

        def close(self):
            pass

    def catalog_factory(pool, settings):
        state["factory_calls"] += 1
        assert isinstance(pool, Pool) and settings.database == "original"
        if state["catalog_error"]:
            raise Rejected("writer_operator_catalog_incarnation")
        return Catalog()

    selection = SimpleNamespace(
        current=lambda: None, expected={"database": "original"}, catalog=catalog_factory
    )

    def select(root, *, preparation):
        assert root == tmp_path
        state["selection_modes"].append(preparation)
        selection.scope = state["selection_scope"]
        return selection

    identity = SimpleNamespace(
        context={"account_id": target["account"], "principal_arn": "original-actor"}, current=lambda: None
    )
    monkeypatch.setattr(pub, "ROOT", tmp_path)
    monkeypatch.setattr(pub, "RetainedWriterSelection", select)
    monkeypatch.setattr(pub, "RetainedAwsIdentity", lambda _: identity)
    monkeypatch.setattr(
        pub,
        "Settings",
        SimpleNamespace(
            load=lambda _: SimpleNamespace(
                host="127.0.0.1", database="original", conninfo=lambda _: "offline"
            )
        ),
    )
    monkeypatch.setattr(pub, "replace", lambda settings, **kwargs: settings)
    monkeypatch.setattr(pub, "committed", lambda _: "b" * 40)
    monkeypatch.setattr(pub, "FILES", [])
    monkeypatch.setattr(pub, "image_report", lambda _: (case["image"], "f" * 64))
    monkeypatch.setattr(pub, "ConnectionPool", Pool)
    monkeypatch.setattr(pub, "OriginalAwsReads", Reads)
    monkeypatch.setattr(pub, "ecr_client", lambda _: Ecr())

    def docker(args, **kwargs):
        if "push" in args:
            state["pushes"] += 1
            config = pub.Path(args[1]) / "config.json"
            state["temporary_configs"].append(config)
            assert config.stat().st_mode & 0o777 == 0o600
            assert json.loads(config.read_text()) == registry_auth(target, case["authorization"])
            journal = json.loads(next(tmp_path.rglob("attempt.json")).read_text())
            assert journal["steps"]["push"] == {"dispatched": True}
            if state["failure"] == "push":
                raise TimeoutError("reply lost")
        if "inspect" in args:
            return json.dumps([{"Id": case["image"]["image_id"]}]).encode()
        return b""

    monkeypatch.setattr(pub, "docker", docker)
    state["prepare"] = lambda preparation="recovery": pub.execute(
        SimpleNamespace(prepare=True, publish=None, image_report=tmp_path / "unused", preparation=preparation)
    )

    def publish(preparation="recovery"):
        plan = json.loads(next(tmp_path.rglob("plan.json")).read_text())
        pub.execute(
            SimpleNamespace(
                prepare=False,
                publish=pub.checksum(plan),
                image_report=tmp_path / "unused",
                preparation=preparation,
            )
        )

    state["publish"] = publish
    return state


def test_full_command_keeps_credentials_only_in_removed_private_config(command, tmp_path, capsys):
    command["prepare"]()
    command["publish"]()
    assert command["creates"] == command["pushes"] == 1
    assert all(not p.exists() for p in command["temporary_configs"])
    assert next(tmp_path.rglob("result.json")).is_file()
    for path in tmp_path.rglob("*.json"):
        assert "offline-test-secret" not in path.read_text()
        assert base64.b64encode(b"AWS:offline-test-secret").decode() not in path.read_text()
    assert "offline-test-secret" not in capsys.readouterr().out


@pytest.mark.parametrize("failure", ["repository", "push"])
def test_command_never_repeats_uncertain_external_write(command, tmp_path, failure):
    command["prepare"]()
    command["failure"] = failure
    with pytest.raises(TimeoutError):
        command["publish"]()
    with pytest.raises(Rejected, match="no_republish"):
        command["publish"]()
    assert command["creates"] == 1
    assert command["pushes"] == (1 if failure == "push" else 0)
    assert not list(tmp_path.rglob("result.json"))


def test_existing_repository_is_not_adopted_by_prepare(command, tmp_path):
    command["repository_created"] = True
    with pytest.raises(RuntimeError, match="preexisting_repository"):
        command["prepare"]()
    assert not list(tmp_path.rglob("plan.json"))
    assert command["creates"] == command["pushes"] == 0


@pytest.fixture
def exported(tmp_path):
    import gzip
    import io
    import tarfile

    from platform_core.holder_registry import local_artifact

    config = {
        "architecture": "amd64",
        "os": "linux",
        "rootfs": {"diff_ids": ["sha256:" + hashlib.sha256(b"original layer").hexdigest()]},
    }
    config_raw = json.dumps(config).encode()
    cfg = "sha256:" + hashlib.sha256(config_raw).hexdigest()
    layer = gzip.compress(b"original layer", mtime=0)
    layer_digest = "sha256:" + hashlib.sha256(layer).hexdigest()
    manifest = {
        "schemaVersion": 2,
        "mediaType": MEDIA[1],
        "config": {"digest": cfg},
        "layers": [{"digest": layer_digest, "size": len(layer)}],
    }
    raw = json.dumps(manifest).encode()
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()

    def create(backend="containerd", tamper=None):
        path = tmp_path / ("export-" + str(uuid4()) + ".tar")
        if backend == "containerd":
            config_name = "blobs/sha256/" + cfg[7:]
            layer_name = "blobs/sha256/" + layer_digest[7:]
            objects = {config_name: config_raw, layer_name: layer, "blobs/sha256/" + digest[7:]: raw}
            inspect = {"Id": digest, "Descriptor": {"digest": digest, "mediaType": MEDIA[1]}}
        else:
            config_name, layer_name = "config.json", "layer.tar"
            objects = {config_name: config_raw, layer_name: b"original layer"}
            inspect = {"Id": cfg}
        if tamper == "layer":
            objects[layer_name] = b"replaced layer"
        if tamper == "config":
            objects[config_name] = config_raw + b" "
        if tamper == "descriptor":
            inspect["Descriptor"]["mediaType"] = "application/vnd.oci.image.index.v1+json"
        objects["manifest.json"] = json.dumps([{"Config": config_name, "Layers": [layer_name]}]).encode()
        with tarfile.open(path, "w") as archive:
            for name, value in objects.items():
                info = tarfile.TarInfo(name)
                info.size = len(value)
                archive.addfile(info, io.BytesIO(value))
        return local_artifact(inspect, path), json.loads(raw), digest, cfg

    return create


@pytest.mark.parametrize("backend", ["containerd", "legacy"])
def test_export_chain_distinguishes_manifest_and_configuration_ids(exported, backend):
    identity, manifest, digest, cfg = exported(backend)
    assert identity["configuration_digest"] == cfg
    assert identity["verified_layers"] == 1
    assert identity["manifest_digest"] == (digest if backend == "containerd" else None)
    assert identity["engine_image_id"] == (digest if backend == "containerd" else cfg)


@pytest.mark.parametrize("tamper", ["layer", "config", "descriptor"])
def test_exported_content_or_descriptor_tampering_refuses(exported, tamper):
    with pytest.raises(Rejected):
        exported(tamper=tamper)


def test_containerd_manifest_config_chain_is_accepted_without_treating_id_as_config(case, exported):
    identity, manifest, digest, cfg = exported()
    image = case["image"] | {"image_id": digest, "artifact_identity": identity}
    target = publication_target(case["binding"], "111122223333", image)
    response = deepcopy(case["response"])
    returned = response["images"][0]
    returned["imageManifest"] = json.dumps(manifest)
    returned["imageManifestMediaType"] = MEDIA[1]
    returned["imageId"]["imageDigest"] = digest
    assert manifest_identity(target, response)["manifest_digest"] == digest
    assert target["configuration_digest"] == cfg != target["image_id"]


def test_same_config_with_a_different_published_manifest_is_not_accepted(case, exported):
    identity, manifest, digest, cfg = exported()
    target = publication_target(
        case["binding"], "111122223333", case["image"] | {"image_id": digest, "artifact_identity": identity}
    )
    response = deepcopy(case["response"])
    returned = response["images"][0]
    manifest["layers"][0]["digest"] = "sha256:" + "e" * 64
    raw = json.dumps(manifest)
    returned.update(imageManifest=raw, imageManifestMediaType=MEDIA[1])
    returned["imageId"]["imageDigest"] = "sha256:" + hashlib.sha256(raw.encode()).hexdigest()
    with pytest.raises(Rejected, match="original_manifest_changed"):
        manifest_identity(target, response)


def test_failed_docker_diagnostic_removes_token_and_password(monkeypatch, tmp_path):
    import subprocess

    from scripts import publish_holder_image as pub

    config = tmp_path / "docker"
    config.mkdir(mode=0o700)
    token = base64.b64encode(b"AWS:offline-password").decode()
    (config / "config.json").write_text(json.dumps({"auths": {"registry.invalid": {"auth": token}}}))
    monkeypatch.setattr(pub, "ROOT", tmp_path)
    monkeypatch.setattr(
        pub.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args, 1, b"", ("denied " + token + " offline-password").encode()
        ),
    )
    with pytest.raises(Rejected):
        pub.docker(["--config", str(config), "push", "registry.invalid/example"])
    files = list((tmp_path / ".local/ci/holder-registry-diagnostics").glob("*.json"))
    assert len(files) == 1
    assert token not in files[0].read_text() and "offline-password" not in files[0].read_text()
    assert "denied" in files[0].read_text()


def test_initial_preparation_and_scope_are_pinned_without_external_writes(command, tmp_path):
    command["prepare"]("initial")
    plan = json.loads(next(tmp_path.rglob("plan.json")).read_text())
    assert plan["preparation"] == "initial"
    assert plan["selection_scope_sha256"] == command["selection_scope"]
    assert command["selection_modes"] == ["initial"]
    assert command["factory_calls"] == 1
    assert command["creates"] == command["pushes"] == 0


def test_publish_cannot_switch_from_initial_to_recovery(command, tmp_path):
    command["prepare"]("initial")
    with pytest.raises(Rejected, match="review_changed"):
        command["publish"]("recovery")
    assert command["creates"] == command["pushes"] == 0
    assert not list(tmp_path.rglob("attempt.json"))


def test_publish_cannot_change_original_selection_scope(command, tmp_path):
    command["prepare"]("initial")
    command["selection_scope"] = "d" * 64
    with pytest.raises(Rejected, match="review_changed"):
        command["publish"]("initial")
    assert command["creates"] == command["pushes"] == 0
    assert not list(tmp_path.rglob("attempt.json"))


def test_catalog_identity_refusal_precedes_registry_client_or_write(command, tmp_path):
    command["catalog_error"] = True
    with pytest.raises(Rejected, match="catalog_incarnation"):
        command["prepare"]("initial")
    assert command["clients"] == command["creates"] == command["pushes"] == 0
    assert not list(tmp_path.rglob("plan.json"))


@pytest.mark.parametrize("preparation", [None, "initial"])
@pytest.mark.parametrize("action", ["prepare", "publish"])
def test_cli_passes_explicit_selection_for_both_actions(monkeypatch, preparation, action):
    from scripts import publish_holder_image as pub

    calls = []
    monkeypatch.setattr(pub, "execute", calls.append)
    argv = ["--image-report", "/reviewed/report.json", "--" + action]
    if action == "publish":
        argv.append("a" * 64)
    if preparation is not None:
        argv += ["--preparation", preparation]
    pub.main(argv)
    assert len(calls) == 1 and calls[0].preparation == (preparation or "recovery")


def test_cli_has_no_automatic_preparation_fallback(monkeypatch):
    from scripts import publish_holder_image as pub

    calls = []
    monkeypatch.setattr(pub, "execute", calls.append)
    with pytest.raises(SystemExit):
        pub.main(["--prepare", "--image-report", "/reviewed/report.json", "--preparation", "automatic"])
    assert not calls


def test_expired_plan_is_not_made_reusable_by_a_matching_hash(command, tmp_path):
    command["prepare"]("initial")
    path = next(tmp_path.rglob("plan.json"))
    plan = json.loads(path.read_text())
    plan["prepared_at"] = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    durable_save(path, plan)
    with pytest.raises(Rejected, match="review_expired"):
        command["publish"]("initial")
    assert command["creates"] == command["pushes"] == 0
    assert not list(tmp_path.rglob("attempt.json"))

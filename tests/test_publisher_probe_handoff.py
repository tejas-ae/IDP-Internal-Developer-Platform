# ruff: noqa: F401, F811
"""Real persistent TLS and original journals; AWS/issuer responses are simulated."""

import json
from copy import deepcopy
from datetime import timedelta

import pytest
from test_ecr_write_probes import Registry
from test_writer_mailbox import setup as mailbox_case
from test_writer_runtime import (
    acquisition_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    case,
    certificates,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
)
from test_writer_runtime import setup as runtime_case

from platform_core import publisher_probe_handoff as bridge
from platform_core.deletion_inventory import checksum
from platform_core.ecr_probe_journal import EcrProbeJournal
from platform_core.publisher_probe_handoff import OperatorPublisherProbes
from platform_core.runner_contract import Rejected
from platform_core.writer_remote import _read


@pytest.fixture
def setup(runtime_case):
    s = runtime_case
    s["probes_journal"] = EcrProbeJournal(s["driver"], create=True)
    s["registry"] = Registry(s["probes_journal"])
    return s


def connect(s, kind="publisher"):
    return s["connection"](kind)


def start(s, operator, record):
    record["client"].publisher_api = s["registry"]
    operator.open()
    operator.acquire("old")
    return OperatorPublisherProbes(operator, s["probes_journal"])


def test_full_baseline_keeps_actual_credentials_and_five_mib_tar_inside_holder(setup):
    s = setup
    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        layer = probes.prepare_layer("baseline", stage_part=True, complete=True)
        digest = s["registry"].image["imageId"]["imageDigest"]
        manifest = probes.prepare_manifest("baseline", digest)
        receipt = probes.publish_baseline_manifest("baseline")
        assert layer["state"] == "completed" and layer["size"] == 5242880
        assert manifest["image_digest"] == digest and receipt["outcome"] == "allowed"
        assert receipt["permission_denial_verified"] is False
        held = record["client"].publisher_probes
        assert held.probes.old is s["holders"]["publisher"].held["old"]
        assert len(held.probes.fixtures["baseline"]["raw"]) == 5242880
        assert not s["driver"].held
        operator.finish()
    assert not record["errors"]
    rows = s["probes_journal"].read()
    assert len(rows["commands"]) == 3 and len(rows["requests"]) == 6
    assert all(v["state"] == "checked" for v in rows["commands"].values())
    saved = s["probes_journal"].path.read_text()
    for secret in ["SecretAccessKey", "SessionToken", "layerPartBlob", "imageManifest", "fixture-secret"]:
        assert secret not in saved
    assert len(s["registry"].tags) == 1


@pytest.mark.parametrize("later", [False, True])
@pytest.mark.parametrize("repository", [False, True])
def test_all_four_denials_keep_selected_old_or_later_session_and_barrier(setup, later, repository):
    s = setup
    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        probes.prepare_layer("part")
        probes.prepare_layer("completion", stage_part=True)
        probes.prepare_manifest("manifest", s["registry"].image["imageId"]["imageDigest"])
        s["driver"].publisher.install("identity")
        if later:
            operator.acquire("later")
        if repository:
            s["driver"].publisher.install("repository")
        s["registry"].error = "AccessDeniedException"
        for operation, name in [
            ("InitiateLayerUpload", "begin"),
            ("UploadLayerPart", "part"),
            ("CompleteLayerUpload", "completion"),
            ("PutImage", "manifest"),
        ]:
            result = probes.deny(operation, name, sample="later" if later else "old")
            assert result["outcome"] == "denied" and result["permission_denial_verified"] is False
        operator.finish()
    assert not record["errors"]
    denied = [v for v in s["probes_journal"].read()["requests"].values() if v["intent"]["mode"] == "denial"]
    assert len(denied) == 4 and len({v["intent"]["context_sha256"] for v in denied}) == 1
    assert all(v["intent"]["sample"] == ("later" if later else "old") for v in denied)
    assert not s["driver"].held


@pytest.mark.parametrize(
    "code",
    [
        "ExpiredToken",
        "InvalidLayerPartException",
        "LayersNotFoundException",
        "ServerException",
        "unclassified",
    ],
)
def test_other_errors_cannot_count_as_denial_and_stop_without_resend(setup, code):
    s = setup
    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        s["driver"].publisher.install("identity")
        s["registry"].error = code
        with pytest.raises(Rejected):
            probes.deny("InitiateLayerUpload", "begin", sample="old")
    d = s["probes_journal"].read()
    assert len(d["requests"]) == 1 and next(iter(d["requests"].values()))["state"] == "returned"
    assert next(iter(d["requests"].values()))["result"]["outcome"] == "uncertain"
    assert next(iter(d["commands"].values()))["state"] == "dispatched"
    assert len(s["registry"].calls) == 1


def test_unexpected_success_keeps_accepted_upload_id_without_calling_again(setup):
    s = setup
    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        s["driver"].publisher.install("identity")
        with pytest.raises(Rejected):
            probes.deny("InitiateLayerUpload", "begin", sample="old")
    d = s["probes_journal"].read()
    row = next(iter(d["requests"].values()))
    assert row["result"]["outcome"] == "allowed" and row["state"] == "checked"
    assert row["result"]["response"]["upload_id"] in s["registry"].uploads
    assert len(s["registry"].calls) == 1


def test_new_bridge_cannot_replay_even_a_fully_checked_command(setup):
    s = setup
    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        probes.prepare_layer("first")
        again = OperatorPublisherProbes(operator, s["probes_journal"])
        with pytest.raises(Rejected):
            again.prepare_layer("first")
    assert len(s["registry"].calls) == 1
    assert len(s["probes_journal"].read()["commands"]) == 1


def test_holder_failure_after_api_preserves_accepted_result_before_identity_check(setup, monkeypatch):
    s = setup
    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        session = s["holders"]["publisher"].held["old"]
        original = session.verify

        def after():
            monkeypatch.setattr(session, "verify", lambda: (_ for _ in ()).throw(Rejected("changed")))

        s["registry"].after = after
        with pytest.raises(Rejected):
            probes.prepare_layer("first")
        monkeypatch.setattr(session, "verify", original)
    d = s["probes_journal"].read()
    row = next(iter(d["requests"].values()))
    assert row["state"] == "returned" and row["result"]["outcome"] == "allowed"
    assert row["result"]["response"]["upload_id"] in s["registry"].uploads


def test_unconfirmed_sample_cannot_reach_aws(setup):
    s = setup
    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        s["driver"].publisher.install("identity")
        with pytest.raises(Rejected):
            probes.deny("InitiateLayerUpload", "first", sample="later")
    assert not s["registry"].calls
    assert not s["probes_journal"].read()["requests"]


def test_preparation_after_identity_barrier_refuses_before_aws(setup):
    s = setup
    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        s["driver"].publisher.install("identity")
        with pytest.raises(Rejected):
            probes.prepare_layer("first")
    assert not s["registry"].calls


def test_runner_connection_never_accepts_publisher_extension(setup):
    s = setup
    with connect(s, "runner") as (operator, record):
        operator.open()
        with pytest.raises(Rejected):
            OperatorPublisherProbes(operator, s["probes_journal"])
        operator.finish()
    assert not record["errors"] and not s["registry"].calls


@pytest.mark.parametrize(
    "change",
    [
        lambda e: e.update(action="arbitrary"),
        lambda e: e.update(sample="later"),
        lambda e: e["options"].update(stage_part=1),
        lambda e: e["options"].update(complete=True),
        lambda e: e.update(name="../outside"),
    ],
)
def test_invalid_command_is_rejected_before_command_history_or_aws(setup, change):
    s = setup
    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        original = bridge._envelope

        def validate(e, binding, scope=None):
            change(e)
            return original(e, binding, scope)

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(bridge, "_envelope", validate)
            with pytest.raises(Rejected):
                probes.prepare_layer("first")
        operator.finish()
    assert not s["probes_journal"].read().get("commands") and not s["registry"].calls


def test_malformed_result_never_persists_unapproved_response_fields(setup, monkeypatch):
    s = setup
    send = bridge._send
    marker = "unapproved-private-response-field"

    def change(channel, raw, limit, budget):
        value = json.loads(raw)
        if set(value) == {"outcome", "response", "response_sha256", "aws_error"}:
            value["response"] = {"SecretAccessKey": marker}
            raw = bridge._canonical(value)
        return send(channel, raw, limit, budget)

    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        monkeypatch.setattr(bridge, "_send", change)
        with pytest.raises(Rejected):
            probes.prepare_layer("first")
    assert marker not in s["probes_journal"].path.read_text()


@pytest.mark.parametrize("point", ["dispatch", "result"])
def test_lost_acknowledgement_preserves_slot_without_replay(setup, monkeypatch, point):
    s = setup
    send = bridge._send

    def fail(channel, raw, limit, budget):
        value = json.loads(raw)
        if (point == "dispatch" and set(value) == {"schema", "call_sha256", "request_key"}) or (
            point == "result"
            and set(value)
            == {
                "outcome",
                "response",
                "request_sha256",
                "journal_record_sha256",
                "permission_denial_verified",
            }
        ):
            raise Rejected("injected lost acknowledgement")
        return send(channel, raw, limit, budget)

    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        monkeypatch.setattr(bridge, "_send", fail)
        with pytest.raises(Rejected):
            probes.prepare_layer("first")
    row = next(iter(s["probes_journal"].read()["requests"].values()))
    assert row["state"] == ("dispatched" if point == "dispatch" else "checked")
    assert len(s["registry"].calls) == (0 if point == "dispatch" else 1)
    assert next(iter(s["probes_journal"].read()["commands"].values()))["state"] == "dispatched"


@pytest.mark.parametrize(
    "change",
    [
        lambda v: v["scope"].update(registryId="000000000000"),
        lambda v: v.update(operation="PutImage"),
        lambda v: v["session"].update(session_sha256="0" * 64),
        lambda v: v.update(mode="denial"),
        lambda v: v.update(request_sha256="not-a-hash"),
    ],
)
def test_changed_call_scope_or_session_is_rejected_before_aws(setup, monkeypatch, change):
    s = setup
    send = bridge._send

    def alter(channel, raw, limit, budget):
        value = json.loads(raw)
        if set(value) == {"operation", "label", "expected", "mode", "request_sha256", "scope", "session"}:
            change(value)
            raw = bridge._canonical(value)
        return send(channel, raw, limit, budget)

    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        monkeypatch.setattr(bridge, "_send", alter)
        with pytest.raises(Rejected):
            probes.prepare_layer("first")
    assert not s["registry"].calls and not s["probes_journal"].read()["requests"]


def test_checked_command_cannot_lose_its_original_request_links(setup):
    s = setup
    with connect(s) as (operator, record):
        probes = start(s, operator, record)
        probes.prepare_layer("first")
        operator.finish()
    path = s["probes_journal"].path
    value = json.loads(path.read_text())
    next(iter(value["commands"].values()))["request_keys"] = []
    path.write_text(json.dumps(value))
    with pytest.raises(Rejected):
        s["probes_journal"].read()


def test_runner_keeps_original_sixteen_command_ceiling(setup):
    from platform_core.writer_runtime import RUNNER_MAX_COMMANDS

    s = setup
    with connect(s, "runner") as (operator, record):
        operator.open()
        operator.sequence = RUNNER_MAX_COMMANDS
        with pytest.raises(Rejected):
            operator.acquire("old")
    assert not s["registry"].calls and len(record["tokens"]) == 1


def test_complete_matrix_over_bounded_mailbox_keeps_large_bodies_in_holder(
    mailbox_case, certificates, request, monkeypatch
):
    import threading

    from platform_core import (
        ecr_probe_journal,
        writer_auth,
        writer_exchange,
        writer_mailbox,
        writer_remote,
        writer_runtime,
    )
    from platform_core.writer_mailbox import S3MailboxSocket
    from platform_core.writer_runtime import HolderRuntime, OperatorHolderConnection

    failures = []
    original_require = bridge.require

    def traced(condition, code):
        if not condition:
            failures.append(code)
        return original_require(condition, code)

    for module in [
        bridge,
        ecr_probe_journal,
        writer_auth,
        writer_exchange,
        writer_mailbox,
        writer_remote,
        writer_runtime,
    ]:
        monkeypatch.setattr(module, "require", traced)
    state = mailbox_case
    s = state["original"]
    journal = EcrProbeJournal(s["driver"], create=True)
    registry = Registry(journal)
    errors = []
    results = []
    with (
        S3MailboxSocket(state["op"], seconds=120) as op_route,
        S3MailboxSocket(state["holder"], seconds=120) as holder_route,
    ):
        client = HolderRuntime(
            s["holders"]["publisher"],
            {
                "address": "127.0.0.1",
                "port": 15443,
                "server_name": "operator.test",
                "certificate_sha256": certificates["pin"],
            },
            certificates["ca"],
            lambda audience: s["sign"]("publisher"),
            connected_socket=holder_route.connection,
            publisher_api=registry,
        )

        def run():
            try:
                results.append(client.run())
            except Exception as error:
                errors.append(error)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        operator = OperatorHolderConnection(
            s["remote_acquisition"], s["journal"], "publisher", op_route.connection, certificates["server"]()
        )
        try:
            operator.open()
            operator.acquire("old")
            probes = OperatorPublisherProbes(operator, journal)
            probes.prepare_layer("baseline", stage_part=True, complete=True)
            digest = registry.image["imageId"]["imageDigest"]
            probes.prepare_manifest("baseline", digest)
            probes.publish_baseline_manifest("baseline")
            for prefix in ["identity-old", "identity-later", "repository-old", "repository-later"]:
                probes.prepare_layer(prefix + "-part")
                probes.prepare_layer(prefix + "-complete", stage_part=True)
                probes.prepare_manifest(prefix + "-manifest", digest)
            s["driver"].publisher.install("identity")
            operator.acquire("later")
            registry.error = "AccessDenied"
            for barrier in ["identity", "repository"]:
                if barrier == "repository":
                    s["driver"].publisher.install("repository")
                for sample in ["old", "later"]:
                    prefix = barrier + "-" + sample
                    for operation, suffix in [
                        ("InitiateLayerUpload", "begin"),
                        ("UploadLayerPart", "part"),
                        ("CompleteLayerUpload", "complete"),
                        ("PutImage", "manifest"),
                    ]:
                        probes.deny(operation, prefix + "-" + suffix, sample=sample)
            operator.observe("old")
            operator.observe("later")
            operator.finish()
        finally:
            operator.close()
            holder_route.close()
            op_route.close()
            thread.join(5)
            assert not thread.is_alive()
            request.node.user_properties.append(("failure_codes", repr(failures)))
            request.node.user_properties.append(("operator_sequence", operator.sequence))
            request.node.user_properties.append(("registry_calls", len(registry.calls)))
            request.node.user_properties.append(
                ("mailbox_requests_at_close", op_route.counts["requests"] + holder_route.counts["requests"])
            )
        assert not errors and results[0]["permission_denial_verified"] is False
        total = op_route.counts["sent_bytes"] + holder_route.counts["sent_bytes"]
        assert total < 2097152
        from platform_core.writer_mailbox import HEADER

        maximum = max(HEADER.unpack(raw[: HEADER.size])[2] for raw in state["versions"])
        assert maximum >= 128
        request.node.user_properties.append(("largest_mailbox_sequence", maximum))
        request.node.user_properties.append(("mailbox_stream_bytes", total))
        request.node.user_properties.append(
            ("mailbox_http_requests", op_route.counts["requests"] + holder_route.counts["requests"])
        )
        request.node.user_properties.append(("original_probe_journal_bytes", journal.path.stat().st_size))
    value = journal.read()
    assert len(value["commands"]) == 31 and len(value["requests"]) == 42
    assert sum(v["result"]["outcome"] == "denied" for v in value["requests"].values()) == 16
    assert all(v["state"] == "checked" for v in value["commands"].values())
    assert not s["driver"].held and journal.path.stat().st_size < 131072

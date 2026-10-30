"""Carry fixed publisher probes while credentials and fixtures stay in the job.

The original operator records every command and AWS request before its send.
Results remain holder reports, never independent denial or SQL admission proof.
"""

import secrets
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

from platform_core.delete_guard import canonical_uuid
from platform_core.deletion_inventory import checksum, require
from platform_core.ecr_probe_journal import DENIALS, ERRORS, WRITES, EcrProbeJournal, _digest, _response
from platform_core.web_identity import AwsFailure
from platform_core.writer_acquisition_tls import _deadline
from platform_core.writer_exchange import BODY_LIMIT, _canonical, _receive, _send
from platform_core.writer_messages import SESSION, _hash, _json, _stamp
from platform_core.writer_remote import _session

SNAPSHOT = SESSION | {"started_at", "observed_at", "permission_denial_verified"}
ENVELOPE = {
    "schema",
    "command",
    "command_id",
    "challenge",
    "kind",
    "sample",
    "binding_sha256",
    "holder_selection_sha256",
    "action",
    "name",
    "options",
    "created_at",
    "expires_at",
}


def _plan(e):
    action, name, options, sample = (e[k] for k in ("action", "name", "options", "sample"))
    import re

    require(isinstance(name, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,47}", name), "probe_handoff_name")
    require(isinstance(options, dict) and sample in {"old", "later"}, "probe_handoff_options")
    if action == "prepare_layer":
        require(
            sample == "old"
            and set(options) == {"stage_part", "complete"}
            and all(type(v) is bool for v in options.values())
            and (not options["complete"] or options["stage_part"]),
            "probe_handoff_layer_options",
        )
        calls = [("InitiateLayerUpload", name + "-begin", "allowed")]
        if options["stage_part"]:
            calls.append(("UploadLayerPart", name + "-part", "allowed"))
        if options["complete"]:
            calls.append(("CompleteLayerUpload", name + "-complete", "allowed"))
    elif action == "prepare_manifest":
        require(
            sample == "old" and set(options) == {"digest"} and _digest(options["digest"]),
            "probe_handoff_manifest_options",
        )
        calls = [("BatchGetImage", name + "-read", "allowed"), ("DescribeImages", name + "-unused", "absent")]
    elif action == "publish_baseline_manifest":
        require(sample == "old" and not options, "probe_handoff_baseline_options")
        calls = [("PutImage", name + "-baseline", "allowed")]
    else:
        require(
            action == "deny" and set(options) == {"operation"} and options["operation"] in WRITES,
            "probe_handoff_denial_options",
        )
        calls = [(options["operation"], name + "-denial", "denied")]
    return [
        (op, label, expected, "denial" if action == "deny" else "prepare") for op, label, expected in calls
    ]


def _envelope(e, binding, scope=None):
    require(
        isinstance(e, dict)
        and set(e) == ENVELOPE
        and type(e["schema"]) is int
        and e["schema"] == 1
        and e["command"] == "publisher_probe"
        and e["kind"] == "publisher"
        and canonical_uuid(e["command_id"])
        and _hash(e["challenge"])
        and e["binding_sha256"] == checksum(binding)
        and _hash(e["holder_selection_sha256"])
        and (scope is None or e["holder_selection_sha256"] == scope)
        and 0 < (_stamp(e["expires_at"]) - _stamp(e["created_at"])).total_seconds() <= 30,
        "probe_handoff_envelope",
    )
    return _plan(e)


def _logical(e):
    return checksum({k: e[k] for k in ("action", "name", "sample", "options")})


def _summary(e, value):
    require(isinstance(value, dict), "probe_handoff_summary")
    if e["action"] == "prepare_layer":
        options = e["options"]
        valid = (
            set(value) == {"name", "state", "size", "layer_digest"}
            and value["name"] == e["name"]
            and value["size"] == 5242880
            and type(value["size"]) is int
            and _digest(value["layer_digest"])
            and value["state"]
            == ("completed" if options["complete"] else "staged" if options["stage_part"] else "open")
        )
    elif e["action"] == "prepare_manifest":
        import re

        valid = (
            set(value) == {"name", "image_digest", "image_tag"}
            and value["name"] == e["name"]
            and value["image_digest"] == e["options"]["digest"]
            and isinstance(value["image_tag"], str)
            and re.fullmatch(r"idp-probe-[a-f0-9]{32}", value["image_tag"])
        )
    else:
        valid = (
            set(value)
            == {
                "outcome",
                "response",
                "request_sha256",
                "journal_record_sha256",
                "permission_denial_verified",
            }
            and value["outcome"] == ("denied" if e["action"] == "deny" else "allowed")
            and _hash(value["request_sha256"])
            and _hash(value["journal_record_sha256"])
            and value["permission_denial_verified"] is False
        )
        if valid and value["outcome"] == "denied":
            valid = value["response"] is None
        elif valid:
            _response("PutImage", value["response"])
    require(valid, "probe_handoff_summary")
    require(len(_canonical(value)) <= 2048, "probe_handoff_summary_size")
    return deepcopy(value)


def _result(operation, value):
    require(
        isinstance(value, dict)
        and set(value) == {"outcome", "response", "response_sha256", "aws_error"}
        and value["outcome"] in {"allowed", "denied", "absent", "invalid", "uncertain"}
        and (value["response_sha256"] is None or _hash(value["response_sha256"]))
        and (value["aws_error"] is None or value["aws_error"] in ERRORS),
        "probe_handoff_result",
    )
    if value["outcome"] == "allowed":
        _response(operation, value["response"])
        require(_hash(value["response_sha256"]) and value["aws_error"] is None, "probe_handoff_result")
    else:
        require(value["response"] is None, "probe_handoff_result")
    require(value["outcome"] != "denied" or value["aws_error"] in DENIALS, "probe_handoff_explicit_denial")
    require(
        value["outcome"] != "absent"
        or operation == "DescribeImages"
        and value["aws_error"] == "ImageNotFoundException",
        "probe_handoff_explicit_absence",
    )
    return deepcopy(value)


def _receipt(row):
    return {
        "outcome": row["result"]["outcome"],
        "response": deepcopy(row["result"]["response"]),
        "request_sha256": row["intent"]["request_sha256"],
        "journal_record_sha256": checksum(row),
        "permission_denial_verified": False,
    }


def validate_commands(commands, binding, requests=None):
    require(isinstance(commands, dict) and len(commands) <= 48, "probe_handoff_command_history")
    logical, identifiers, challenges, used = set(), set(), set(), set()
    for key, row in commands.items():
        require(
            isinstance(row, dict) and row.get("state") in {"dispatched", "returned", "checked"},
            "probe_handoff_command_record",
        )
        require(
            set(row)
            == {"state", "envelope", "request_keys"}
            | ({"summary"} if row["state"] != "dispatched" else set()),
            "probe_handoff_command_record",
        )
        e = row["envelope"]
        calls = _envelope(e, binding)
        require(
            key == checksum(e)
            and _logical(e) not in logical
            and e["command_id"] not in identifiers
            and e["challenge"] not in challenges,
            "probe_handoff_command_replay",
        )
        logical.add(_logical(e))
        identifiers.add(e["command_id"])
        challenges.add(e["challenge"])
        keys = row["request_keys"]
        require(
            isinstance(keys, list)
            and len(keys) <= len(calls)
            and all(_hash(v) and v not in used for v in keys)
            and len(set(keys)) == len(keys),
            "probe_handoff_request_history",
        )
        used.update(keys)
        if requests is not None:
            for index, request_key in enumerate(keys):
                require(request_key in requests, "probe_handoff_request_missing")
                intent = requests[request_key]["intent"]
                require(
                    tuple(intent[k] for k in ("operation", "label", "expected", "mode")) == calls[index]
                    and intent["sample"] == e["sample"],
                    "probe_handoff_request_plan_changed",
                )
        if row["state"] != "dispatched":
            _summary(e, row["summary"])
            require(len(keys) == len(calls), "probe_handoff_incomplete_command")
            if requests is not None:
                require(
                    all(
                        requests[k]["state"] == "checked"
                        and requests[k]["result"]["outcome"] == requests[k]["intent"]["expected"]
                        for k in keys
                    ),
                    "probe_handoff_unchecked_request",
                )
                if e["action"] in {"deny", "publish_baseline_manifest"}:
                    require(row["summary"] == _receipt(requests[keys[-1]]), "probe_handoff_summary_record")


class OperatorPublisherProbes:
    """An extension of one original publisher connection and its existing journal."""

    def __init__(self, connection, journal):
        from platform_core.writer_runtime import OperatorHolderConnection

        require(
            isinstance(connection, OperatorHolderConnection)
            and connection.kind == "publisher"
            and isinstance(journal, EcrProbeJournal)
            and connection.remote.coordinator is journal.coordinator
            and connection.remote.verifier is connection.journal.verifier,
            "probe_handoff_original_components",
        )
        self.connection, self.journal = connection, journal
        self._original = (
            connection,
            journal,
            journal.coordinator,
            connection.remote,
            connection.remote.verifier,
        )
        self.poisoned = False

    def prepare_layer(self, name, *, stage_part=False, complete=False):
        return self._command("prepare_layer", name, "old", {"stage_part": stage_part, "complete": complete})

    def prepare_manifest(self, name, digest):
        return self._command("prepare_manifest", name, "old", {"digest": digest})

    def publish_baseline_manifest(self, name):
        return self._command("publish_baseline_manifest", name, "old", {})

    def deny(self, operation, name, *, sample):
        return self._command("deny", name, sample, {"operation": operation})

    def _context(self, sample, snapshot, budget):
        c = self.journal.coordinator
        role = {k: c.publisher.selected["role"][k] for k in ("name", "arn", "id")}
        _session(
            snapshot, {"kind": "publisher", "role": role, "created_at": budget.started.isoformat()}, c.clock()
        )
        self.connection.remote.verifier._current("publisher")
        return self.journal._context(sample, budget, lambda: snapshot)

    def _begin(self, key, e, call, budget):
        journal, c = self.journal, self.journal.coordinator
        d = journal._load()
        require(
            all(
                v["state"] == "checked" and v["result"]["outcome"] == v["intent"]["expected"]
                for v in d["requests"].values()
            )
            and len(d["requests"]) < 48,
            "probe_handoff_unresolved_request",
        )
        require(
            isinstance(call, dict)
            and set(call) == {"operation", "label", "expected", "mode", "request_sha256", "scope", "session"}
            and _hash(call["request_sha256"]),
            "probe_handoff_call",
        )
        row = d["commands"][key]
        calls = _plan(e)
        require(
            len(row["request_keys"]) < len(calls)
            and tuple(call[k] for k in ("operation", "label", "expected", "mode"))
            == calls[len(row["request_keys"])]
            and call["scope"]
            == {
                "registryId": journal.target["repository"]["arn"].split(":")[4],
                "repositoryName": journal.target["repository"]["name"],
            },
            "probe_handoff_fixed_call",
        )
        context = self._context(e["sample"], call["session"], budget)
        require(
            context["identity_observed"] if e["action"] == "deny" else context["prepared"],
            "ecr_probe_barrier_order",
        )
        logical = checksum(
            {
                "context": context,
                "sample": e["sample"],
                "operation": call["operation"],
                "label": call["label"],
            }
        )
        require(
            all(v["intent"]["logical_sha256"] != logical for v in d["requests"].values()),
            "ecr_probe_replay_refused",
        )
        intent = {
            "request_id": str(uuid4()),
            "operation": call["operation"],
            "label": call["label"],
            "sample": e["sample"],
            "expected": call["expected"],
            "mode": call["mode"],
            "request_sha256": call["request_sha256"],
            "context_sha256": checksum(context),
            "session_sha256": context["session_sha256"],
            "logical_sha256": logical,
            "created_at": c.clock().isoformat(),
        }
        request_key = checksum(intent)
        d["requests"][request_key] = {"state": "dispatched", "intent": intent}
        row["request_keys"].append(request_key)
        journal._save(d)
        require(
            self._context(e["sample"], call["session"], budget) == context,
            "ecr_probe_scope_changed_after_dispatch",
        )
        return request_key, context

    def _call(self, key, e, call, budget):
        conn, journal, c = self.connection, self.journal, self.journal.coordinator
        with c._lock():
            request_key, context = self._begin(key, e, call, budget)
            ack = {"schema": 1, "call_sha256": checksum(call), "request_key": request_key}
            _send(conn.channel, _canonical(ack), BODY_LIMIT, budget)
            value = _result(call["operation"], _json(_receive(conn.channel, BODY_LIMIT, budget)))
            d = journal._load()
            row = d["requests"][request_key]
            row.update(state="returned", result=value | {"returned_at": c.clock().isoformat()})
            # Preserve identifiers before later token, session, catalog or time checks.
            journal._save(d)
            require(value["outcome"] not in {"uncertain", "invalid"}, "ecr_probe_unresolved_result_no_retry")
            conn._token(budget)
            snapshot = _json(_receive(conn.channel, BODY_LIMIT, budget))
            require(
                self._context(e["sample"], snapshot, budget) == context,
                "ecr_probe_scope_changed_after_result",
            )
            row["state"] = "checked"
            journal._save(d)
            budget.remaining()
            require(value["outcome"] == call["expected"], "ecr_probe_unexpected_result_preserved")
            receipt = {
                "outcome": value["outcome"],
                "response": value["response"],
                "request_sha256": call["request_sha256"],
                "journal_record_sha256": checksum(row),
                "permission_denial_verified": False,
            }
            _send(conn.channel, _canonical(receipt), BODY_LIMIT, budget)

    def _command(self, action, name, sample, options):
        require(not self.poisoned, "probe_handoff_unresolved_no_retry")
        conn, journal, c = self.connection, self.journal, self.journal.coordinator
        original = self._original
        require(
            conn is original[0]
            and journal is original[1]
            and c is original[2]
            and conn.remote is original[3]
            and conn.remote.verifier is original[4]
            and conn.remote.coordinator is c
            and conn.journal.verifier is original[4],
            "probe_handoff_original_components_changed",
        )
        now = c.clock()
        e = {
            "schema": 1,
            "command": "publisher_probe",
            "command_id": str(uuid4()),
            "challenge": secrets.token_hex(32),
            "kind": "publisher",
            "sample": sample,
            "binding_sha256": checksum(conn.binding),
            "holder_selection_sha256": conn.scope,
            "action": action,
            "name": name,
            "options": options,
            "created_at": now.isoformat(),
            "expires_at": (now + timedelta(seconds=30)).isoformat(),
        }
        calls = _envelope(e, conn.binding, conn.scope)
        self.poisoned = True
        with conn._operation() as budget:
            _deadline(budget, e)
            with c._lock():
                d = journal._load()
                commands = d.setdefault("commands", {})
                require(
                    len(commands) < 48
                    and all(
                        row["state"] == "checked" and row["envelope"]["holder_selection_sha256"] == conn.scope
                        for row in commands.values()
                    )
                    and all(_logical(row["envelope"]) != _logical(e) for row in commands.values()),
                    "probe_handoff_command_replay_or_unresolved",
                )
                key = checksum(e)
                commands[key] = {"state": "dispatched", "envelope": e, "request_keys": []}
                journal._save(d)
            _send(conn.channel, _canonical(e), BODY_LIMIT, budget)
            for _ in calls:
                conn._token(budget)
                call = _json(_receive(conn.channel, BODY_LIMIT, budget))
                self._call(key, e, call, budget)
            summary = _summary(e, _json(_receive(conn.channel, BODY_LIMIT, budget)))
            with c._lock():
                d = journal._load()
                row = d["commands"][key]
                row.update(state="returned", summary=summary)
                journal._save(d)
                conn._components()
                budget.remaining()
                row["state"] = "checked"
                journal._save(d)
                completion = _canonical({"schema": 1, "request_sha256": key, "receipt_sha256": checksum(row)})
            _send(conn.channel, completion, BODY_LIMIT, budget)
            conn._confirmation_ack(_canonical(e), completion, budget)
            self.poisoned = False
            return summary


class HeldProbeJournal:
    """Holder-local bridge only; it has no operator files, catalog or authority."""

    def __init__(self, owner):
        self.owner = owner
        old = owner.holder.held["old"]
        sid = owner.holder.binding["service_id"]
        self.target = {
            "repository": {
                "arn": f"arn:aws:ecr:us-east-1:{old._account}:repository/idp/services/{sid}",
                "name": "idp/services/" + sid,
            }
        }

    def before_barriers(self):
        require(self.owner.envelope["action"] != "deny", "probe_handoff_prepare_command")

    def denial_allowed(self):
        require(self.owner.envelope["action"] == "deny", "probe_handoff_denial_command")

    def perform(
        self, session, sample, operation, label, request, expected, api, validate, *, mode, monotonic
    ):
        owner, e = self.owner, self.owner.envelope
        runtime, channel, budget = owner.runtime, owner.channel, owner.budget
        require(
            sample == e["sample"]
            and session is owner.holder.held.get(sample)
            and sample in owner.holder.confirmed
            and tuple((operation, label, expected, mode)) == _plan(e)[owner.call_index],
            "probe_handoff_actual_held_session",
        )
        owner.call_index += 1
        scope = {k: request[k] for k in ("registryId", "repositoryName")}
        require(
            scope == {"registryId": session._account, "repositoryName": self.target["repository"]["name"]},
            "probe_handoff_repository",
        )
        snapshot = session.verify()
        call = {
            "operation": operation,
            "label": label,
            "expected": expected,
            "mode": mode,
            "request_sha256": checksum(request),
            "scope": scope,
            "session": {k: snapshot[k] for k in SNAPSHOT},
        }
        runtime._token(channel, budget)
        _send(channel, _canonical(call), BODY_LIMIT, budget)
        ack = _json(_receive(channel, BODY_LIMIT, budget))
        require(
            isinstance(ack, dict)
            and set(ack) == {"schema", "call_sha256", "request_key"}
            and type(ack["schema"]) is int
            and ack["schema"] == 1
            and ack["call_sha256"] == checksum(call)
            and _hash(ack["request_key"]),
            "probe_handoff_dispatch_ack",
        )
        outcome, response, digest, error = "uncertain", None, None, None
        try:
            raw = api(operation, deepcopy(request), session, budget)
            try:
                digest = checksum(raw)
                response = _response(operation, validate(raw))
                outcome = "allowed"
            except Exception:
                response = None
                outcome = "invalid"
        except AwsFailure as problem:
            error = problem.code if problem.code in ERRORS else "unclassified"
            if error in DENIALS:
                outcome = "denied"
            elif operation == "DescribeImages" and error == "ImageNotFoundException":
                outcome = "absent"
        except Exception:
            pass
        _send(
            channel,
            _canonical(
                {"outcome": outcome, "response": response, "response_sha256": digest, "aws_error": error}
            ),
            BODY_LIMIT,
            budget,
        )
        # Never wait for a later identity/token check before returning accepted IDs.
        after = session.verify()
        runtime._token(channel, budget)
        _send(channel, _canonical({k: after[k] for k in SNAPSHOT}), BODY_LIMIT, budget)
        receipt = _json(_receive(channel, BODY_LIMIT, budget))
        require(
            isinstance(receipt, dict)
            and set(receipt)
            == {
                "outcome",
                "response",
                "request_sha256",
                "journal_record_sha256",
                "permission_denial_verified",
            }
            and receipt["outcome"] == outcome == expected
            and receipt["response"] == response
            and receipt["request_sha256"] == checksum(request)
            and _hash(receipt["journal_record_sha256"])
            and receipt["permission_denial_verified"] is False,
            "probe_handoff_result_ack",
        )
        return receipt


class HeldPublisherProbes:
    def __init__(self, holder, api=None):
        from platform_core.ecr_write_probes import EcrCli, PublisherWriteProbes
        from platform_core.writer_remote import HeldWriterAcquisitions

        require(
            isinstance(holder, HeldWriterAcquisitions)
            and holder.kind == "publisher"
            and "old" in holder.confirmed
            and "old" in holder.held,
            "probe_handoff_confirmed_publisher",
        )
        self.holder, self.used, self.poisoned = holder, set(), False
        self.identifiers, self.challenges = set(), set()
        self.envelope = None
        self.probes = PublisherWriteProbes(HeldProbeJournal(self), holder.held["old"], api=api or EcrCli())

    def execute(self, runtime, channel, raw, budget):
        require(not self.poisoned, "probe_handoff_holder_poisoned")
        self.poisoned = True
        e = _json(raw)
        _envelope(e, self.holder.binding, self.holder.scope)
        require(
            raw == _canonical(e)
            and _logical(e) not in self.used
            and e["command_id"] not in self.identifiers
            and e["challenge"] not in self.challenges
            and len(self.used) < 48
            and e["sample"] in self.holder.confirmed,
            "probe_handoff_holder_replay_or_sample",
        )
        self.used.add(_logical(e))
        self.identifiers.add(e["command_id"])
        self.challenges.add(e["challenge"])
        self.envelope, self.runtime, self.channel, self.budget, self.call_index = (
            e,
            runtime,
            channel,
            budget,
            0,
        )
        action, name, options = e["action"], e["name"], e["options"]
        if action == "deny":
            summary = self.probes.deny(
                options["operation"], name, session=self.holder.held[e["sample"]], sample=e["sample"]
            )
        elif action == "prepare_manifest":
            summary = self.probes.prepare_manifest(name, options["digest"])
        else:
            summary = getattr(self.probes, action)(name, **options)
        require(self.call_index == len(_plan(e)), "probe_handoff_incomplete_calls")
        _send(channel, _canonical(_summary(e, summary)), BODY_LIMIT, budget)
        completion = _receive(channel, BODY_LIMIT, budget)
        value = _json(completion)
        require(
            isinstance(value, dict)
            and set(value) == {"schema", "request_sha256", "receipt_sha256"}
            and type(value["schema"]) is int
            and value["schema"] == 1
            and value["request_sha256"] == checksum(e)
            and _hash(value["receipt_sha256"]),
            "probe_handoff_completion",
        )
        self.poisoned = False
        return completion

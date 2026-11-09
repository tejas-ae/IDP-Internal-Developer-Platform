"""Original-action, private one-shot records for fixed ECR permission probes.

Trusted operator code supplies actual controllers and sessions. This admits no
SQL proof, changes no policy and cannot recover credentials or retry requests.
"""

import os
import re
from copy import deepcopy
from uuid import uuid4

from platform_core.delete_guard import canonical_uuid
from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import durable_save
from platform_core.web_identity import AwsFailure
from platform_core.writer_acquisition import WriterAcquisitions
from platform_core.writer_exchange import _Budget
from platform_core.writer_messages import _hash, _json, _stamp
from platform_core.writer_session import WriterSession

WRITES = {"InitiateLayerUpload", "UploadLayerPart", "CompleteLayerUpload", "PutImage"}
READS = {"BatchGetImage", "DescribeImages"}
DENIALS = {"AccessDenied", "AccessDeniedException"}
ERRORS = DENIALS | {
    "ImageNotFoundException",
    "ExpiredToken",
    "ExpiredTokenException",
    "InvalidClientTokenId",
    "InvalidParameterException",
    "UploadNotFoundException",
    "InvalidLayerPartException",
    "InvalidLayerException",
    "LayerPartTooSmallException",
    "LayersNotFoundException",
    "ImageAlreadyExistsException",
    "ImageTagAlreadyExistsException",
    "ServerException",
    "ThrottlingException",
    "KmsException",
    "RepositoryNotFoundException",
    "unclassified",
}
INTENT = {
    "request_id",
    "operation",
    "label",
    "sample",
    "expected",
    "mode",
    "request_sha256",
    "context_sha256",
    "session_sha256",
    "logical_sha256",
    "created_at",
}


def _response(operation, value):
    """Only bounded public identifiers can enter the private result record."""
    require(isinstance(value, dict), "ecr_probe_response_shape")
    if operation == "InitiateLayerUpload":
        valid = (
            set(value) == {"upload_id", "part_size"}
            and canonical_uuid(value.get("upload_id"))
            and type(value.get("part_size")) is int
            and 5242880 <= value["part_size"] <= 20971520
        )
    elif operation == "UploadLayerPart":
        valid = (
            set(value) == {"upload_id", "last_byte"}
            and canonical_uuid(value.get("upload_id"))
            and type(value.get("last_byte")) is int
            and 0 <= value["last_byte"] < 20971520
        )
    elif operation == "CompleteLayerUpload":
        valid = (
            set(value) == {"upload_id", "layer_digest"}
            and canonical_uuid(value.get("upload_id"))
            and _digest(value.get("layer_digest"))
        )
    else:
        valid = (
            set(value) == {"image_digest", "image_tag"}
            and _digest(value.get("image_digest"))
            and (
                value["image_tag"] is None
                or isinstance(value["image_tag"], str)
                and re.fullmatch(r"idp-probe-[a-f0-9]{32}", value["image_tag"])
            )
        )
    require(valid, "ecr_probe_response_shape")
    return deepcopy(value)


def _digest(value):
    return isinstance(value, str) and value.startswith("sha256:") and _hash(value[7:])


class EcrProbeJournal:
    def __init__(self, coordinator, *, create=False, initialize_unacquired=False):
        require(isinstance(coordinator, WriterAcquisitions), "ecr_probe_original_coordinator")
        require(
            type(initialize_unacquired) is bool and (not initialize_unacquired or create is True),
            "ecr_probe_empty_initialization_mode",
        )
        self.coordinator = coordinator
        self.binding = deepcopy(coordinator.binding)
        self.target = deepcopy(coordinator.publisher.selected)
        self.path = coordinator.directory / "publisher-probes.json"
        self.poisoned = False
        with coordinator._lock():
            if initialize_unacquired:
                coordinator._unacquired_preparation()
            else:
                coordinator._current("publisher")
            if create:
                require(not os.path.lexists(self.path), "ecr_probe_journal_exists")
                self._save(
                    {
                        "schema": 1,
                        "binding": self.binding,
                        "target_sha256": checksum(self.target),
                        "requests": {},
                    }
                )
            self._load()

    def _components(self):
        c = self.coordinator
        require(
            c.binding == self.binding and c.publisher.selected == self.target,
            "ecr_probe_original_scope_changed",
        )

    def _load(self):
        self._components()
        descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as handle:
            self.coordinator._private_file(handle.fileno())
            raw = handle.read(131073)
        require(len(raw) <= 131072, "ecr_probe_journal_size")
        value = _json(raw)
        require(
            isinstance(value, dict)
            and set(value)
            in (
                {"schema", "binding", "target_sha256", "requests"},
                {"schema", "binding", "target_sha256", "requests", "commands"},
            )
            and type(value["schema"]) is int
            and value["schema"] == 1
            and value["binding"] == self.binding
            and value["target_sha256"] == checksum(self.target)
            and isinstance(value["requests"], dict)
            and len(value["requests"]) <= 48,
            "ecr_probe_original_journal_changed",
        )
        if "commands" in value:
            from platform_core.publisher_probe_handoff import validate_commands

            validate_commands(value["commands"], self.binding, value["requests"])
        for key, row in value["requests"].items():
            require(
                isinstance(row, dict)
                and row.get("state") in {"dispatched", "returned", "checked"}
                and set(row) == {"intent", "state"} | ({"result"} if row["state"] != "dispatched" else set())
                and isinstance(row["intent"], dict)
                and key == checksum(row["intent"])
                and set(row["intent"]) == INTENT
                and canonical_uuid(row["intent"].get("request_id"))
                and isinstance(row["intent"].get("label"), str)
                and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", row["intent"]["label"])
                and row["intent"].get("operation") in WRITES | READS
                and row["intent"].get("sample") in {"old", "later"}
                and row["intent"].get("expected") in {"allowed", "denied", "absent"}
                and row["intent"].get("mode") in {"prepare", "denial"}
                and all(
                    _hash(row["intent"].get(k))
                    for k in ["request_sha256", "context_sha256", "session_sha256", "logical_sha256"]
                ),
                "ecr_probe_request_record_changed",
            )
            created = _stamp(row["intent"]["created_at"])
            if row["state"] != "dispatched":
                result = row["result"]
                require(
                    isinstance(result, dict)
                    and set(result) == {"outcome", "response", "response_sha256", "returned_at", "aws_error"}
                    and result["outcome"] in {"allowed", "denied", "absent", "invalid", "uncertain"}
                    and (result["response"] is None or isinstance(result["response"], dict))
                    and (result["response_sha256"] is None or _hash(result["response_sha256"])),
                    "ecr_probe_result_record_changed",
                )
                require(_stamp(result["returned_at"]) >= created, "ecr_probe_result_time")
                require(result["aws_error"] is None or result["aws_error"] in ERRORS, "ecr_probe_error_code")
                require(
                    result["outcome"] != "denied" or result["aws_error"] in DENIALS,
                    "ecr_probe_explicit_denial_required",
                )
                require(
                    result["outcome"] != "absent"
                    or row["intent"]["operation"] == "DescribeImages"
                    and result["aws_error"] == "ImageNotFoundException",
                    "ecr_probe_explicit_absence_required",
                )
                if result["outcome"] == "allowed":
                    _response(row["intent"]["operation"], result["response"])
                    require(_hash(result["response_sha256"]), "ecr_probe_result_hash")
                else:
                    require(result["response"] is None, "ecr_probe_error_response_shape")
                if row["state"] == "checked":
                    require(
                        result["outcome"] in {"allowed", "denied", "absent"}, "ecr_probe_unresolved_result"
                    )
        return value

    def _save(self, value):
        durable_save(self.path, value)
        require(self._load() == value, "ecr_probe_persistence_readback")

    def read(self):
        with self.coordinator._lock():
            return deepcopy(self._load())

    def context(self, session, sample, budget):
        require(
            isinstance(session, WriterSession) and sample in {"old", "later"},
            "ecr_probe_actual_session_required",
        )
        return self._context(sample, budget, session.verify)

    def _context(self, sample, budget, observation):
        self._components()
        c = self.coordinator
        role, publisher, runner = c._current("publisher")
        slots = c._load()["slots"]
        require(
            not c.poisoned and all(row["state"] == "observed" for row in slots.values()),
            "ecr_probe_original_acquisition_unresolved",
        )
        from platform_core.writer_remote import remote_ready

        remote_ready(c)
        acquisition = slots.get("publisher:" + sample, {})
        actual = observation()
        require(
            acquisition.get("state") == "observed"
            and actual["kind"] == "publisher"
            and actual["role_sha256"] == checksum(role)
            and all(
                actual[k] == acquisition["session"][k]
                for k in ["session_sha256", "role_sha256", "expires_at"]
            ),
            "ecr_probe_original_acquisition_required",
        )
        budget.remaining()
        steps = c.publisher.journal["steps"]
        return {
            "acquisition_sha256": checksum(acquisition),
            "session_sha256": actual["session_sha256"],
            "policy_sha256": checksum(
                {
                    "journal": c.publisher.journal,
                    "identity": publisher["identity_fence"],
                    "repository": publisher["repository_fence"],
                }
            ),
            "prepared": not steps
            and publisher["identity_fence"] is None
            and publisher["repository_fence"] is None
            and c.runner.journal["state"] == "prepared"
            and runner["runner_fence"] is None,
            "identity_observed": steps.get("identity", {}).get("state") == "observed"
            and publisher["identity_fence"] is not None,
        }

    def perform(
        self, session, sample, operation, label, request, expected, api, validate, *, mode, monotonic
    ):
        require(not self.poisoned, "ecr_probe_unresolved_no_retry")
        require(
            operation in WRITES | READS and expected in {"allowed", "denied", "absent"},
            "ecr_probe_fixed_operation",
        )
        require(callable(api) and callable(validate), "ecr_probe_trusted_callbacks")
        require(isinstance(label, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", label), "ecr_probe_label")
        require(isinstance(request, dict), "ecr_probe_request_shape")
        require(
            mode in {"prepare", "denial"}
            and (mode != "prepare" or sample == "old")
            and (mode != "denial" or expected == "denied" and operation in WRITES),
            "ecr_probe_mode",
        )
        request = deepcopy(request)
        c = self.coordinator
        with c._lock():
            self.poisoned = True
            budget = _Budget(c.clock, monotonic)
            d = self._load()
            require(
                all(
                    v["state"] == "checked" and v["result"]["outcome"] == v["intent"]["expected"]
                    for v in d["requests"].values()
                ),
                "ecr_probe_unresolved_original_request",
            )
            require(
                all(v["state"] == "checked" for v in d.get("commands", {}).values()),
                "ecr_probe_unresolved_remote_command",
            )
            require(len(d["requests"]) < 48, "ecr_probe_capacity")
            context = self.context(session, sample, budget)
            require(
                context["prepared"] if mode == "prepare" else context["identity_observed"],
                "ecr_probe_barrier_order",
            )
            account = self.target["repository"]["arn"].split(":")[4]
            require(
                request.get("registryId") == account
                and request.get("repositoryName") == self.target["repository"]["name"],
                "ecr_probe_repository_scope",
            )
            logical = checksum({"context": context, "sample": sample, "operation": operation, "label": label})
            require(
                all(v["intent"]["logical_sha256"] != logical for v in d["requests"].values()),
                "ecr_probe_replay_refused",
            )
            intent = {
                "request_id": str(uuid4()),
                "operation": operation,
                "label": label,
                "sample": sample,
                "expected": expected,
                "mode": mode,
                "request_sha256": checksum(request),
                "context_sha256": checksum(context),
                "session_sha256": context["session_sha256"],
                "logical_sha256": logical,
                "created_at": c.clock().isoformat(),
            }
            key = checksum(intent)
            d["requests"][key] = {"state": "dispatched", "intent": intent}
            self._save(d)
            require(
                self.context(session, sample, budget) == context, "ecr_probe_scope_changed_after_dispatch"
            )
            outcome, response, digest = "uncertain", None, None
            aws_error = None
            try:
                raw = api(operation, deepcopy(request), session, budget)
                try:
                    digest = checksum(raw)
                    response = _response(operation, validate(raw))
                    outcome = "allowed"
                except Exception:
                    outcome = "invalid"
            except AwsFailure as error:
                aws_error = error.code if error.code in ERRORS else "unclassified"
                if error.code in DENIALS:
                    outcome = "denied"
                elif operation == "DescribeImages" and error.code == "ImageNotFoundException":
                    outcome = "absent"
            except Exception:
                pass
            row = d["requests"][key]
            row.update(
                state="returned",
                result={
                    "outcome": outcome,
                    "response": response,
                    "response_sha256": digest,
                    "returned_at": c.clock().isoformat(),
                    "aws_error": aws_error,
                },
            )
            # Save accepted identifiers before any later guard/lifetime failure.
            self._save(d)
            require(outcome not in {"uncertain", "invalid"}, "ecr_probe_unresolved_result_no_retry")
            require(self.context(session, sample, budget) == context, "ecr_probe_scope_changed_after_result")
            row["state"] = "checked"
            self._save(d)
            budget.remaining()
            require(outcome == expected, "ecr_probe_unexpected_result_preserved")
            self.poisoned = False
            return {
                "outcome": outcome,
                "response": deepcopy(response),
                "request_sha256": intent["request_sha256"],
                "journal_record_sha256": checksum(row),
                "permission_denial_verified": False,
            }

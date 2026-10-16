"""Idempotent catalog preparation and verification of operator-owned local targets."""

import json
import time
from urllib.parse import urlparse

import httpx
import psycopg
from temporalio import activity
from temporalio.exceptions import ApplicationError, CancelledError

from platform_core.telemetry import event
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_models import ActivityRef, FailureRef

PERMANENT_CODES = {
    "UNKNOWN_OPERATION",
    "STALE_OPERATION",
    "STALE_RUN",
    "UNBOUND_RUN",
    "INVALID_ACTION",
    "INVALID_OBSERVATION",
    "INVALID_ERROR_CODE",
    "IMMUTABLE_RESULT",
    "PREPARATION_CONFLICT",
    "STALE_ENDPOINT_OPERATION",
    "WRONG_RELEASE_PROFILE",
    "STALE_RELEASE_OPERATION",
}


def validate_target(endpoint: str) -> str:
    parsed = urlparse(endpoint)
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path != "/health/ready"
    ):
        raise ApplicationError(
            "Target is outside the local deployment profile", type="InvalidTarget", non_retryable=True
        )
    try:
        port = parsed.port
    except ValueError:
        raise ApplicationError(
            "Invalid local deployment port", type="InvalidTarget", non_retryable=True
        ) from None
    if port is None or not 1 <= port <= 65535:
        raise ApplicationError(
            "A local deployment port is required", type="InvalidTarget", non_retryable=True
        )
    return endpoint


class Activities:
    def __init__(self, catalog: WorkflowCatalog):
        self.catalog = catalog

    def log(self, ref: ActivityRef, name: str, **fields):
        info = activity.info()
        event(
            "worker",
            name,
            operation_id=ref.operation.operation_id,
            workflow_id=ref.operation.workflow_id,
            run_id=ref.run_id,
            activity_id=info.activity_id,
            attempt=info.attempt,
            **fields,
        )

    def action(self, ref: ActivityRef, name: str, result: dict | None = None) -> dict:
        info = activity.info()
        if (
            info.workflow_id != ref.operation.workflow_id
            or info.workflow_run_id != ref.run_id
            or info.workflow_namespace != ref.namespace
        ):
            raise ApplicationError(
                "Activity identity does not match the bound execution",
                type="StaleActivity",
                non_retryable=True,
            )
        try:
            answer = self.catalog.action(ref, name, result)
        except psycopg.Error as error:
            code = error.diag.message_primary
            permanent = code in PERMANENT_CODES
            self.log(ref, "catalog_action_rejected", error_code=code if permanent else "CATALOG_UNAVAILABLE")
            raise ApplicationError(
                "Catalog action rejected",
                type=code if permanent else "TransientCatalogError",
                non_retryable=permanent,
            ) from None
        return answer

    @activity.defn(name="begin_operation_v1")
    def begin(self, ref: ActivityRef) -> dict:
        answer = self.action(ref, "begin")
        self.log(ref, "operation_started", state=answer["state"])
        return answer

    @activity.defn(name="prepare_request_v1")
    def prepare(self, ref: ActivityRef) -> dict:
        answer = self.action(ref, "prepare")
        self.log(ref, "request_prepared", receipt_id=answer.get("receipt_id"))
        return answer

    @activity.defn(name="wait_for_deployment_v1")
    def wait(self, ref: ActivityRef) -> dict:
        answer = self.action(ref, "wait")
        self.log(ref, "waiting_for_deployment")
        return answer

    @activity.defn(name="verify_endpoint_v1")
    def verify(self, ref: ActivityRef) -> dict:
        target = self.action(ref, "target")
        if target["state"] != "running":
            self.log(ref, "recorded_result_recovered", state=target["state"])
            return target
        if target.get("deployment_observation_id"):
            return self.complete_observed(ref, target, "local")
        if target["endpoint"] is None:
            raise ApplicationError("Deployment target is not recorded yet", type="TargetNotReady")
        endpoint = validate_target(target["endpoint"])
        self.log(ref, "endpoint_verification_started", service_id=target["service_id"])
        with httpx.Client(timeout=1, follow_redirects=False, trust_env=False) as client:
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                if activity.is_cancelled():
                    raise CancelledError()
                activity.heartbeat({"operation_id": ref.operation.operation_id, "step": "checking_endpoint"})
                try:
                    with client.stream("GET", endpoint) as response:
                        if response.is_redirect:
                            raise ApplicationError(
                                "Deployment redirected verification", type="InvalidTarget", non_retryable=True
                            )
                        if response.status_code == 200:
                            body = bytearray()
                            for chunk in response.iter_bytes():
                                body.extend(chunk)
                                if len(body) > 32768:
                                    raise ApplicationError(
                                        "Deployment response exceeds its contract",
                                        type="InvalidObservation",
                                        non_retryable=True,
                                    )
                            try:
                                observed = json.loads(body)
                            except ValueError:
                                raise ApplicationError(
                                    "Deployment did not return its identity",
                                    type="InvalidObservation",
                                    non_retryable=True,
                                ) from None
                            if (
                                not isinstance(observed, dict)
                                or type(observed.get("generation")) is not int
                                or observed
                                != {
                                    "service_id": target["service_id"],
                                    "generation": ref.operation.generation,
                                    "status": "ready",
                                }
                            ):
                                raise ApplicationError(
                                    "Deployment identity does not match this operation",
                                    type="EndpointIdentityMismatch",
                                    non_retryable=True,
                                )
                            result = {
                                "status": "verified",
                                "environment": "local",
                                "service_id": target["service_id"],
                                "generation": ref.operation.generation,
                                "endpoint": endpoint,
                            }
                            answer = self.action(ref, "complete", result)
                            self.log(
                                ref,
                                "endpoint_verified",
                                service_id=target["service_id"],
                                state=answer["state"],
                            )
                            return answer
                except httpx.RequestError:
                    pass
                time.sleep(0.25)
        raise ApplicationError("Deployment is not ready", type="EndpointNotReady")

    def complete_observed(self, ref: ActivityRef, target: dict, environment: str) -> dict:
        return self.action(
            ref,
            "complete",
            {
                "status": "verified",
                "environment": environment,
                "service_id": target["service_id"],
                "generation": ref.operation.generation,
                "endpoint": target["endpoint"],
                "deployment_observation_id": target["deployment_observation_id"],
            },
        )

    @activity.defn(name="fail_operation_v1")
    def fail(self, failure: FailureRef) -> dict:
        ref = failure.activity
        answer = self.action(ref, "fail", {"error_code": failure.error_code, "environment": "local"})
        self.log(ref, "operation_failed", state=answer["state"], error_code=failure.error_code)
        return answer

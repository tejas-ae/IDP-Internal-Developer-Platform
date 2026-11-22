"""One cache-update send with a separately retained response journal.

Approval, native preconditions and completion/readiness checks belong to the
window controller. An unknown reply is never success and never a resend.
"""

import json
import os
import re
import ssl
import stat
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from botocore.client import BaseClient
from botocore.credentials import Credentials
from botocore.exceptions import ClientError, HTTPClientError
from botocore.validate import validate_parameters

from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected


def _update_client(client):
    require(
        isinstance(client, BaseClient)
        and client.meta.service_model.service_name == "eks"
        and client.meta.region_name == "us-east-1"
        and client.meta.endpoint_url == "https://eks.us-east-1.amazonaws.com"
        and client.meta.config.signature_version == "v4"
        and client.meta.config.retries.get("total_max_attempts") == 1
        and client.meta.config.connect_timeout == 3
        and client.meta.config.read_timeout == 30
        and client.meta.config.proxies == {}
        and client._endpoint.http_session._verify is True
        and not client._endpoint.http_session._proxy_config._proxies
        and type(client._request_signer._credentials) is Credentials
        and client._endpoint.http_session._manager.connection_pool_kw["ssl_context"].verify_mode
        == ssl.CERT_REQUIRED
        and client._endpoint.http_session._manager.connection_pool_kw["ssl_context"].minimum_version
        >= ssl.TLSVersion.TLSv1_2
        and client._endpoint.http_session._manager.connection_pool_kw["ssl_context"].keylog_filename is None,
        "cache_update_client_bounds",
    )


def dispatch_cache_update_once(client, request, path, guard, *, response_guard=None):
    """Save one exclusive claim, then send through a fixed one-attempt client."""
    _update_client(client)
    require(
        type(request) is dict
        and set(request)
        == {
            "clusterName",
            "addonName",
            "addonVersion",
            "configurationValues",
            "resolveConflicts",
            "clientRequestToken",
        }
        and request["clusterName"] == "idp-development"
        and request["addonName"] == "eks-pod-identity-agent"
        and request["addonVersion"] == "v1.3.10-eksbuild.3",
        "cache_update_request_scope",
    )
    config = request["configurationValues"]
    require(
        (config == "{}" and request["resolveConflicts"] == "OVERWRITE")
        or (
            type(config) is str
            and json.loads(config) == {"agent": {"additionalArgs": {"--max-cache-size": "0"}}}
            and request["resolveConflicts"] == "PRESERVE"
        ),
        "cache_update_configuration",
    )
    validate_parameters(request, client.meta.service_model.operation_model("UpdateAddon").input_shape)
    selected = deepcopy(request)
    path = Path(path)
    require(path.is_absolute() and path.resolve() == path, "cache_update_journal_path")
    info = path.parent.lstat()
    require(
        stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
        "cache_update_private_directory",
    )
    guard()
    record = {
        "schema": 1,
        "request_sha256": checksum(selected),
        "claimed_at": datetime.now(UTC).isoformat(),
        "state": "claimed",
        "send_claimed": False,
        "automatic_retry": False,
        "response_timeout_seconds": 30,
    }
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump(record, handle, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    # A guard failure consumes the local claim but must not claim an HTTP send.
    guard()
    require(request == selected, "cache_update_request_changed")
    _update_client(client)
    record.update(state="send_claimed", send_claimed=True)
    durable_save(path, record)
    try:
        reply = client.update_addon(**selected)
    except Exception as error:
        category = (
            "service_error"
            if isinstance(error, ClientError)
            else "transport_error"
            if isinstance(error, (HTTPClientError, TimeoutError))
            else "unexpected_error"
        )
        record.update(state="response_unknown", error_category=category)
        durable_save(path, record)
        raise Rejected("cache_update_response_unknown_requires_review") from None
    update = reply.get("update") if type(reply) is dict else None
    if not (
        type(update) is dict
        and type(update.get("id")) is str
        and re.fullmatch(r"[a-zA-Z0-9-]{1,128}", update["id"])
    ):
        record.update(state="response_unknown", error_category="invalid_response")
        durable_save(path, record)
        raise Rejected("cache_update_response_unknown_requires_review")
    record.update(state="returned", update_id=update["id"], returned_at=datetime.now(UTC).isoformat())
    durable_save(path, record)
    # The caller may require the precondition only before the update changes it.
    (guard if response_guard is None else response_guard)()
    return update

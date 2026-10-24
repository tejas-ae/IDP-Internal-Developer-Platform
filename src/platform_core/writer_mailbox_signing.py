"""Prepare private transport URLs using the maintained AWS signer, not custom auth.

No CLI issues these capabilities. Trusted original bootstrap must supply its
current guard, reviewed bucket/account and already frozen original client.
No S3 request, credential refresh, IAM write or cleanup is performed here.
"""

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from botocore.client import BaseClient
from botocore.credentials import Credentials

from platform_core.delete_guard import validate_binding, validate_snapshot
from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_mailbox import FRAME_SIZE, MailboxPlan, quiet_http


class PreparedMailboxes:
    __slots__ = ("operator", "holder")

    def __init__(self, operator, holder):
        self.operator, self.holder = operator, holder

    def __repr__(self):
        return "PreparedMailboxes(private_capabilities=8)"


def _prepare(binding, bucket, owner, guard, client, *, seconds, clock):
    quiet_http()
    validate_binding(binding)
    require(
        binding["evidence_mode"] == "aws"
        and binding["step"] == "writers_fenced"
        and callable(guard)
        and type(seconds) is int
        and 30 <= seconds <= 900
        and isinstance(bucket, str)
        and re.fullmatch(r"idp-state-[a-z0-9]{12,40}", bucket)
        and isinstance(owner, str)
        and re.fullmatch(r"[0-9]{12}", owner),
        "holder_mailbox_signing_scope",
    )
    now = clock or (lambda: datetime.now(UTC))

    def current():
        snapshot = guard(binding.copy())
        validate_snapshot(binding, snapshot, now())
        require(
            snapshot["execution"]["plan"]["ownership"].get("repository_arn")
            == f"arn:aws:ecr:us-east-1:{owner}:repository/idp/services/{binding['service_id']}",
            "holder_mailbox_signing_account",
        )

    current()
    require(
        isinstance(client, BaseClient)
        and client.meta.service_model.service_name == "s3"
        and client.meta.region_name == "us-east-1"
        and client.meta.endpoint_url == "https://s3.us-east-1.amazonaws.com"
        and client.meta.config.signature_version == "s3v4"
        and client.meta.config.s3 == {"addressing_style": "virtual"}
        and type(client._request_signer._credentials) is Credentials,
        "holder_mailbox_frozen_original_client",
    )
    stream = str(uuid4())
    prefix = f"holder-mailbox/{checksum(binding)}/{stream}/publisher/"
    signed = {}
    dates = []
    for side in ("operator", "holder"):
        for kind in ("data", "ack"):
            key = prefix + side + "-" + kind
            for method, operation in (("PUT", "put_object"), ("GET", "get_object")):
                params = {"Bucket": bucket, "Key": key, "ExpectedBucketOwner": owner}
                if method == "PUT":
                    params.update(
                        ContentLength=FRAME_SIZE,
                        ContentType="application/octet-stream",
                        CacheControl="no-store",
                        ServerSideEncryption="AES256",
                    )
                quiet_http()
                signed[side, kind, method] = client.generate_presigned_url(
                    operation, Params=params, ExpiresIn=seconds, HttpMethod=method
                )
                date = parse_qs(urlsplit(signed[side, kind, method]).query)["X-Amz-Date"][0]
                dates.append(datetime.strptime(date, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC))
    created = min(dates)
    common = {
        "schema": 1,
        "binding_sha256": checksum(binding),
        "kind": "publisher",
        "bucket": bucket,
        "owner": owner,
        "stream_id": stream,
        "created_at": created.isoformat(),
        "expires_at": (created + timedelta(seconds=seconds)).isoformat(),
    }
    result = {}
    for side in ("operator", "holder"):
        peer = "holder" if side == "operator" else "operator"
        value = common | {
            "side": side,
            "urls": {
                "put_data": signed[side, "data", "PUT"],
                "put_ack": signed[side, "ack", "PUT"],
                "get_data": signed[peer, "data", "GET"],
                "get_ack": signed[peer, "ack", "GET"],
            },
        }
        MailboxPlan(value, binding, side, clock=now)
        result[side] = value
    current()
    return PreparedMailboxes(result["operator"], result["holder"])


def prepare_mailboxes(binding, bucket, owner, guard, client, *, seconds=900, clock=None):
    try:
        return _prepare(binding, bucket, owner, guard, client, seconds=seconds, clock=clock)
    except Exception:
        raise Rejected("holder_mailbox_signing_unresolved_no_urls_logged") from None

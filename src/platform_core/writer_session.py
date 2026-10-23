"""Check one frozen temporary session before using it in a writer-denial probe.

The issuer and original role selection are trusted operator inputs. This performs
only STS identity reads; it does not issue credentials, write policies or prove
permission denial, accepted-request closure or native state exclusion.
"""

import json
import os
import re
import subprocess
from copy import deepcopy
from datetime import UTC, datetime

from platform_core.delete_guard import canonical_uuid, fresh
from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.web_identity import AwsFailure

CREDENTIAL_KEYS = ("AccessKeyId", "SecretAccessKey", "SessionToken", "Expiration")
ENDPOINT = "https://sts.us-east-1.amazonaws.com"


def writer_role(service_id, account, kind, role):
    """Validate the original operator-selected incarnation before any issuance."""
    require(
        canonical_uuid(service_id)
        and isinstance(account, str)
        and re.fullmatch(r"[0-9]{12}", account)
        and kind in {"publisher", "runner"},
        "writer_session_scope",
    )
    name = ("idp-publish-" if kind == "publisher" else "idp-run-") + service_id.replace("-", "")
    require(
        isinstance(role, dict)
        and role.get("name") == name
        and role.get("arn") == f"arn:aws:iam::{account}:role/{name}"
        and isinstance(role.get("id"), str)
        and re.fullmatch(r"AROA[A-Z0-9]{17}", role["id"]),
        "writer_session_original_role",
    )
    return {k: role[k] for k in ("name", "arn", "id")}


def _identity(environment):
    try:
        result = subprocess.run(
            [
                "aws",
                "sts",
                "get-caller-identity",
                "--region",
                "us-east-1",
                "--endpoint-url",
                ENDPOINT,
                "--output",
                "json",
                "--no-cli-pager",
            ],
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        raise Rejected("writer_session_identity_timeout") from None
    if result.returncode:
        code = re.search(r"An error occurred \(([A-Za-z0-9.]+)\)", result.stderr)
        raise AwsFailure(code[1] if code else "unclassified")
    require(len(result.stdout) <= 1000000, "writer_session_identity_response_size")
    try:
        value = json.loads(result.stdout)
    except TypeError, ValueError:
        raise Rejected("writer_session_identity_response_invalid") from None
    require(isinstance(value, dict), "writer_session_identity_response_invalid")
    return value


class WriterSession:
    """Hold one credential snapshot in memory, without provider-chain refresh.

    The publisher collector must use the existing verified GitHub OIDC exchange;
    the runner collector must use the original Pod Identity association. A label
    or this class alone cannot establish those issuer paths. No credentials or
    raw identity response are saved. Call verify again after each later probe.
    """

    def __init__(
        self, service_id, account, kind, role, credentials, *, clock=None, reader=None, session_name=None
    ):
        self._role = writer_role(service_id, account, kind, role)
        require(
            session_name is None
            or isinstance(session_name, str)
            and re.fullmatch(r"[A-Za-z0-9_+=,.@-]{2,64}", session_name),
            "writer_session_expected_name",
        )
        self._session_name = session_name
        require(
            isinstance(credentials, dict)
            and all(isinstance(credentials.get(k), str) and credentials[k] for k in CREDENTIAL_KEYS),
            "writer_session_temporary_credentials_required",
        )
        self._credentials = {k: credentials[k] for k in CREDENTIAL_KEYS}
        self._account, self._kind = account, kind
        self._clock, self._reader = clock or (lambda: datetime.now(UTC)), reader or _identity
        try:
            self._expiry = datetime.fromisoformat(self._credentials["Expiration"])
        except ValueError:
            raise Rejected("writer_session_expiry_invalid") from None
        require(self._expiry.tzinfo is not None, "writer_session_expiry_invalid")
        self._live()

    def __repr__(self):
        return "<WriterSession credentials=redacted>"

    def _live(self):
        now = self._clock()
        require(isinstance(now, datetime) and now.tzinfo is not None, "writer_session_clock_invalid")
        require((self._expiry - now).total_seconds() > 30, "writer_session_lifetime_insufficient")
        return now

    def environment(self):
        """Private environment for the same frozen credentials; never log its value."""
        self._live()
        env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_") and k != "SSLKEYLOGFILE"}
        env.update(
            AWS_ACCESS_KEY_ID=self._credentials["AccessKeyId"],
            AWS_SECRET_ACCESS_KEY=self._credentials["SecretAccessKey"],
            AWS_SESSION_TOKEN=self._credentials["SessionToken"],
            AWS_CONFIG_FILE=os.devnull,
            AWS_SHARED_CREDENTIALS_FILE=os.devnull,
            AWS_EC2_METADATA_DISABLED="true",
            AWS_DEFAULT_REGION="us-east-1",
            AWS_STS_REGIONAL_ENDPOINTS="regional",
            AWS_MAX_ATTEMPTS="1",
            AWS_CLI_AUTO_PROMPT="off",
            AWS_PAGER="",
        )
        return env

    def verify(self):
        started = self._live()
        actual = self._reader(self.environment())
        observed = self._live()
        require(observed >= started, "writer_session_clock_reversed")
        fresh(started.isoformat(), observed)
        require(isinstance(actual, dict), "writer_session_identity_response_invalid")
        user = actual.get("UserId")
        parts = user.split(":") if isinstance(user, str) else []
        require(
            len(parts) == 2
            and parts[0] == self._role["id"]
            and re.fullmatch(r"[A-Za-z0-9_+=,.@-]{2,64}", parts[1])
            and (self._session_name is None or parts[1] == self._session_name)
            and actual.get("Account") == self._account
            and actual.get("Arn")
            == f"arn:aws:sts::{self._account}:assumed-role/{self._role['name']}/{parts[1]}",
            "writer_session_identity_mismatch",
        )
        return deepcopy(
            {
                "classification": "Supplied original role/session identity and lifetime observation; no denial proof",
                "kind": self._kind,
                "session_binding_version": 2,
                "role_sha256": checksum(self._role),
                "session_sha256": checksum(
                    {
                        "role": self._role,
                        "user_id": user,
                        "access_key_id": self._credentials["AccessKeyId"],
                    }
                ),
                "started_at": started.isoformat(),
                "observed_at": observed.isoformat(),
                "expires_at": self._expiry.astimezone(UTC).isoformat(),
                "remaining_seconds": (self._expiry - observed).total_seconds(),
                "permission_denial_verified": False,
            }
        )

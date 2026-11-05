"""Fresh, fixed-scope EKS operator tokens without subprocesses or discovery."""

import base64
from datetime import UTC, datetime, timedelta

from botocore.auth import SigV4QueryAuth
from botocore.awsrequest import AWSRequest
from botocore.credentials import ReadOnlyCredentials

from platform_core.deletion_inventory import require
from platform_core.writer_connections import CLUSTER
from platform_core.writer_mailbox import quiet_http


def local_operator_credential(credentials):
    quiet_http()
    require(
        type(credentials) is ReadOnlyCredentials
        and credentials.access_key
        and credentials.secret_key
        and credentials.token is None,
        "writer_kube_static_signing_credentials",
    )
    request = AWSRequest(
        method="GET",
        url="https://sts.us-east-1.amazonaws.com/?Action=GetCallerIdentity&Version=2011-06-15",
        headers={"x-k8s-aws-id": CLUSTER},
    )
    # New request and signer each time; no credential lookup, HTTP dispatch,
    # refresh, retry, event hooks, role assumption or token cache.
    SigV4QueryAuth(credentials, "sts", "us-east-1", expires=60).add_auth(request)
    token = "k8s-aws-v1." + base64.urlsafe_b64encode(request.url.encode("ascii")).decode("ascii").rstrip("=")
    return {
        "kind": "ExecCredential",
        "apiVersion": "client.authentication.k8s.io/v1",
        "status": {
            "token": token,
            "expirationTimestamp": (datetime.now(UTC) + timedelta(minutes=14)).isoformat(),
        },
    }

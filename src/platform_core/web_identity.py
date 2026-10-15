"""Exchange a web token over TLS without putting it in a subprocess or file."""

import re
from datetime import UTC, datetime
from xml.etree import ElementTree

import httpx

ENDPOINT = "https://sts.us-east-1.amazonaws.com/"
NS = "{https://sts.amazonaws.com/doc/2011-06-15/}"


class AwsFailure(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__("aws_request_failed_" + code)


def exchange_token(token, role_arn, session_name):
    try:
        with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                ENDPOINT,
                data={
                    "Action": "AssumeRoleWithWebIdentity",
                    "Version": "2011-06-15",
                    "RoleArn": role_arn,
                    "RoleSessionName": session_name,
                    "WebIdentityToken": token,
                    "DurationSeconds": "900",
                },
            )
    except httpx.HTTPError:
        raise RuntimeError("web_identity_transport_failed_no_response_logged") from None
    if len(response.content) > 1000000 or b"<!DOCTYPE" in response.content.upper():
        raise RuntimeError("unexpected_web_identity_response")
    try:
        body = ElementTree.fromstring(response.content)
    except ElementTree.ParseError:
        raise RuntimeError("invalid_web_identity_response_no_body_logged") from None
    if response.status_code != 200:
        code = body.findtext(NS + "Error/" + NS + "Code")
        if (
            body.tag != NS + "ErrorResponse"
            or not code
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,79}", code)
        ):
            raise RuntimeError("unclassified_web_identity_failure_no_body_logged")
        raise AwsFailure(code)
    if body.tag != NS + "AssumeRoleWithWebIdentityResponse":
        raise RuntimeError("unexpected_web_identity_success_shape")
    credentials = body.find(NS + "AssumeRoleWithWebIdentityResult/" + NS + "Credentials")
    if credentials is None:
        raise RuntimeError("web_identity_credentials_missing")
    values = {
        name: credentials.findtext(NS + name)
        for name in ["AccessKeyId", "SecretAccessKey", "SessionToken", "Expiration"]
    }
    if not all(values.values()):
        raise RuntimeError("web_identity_credentials_incomplete")
    try:
        remaining = (datetime.fromisoformat(values["Expiration"]) - datetime.now(UTC)).total_seconds()
    except TypeError, ValueError:
        raise RuntimeError("web_identity_expiry_invalid") from None
    if not 0 < remaining <= 905:
        raise RuntimeError("web_identity_expiry_outside_requested_session")
    return values

import json
from uuid import uuid4

import httpx
import pytest

from platform_core.application_delivery import ApplicationApi, application_client, identity, publisher_role


@pytest.mark.parametrize("value", [None, {}, {"metadata": False}, {"metadata": []}])
def test_malformed_metadata_is_not_an_application_identity(value):
    with pytest.raises(ValueError):
        identity(value, "svc-example")


@pytest.mark.parametrize("name", ["idp-app-", "idp-app-../../other", "other", "idp-app-" + "x" * 64])
def test_uncontrolled_service_account_is_rejected(name):
    with pytest.raises(ValueError):
        publisher_role(str(uuid4()), name)


@pytest.mark.parametrize(
    "server",
    [
        "http://127.0.0.1:8001",
        "https://user:secret@localhost",
        "https://localhost/path",
        "https://localhost?token=x",
    ],
)
def test_connection_profile_requires_an_explicit_https_api_without_credentials(tmp_path, server):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"server": server, "ca_file": "/missing", "token_file": "/missing"}))
    profile.chmod(0o600)
    with pytest.raises(ValueError, match="HTTPS"):
        with application_client(profile):
            pytest.fail("Rejected profiles must not establish a connection")


def test_publicly_readable_connection_profile_is_rejected(tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text("{}")
    profile.chmod(0o644)
    with pytest.raises(ValueError, match="private"):
        with application_client(profile):
            pytest.fail("Public profile was accepted")


def test_patch_is_json_patch_to_exact_resource_and_no_creation_method_exists():
    sid = str(uuid4())
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(409)

    with httpx.Client(
        base_url="https://kube.example.invalid", transport=httpx.MockTransport(handle)
    ) as client:
        api = ApplicationApi(client, sid)
        patch = [{"op": "test", "path": "/metadata/resourceVersion", "value": "opaque-value"}]
        api.patch(patch)
    assert len(requests) == 1 and requests[0].method == "PATCH"
    assert requests[0].url.path.endswith("/applications/svc-" + sid.replace("-", ""))
    assert requests[0].headers["content-type"] == "application/json-patch+json"
    assert json.loads(requests[0].content) == patch
    assert not hasattr(api, "create") and not hasattr(api, "delete")

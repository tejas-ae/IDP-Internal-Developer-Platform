# ruff: noqa: F401, F811
"""Real loopback HTTPS and fixture CLI; AWS, catalog and Kubernetes answers simulated."""

import base64
import hashlib
import importlib.util
import json
import logging
import ssl
import subprocess
import sys
import threading
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

import httpcore
import httpx
import pytest
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from test_delete_guard import case
from test_writer_connections import ACCOUNT, ARN, KEY, setup, wired
from test_writer_connections import files as base_files
from test_writer_operator import setup as operator_case
from test_writer_startup import selection_for

from platform_core import writer_kubernetes as kube
from platform_core.deletion_inventory import checksum
from platform_core.holder_creation import HolderCreationJournal
from platform_core.holder_image_revision import HolderImageRevision
from platform_core.holder_image_update import HolderImageUpdateJournal
from platform_core.runner_contract import Rejected
from platform_core.writer_pod import IDENTITY_ENV, IDENTITY_MOUNT, IDENTITY_VOLUME, admitted_holder_labels
from platform_core.writer_startup import HolderStartupBudget

HOST = "original.us-east-1.eks.amazonaws.com"


@pytest.fixture
def files(base_files, operator_case):
    selected = operator_case["expected"]
    base_files["release"].update(
        service_id=selected["service_id"],
        operation_id=selected["previous_operation_id"],
        create_operation_id=selected["provisioning_operation_id"],
    )
    base_files["selected"].update(
        service_id=selected["service_id"],
        previous_operation_id=selected["previous_operation_id"],
        provisioning_operation_id=selected["provisioning_operation_id"],
    )
    for path, value in base_files["values"].items():
        path.write_text(json.dumps(value))
    return base_files


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    path = tmp_path_factory.mktemp("operator-kube-tls")
    now = datetime.now(UTC)
    ca_key, leaf_key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Local Kubernetes fixture CA")])

    def cert(subject, key):
        return (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(hours=1))
        )

    ca = (
        cert(name, ca_key)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    leaf = (
        cert(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)]), leaf_key)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(HOST)]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    (path / "leaf.pem").write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    (path / "key.pem").write_bytes(
        leaf_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    (path / "key.pem").chmod(0o600)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(path / "leaf.pem", path / "key.pem")

    def server_context():
        value = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        value.load_cert_chain(path / "leaf.pem", path / "key.pem")
        return value

    wrong = (
        cert(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "wrong.test")]), leaf_key)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("wrong.test")]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    (path / "wrong.pem").write_bytes(wrong.public_bytes(serialization.Encoding.PEM))
    wrong_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    wrong_context.load_cert_chain(path / "wrong.pem", path / "key.pem")
    extra = (
        cert(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Extra fixture CA")]), leaf_key)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    return {
        "context": context,
        "server_context": server_context,
        "wrong_hostname": wrong_context,
        "extra_ca": extra.public_bytes(serialization.Encoding.PEM).decode(),
        "ca": ca.public_bytes(serialization.Encoding.PEM).decode(),
    }


@pytest.fixture
def connection(wired, certificates, tmp_path, monkeypatch, case, operator_case):
    s, aws = wired
    cluster = json.loads(aws["replies"]["DescribeCluster"])["cluster"]
    cluster["certificateAuthority"]["data"] = base64.b64encode(certificates["ca"].encode()).decode()
    aws["replies"]["DescribeCluster"] = json.dumps({"cluster": cluster})
    config = s["files"]["root"] / ".local/cloud/kubeconfig"
    config.write_text(
        yaml.safe_dump(
            {
                "apiVersion": "v1",
                "kind": "Config",
                "preferences": {},
                "current-context": "idp-aws",
                "clusters": [
                    {
                        "name": cluster["arn"],
                        "cluster": {
                            "server": cluster["endpoint"],
                            "certificate-authority-data": cluster["certificateAuthority"]["data"],
                        },
                    }
                ],
                "contexts": [
                    {"name": "idp-aws", "context": {"cluster": cluster["arn"], "user": "idp-operator"}}
                ],
                "users": [
                    {
                        "name": "idp-operator",
                        "user": {
                            "exec": {
                                "apiVersion": "client.authentication.k8s.io/v1beta1",
                                "command": "aws",
                                "args": [
                                    "--region",
                                    "us-east-1",
                                    "eks",
                                    "get-token",
                                    "--cluster-name",
                                    "idp-development",
                                    "--output",
                                    "json",
                                ],
                            }
                        },
                    }
                ],
            }
        )
    )
    config.chmod(0o600)
    cli_state = tmp_path / "cli.json"
    cli_state.write_text(json.dumps({"calls": [], "mode": None, "now": datetime.now(UTC).isoformat()}))
    cli_state.chmod(0o600)
    executable = tmp_path / "aws"
    executable.write_text(f"""#!{sys.executable}
import base64,json,os,sys
from datetime import UTC,datetime,timedelta
from pathlib import Path
from urllib.parse import urlencode
p=Path({str(cli_state)!r});s=json.loads(p.read_bytes())
s['calls'].append({{'args':sys.argv[1:],'env_names':sorted(os.environ),'key_matches':os.environ.get('AWS_ACCESS_KEY_ID')=={KEY!r}}})
p.write_text(json.dumps(s))
if s['mode']=='lost':sys.exit(2)
now=datetime.fromisoformat(s['now'])
q={{'Action':'GetCallerIdentity','Version':'2011-06-15','X-Amz-Algorithm':'AWS4-HMAC-SHA256','X-Amz-Credential':{KEY!r}+'/'+now.strftime('%Y%m%d')+'/us-east-1/sts/aws4_request','X-Amz-Date':now.strftime('%Y%m%dT%H%M%SZ'),'X-Amz-Expires':'60','X-Amz-SignedHeaders':'host;x-k8s-aws-id','X-Amz-Signature':'a'*64}}
url='https://sts.us-east-1.amazonaws.com/?'+urlencode(q)
token='k8s-aws-v1.'+base64.urlsafe_b64encode(url.encode()).decode().rstrip('=')
if s['mode']=='foreign':token=token.replace('k8s','other',1)
print(json.dumps({{'apiVersion':'client.authentication.k8s.io/v1','kind':'ExecCredential','spec':{{}},'status':{{'token':token,'expirationTimestamp':(now+timedelta(seconds=-1 if s['mode']=='expired' else 840)).isoformat()}}}}))
""")
    executable.chmod(0o700)
    state = {
        "mode": None,
        "requests": [],
        "after": lambda path: None,
        "cli_path": cli_state,
        "tool": executable,
        "config": config,
        "now": datetime.now(UTC),
        "tick": 0,
        "clients": [],
        "aws": aws,
        "identity": s,
    }

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def do_GET(self):
            self.respond()

        def do_POST(self):
            self.respond()

        def do_PATCH(self):
            self.respond()

        def respond(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            state["requests"].append(
                {
                    "method": self.command,
                    "path": self.path,
                    "body": json.loads(body) if body else None,
                    "authorization": self.headers.get("Authorization"),
                }
            )
            if self.path == kube.SELF:
                result = {
                    **kube.SELF_BODY,
                    "status": {
                        "userInfo": {
                            "username": ARN + "-foreign" if state["mode"] == "identity" else ARN,
                            "groups": ["system:authenticated"],
                        }
                    },
                }
            elif self.path == kube.ACCESS:
                result = {
                    **json.loads(body),
                    "status": {"allowed": state["mode"] != "denied", "denied": state["mode"] == "denied"},
                }
                if state["mode"] == "bad_access":
                    result["spec"] = {"foreign": "request"}
                elif state.get("omit_empty_group"):
                    attrs = result["spec"]["resourceAttributes"]
                    if attrs.get("group") == "":
                        attrs.pop("group", None)
            elif self.path == kube.TOKEN:
                result = {
                    "apiVersion": "authentication.k8s.io/v1",
                    "kind": "TokenReview",
                    "spec": json.loads(body)["spec"],
                    "status": {"authenticated": False},
                }
                if state.get("token_review_response") is not None:
                    result = state["token_review_response"](json.loads(body))
            elif self.command == "PATCH" and self.path == state.get("pod_path"):
                update = state["image_update"]
                retained = update._read(custody=True)
                assert retained["dispatched"] and retained["send_claimed"]
                assert retained["returned"] is None
                assert json.loads(body) == update.request["body"]
                current = state["objects"][self.path]
                assert current["metadata"]["uid"] == retained["request"]["body"][0]["value"]
                assert current["metadata"]["resourceVersion"] == retained["request"]["body"][1]["value"]
                assert current["spec"]["containers"][0]["image"] == retained["request"]["body"][2]["value"]
                if state.get("image_update_mode") == "conflict":
                    result = {"apiVersion": "v1", "kind": "Status", "reason": "Conflict", "code": 409}
                else:
                    current["spec"]["containers"][0]["image"] = update.revision.image
                    current["metadata"]["resourceVersion"] = "2"
                    result = deepcopy(current)
                    if state.get("image_update_mode") == "wrong_uid":
                        result["metadata"]["uid"] = str(uuid4())
                    if state.get("image_update_mode") == "running_reply":
                        result["status"]["phase"] = "Running"
            elif self.command == "POST" and self.path in state.get("creation_collections", {}):
                result = deepcopy(json.loads(body))
                result["metadata"].update(uid=str(uuid4()), resourceVersion="1")
                if result.get("kind") == "Pod":
                    result["metadata"]["labels"] = admitted_holder_labels(result)
                path = state["creation_collections"][self.path]
                state["objects"][path] = deepcopy(result)
                state["missing"].discard(path)
            else:
                result = deepcopy(
                    state.get("objects", {}).get(self.path, {"kind": "Pod", "apiVersion": "v1"})
                )
            missing = self.path in state.get("missing", set())
            if missing:
                result = state.get("missing_body") or {
                    "apiVersion": "v1",
                    "kind": "Status",
                    "status": "Failure",
                    "reason": "NotFound",
                    "code": 404,
                }
            raw = json.dumps(result).encode()
            if state["mode"] == "oversize":
                raw = b"x" * (kube.LIMIT + 1)
            state["after"](self.path)
            if self.command == "PATCH" and state.get("image_update_mode") == "lost":
                self.close_connection = True
                self.connection.close()
                return
            self.send_response(
                404
                if missing
                else 409
                if self.command == "PATCH" and state.get("image_update_mode") == "conflict"
                else 302
                if state["mode"] == "redirect"
                else 503
                if self.command == "POST"
                and self.path in state.get("creation_collections", {})
                and state.get("creation_uncertain")
                else 201
                if self.command == "POST"
                else 200
            )
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            if state["mode"] == "redirect":
                self.send_header("Location", "https://foreign.invalid/")
            if state["mode"] == "compressed":
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            try:
                self.wfile.write(raw)
            except BrokenPipeError, ConnectionResetError:
                pass

    state["server_errors"] = []
    state["peer_disconnects"] = 0

    class Server(ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            if isinstance(sys.exception(), (ConnectionResetError, BrokenPipeError, ssl.SSLEOFError)):
                state["peer_disconnects"] += 1
            else:
                state["server_errors"].append(type(sys.exception()).__name__)

    server = Server(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.socket = certificates["server_context"]().wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    class Route(httpcore.SyncBackend):
        def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
            assert host == HOST and port == 443
            return super().connect_tcp(
                "127.0.0.1",
                server.server_port,
                timeout=timeout,
                local_address=local_address,
                socket_options=socket_options,
            )

    snapshot = deepcopy(case[1])
    snapshot["binding"]["evidence_mode"] = "aws"
    snapshot["execution"]["plan"]["evidence_mode"] = "aws"
    catalog = operator_case["reader"]
    catalog.inspect()
    state["snapshot"] = snapshot
    monkeypatch.setattr(catalog, "guard", lambda binding: deepcopy(state["snapshot"]))

    def make(**kwargs):
        clock_state = json.loads(cli_state.read_bytes())
        clock_state["now"] = state["now"].isoformat()
        cli_state.write_text(json.dumps(clock_state))
        client = kube.OriginalKubernetesClient(
            aws["preview"],
            executable,
            hashlib.sha256(executable.read_bytes()).hexdigest(),
            hashlib.sha256(config.read_bytes()).hexdigest(),
            clock=lambda: state["now"],
            monotonic=lambda: state["tick"],
            **kwargs,
        )
        client.transport._pool._network_backend = Route()
        state["clients"].append(client)
        return client

    state.update(make=make, catalog=catalog, server=server)
    yield state
    for client in state["clients"]:
        client.close()
    server.shutdown()
    server.server_close()
    thread.join(2)
    assert not state["server_errors"]


def calls(s):
    return json.loads(s["cli_path"].read_bytes())["calls"]


def test_actual_https_identity_and_access_review_keep_operator_credentials_private(connection, monkeypatch):
    s = connection
    monkeypatch.setenv("AWS_SESSION_TOKEN", "must-not-inherit")
    monkeypatch.setenv("HTTPS_PROXY", "http://foreign.invalid")
    with s["make"]() as client:
        assert isinstance(client, httpx.Client) and client.authenticated
        assert client.token_review_access() is True
        assert client.authentication_calls == 2
        assert "authorization" not in client.headers
        for c in calls(s):
            assert (
                c["key_matches"]
                and "AWS_SESSION_TOKEN" not in c["env_names"]
                and "HTTPS_PROXY" not in c["env_names"]
            )
            assert "--role-arn" not in c["args"] and KEY not in str(c["args"])
    assert [r["path"] for r in s["requests"]] == [kube.SELF, kube.ACCESS]
    assert all(r["authorization"].startswith("Bearer k8s-aws-v1.") for r in s["requests"])
    assert ARN not in repr(client)


def test_real_httpx_response_is_usable_by_original_readers(connection):
    s = connection
    with s["make"]() as client:
        path = next(p for p in client.get_paths if "/serviceaccounts/" in p)
        response = client.get(path, follow_redirects=False)
        assert (
            type(response) is httpx.Response
            and response.status_code == 200
            and response.json()["kind"] == "Pod"
        )
        assert response.request.method == "GET" and response.request.url.path == path


@pytest.mark.parametrize("resource", ["pods", "jobs"])
def test_original_namespace_inventory_routes_are_read_only_and_unfiltered(connection, resource):
    s = connection
    ns = "idp-run-" + s["catalog"].binding["service_id"].replace("-", "")
    path = ("/api/v1/" if resource == "pods" else "/apis/batch/v1/") + "namespaces/" + ns + "/" + resource
    with s["make"]() as client:
        assert client.get(path).status_code == 200
        count = len(calls(s))
        with pytest.raises(Rejected):
            client.get(path + "?labelSelector=reviewed")
        assert len(calls(s)) == count


@pytest.mark.parametrize(
    "operation",
    ["put", "patch", "delete", "foreign_origin", "foreign_namespace", "query", "impersonation", "host"],
)
def test_routes_cannot_mutate_or_escape_original_service(connection, operation):
    s = connection
    with s["make"]() as client:
        count = len(calls(s))
        path = next(iter(client.get_paths))
        with pytest.raises(Rejected):
            if operation in {"put", "patch", "delete"}:
                getattr(client, operation)(path)
            elif operation == "foreign_origin":
                client.get("https://foreign.invalid/api/v1/secrets")
            elif operation == "foreign_namespace":
                client.get("/api/v1/namespaces/default/secrets")
            elif operation == "query":
                client.get(path + "?watch=true")
            else:
                client.get(
                    path,
                    headers={"Impersonate-User": "root"}
                    if operation == "impersonation"
                    else {"Host": "foreign.invalid"},
                )
        assert len(calls(s)) == count and len(s["requests"]) == 1


@pytest.mark.parametrize("mode", ["lost", "foreign", "expired"])
def test_bad_operator_token_refuses_before_https_and_does_not_retry(connection, mode):
    s = connection
    record = json.loads(s["cli_path"].read_bytes())
    record["mode"] = mode
    s["cli_path"].write_text(json.dumps(record))
    with pytest.raises(Rejected):
        with s["make"]():
            pass
    assert len(calls(s)) == 1 and not s["requests"]


@pytest.mark.parametrize("mode", ["identity", "redirect", "oversize", "compressed"])
def test_untrusted_identity_or_response_does_not_produce_an_authenticated_client(connection, mode):
    connection["mode"] = mode
    with pytest.raises(Rejected):
        with connection["make"]():
            pass
    assert len(connection["requests"]) == 1


def test_access_denial_is_a_reported_result_and_does_not_install_permission(connection):
    s = connection
    with s["make"]() as client:
        s["mode"] = "denied"
        assert client.token_review_access() is False
    assert [r["path"] for r in s["requests"]] == [kube.SELF, kube.ACCESS]


def test_malformed_access_review_stops_later_work(connection):
    s = connection
    with s["make"]() as client:
        s["mode"] = "bad_access"
        with pytest.raises(Rejected):
            client.token_review_access()
        assert client.poisoned


def test_token_review_requires_real_current_action_before_any_holder_token_is_sent(connection):
    s = connection
    with s["make"]() as client:
        with pytest.raises(Rejected):
            client.post(kube.TOKEN, json={"token": "never-send-this-holder-token"})
        assert len(s["requests"]) == 1 and len(calls(s)) == 1


def test_original_action_token_review_uses_same_catalog_guard_and_real_response(connection):
    s = connection
    with s["make"](catalog=s["catalog"]) as client:
        spec = {
            "token": "simulated-holder-token",
            "audiences": ["urn:idp:writer-holder:" + checksum(client.binding)],
        }
        response = client.post(
            kube.TOKEN,
            json={"apiVersion": "authentication.k8s.io/v1", "kind": "TokenReview", "spec": spec},
            follow_redirects=False,
        )
        assert response.status_code == 201 and response.json()["spec"] == spec
        assert response.json()["status"]["authenticated"] is False
    assert s["requests"][-1]["path"] == kube.TOKEN


@pytest.mark.parametrize(
    "fault",
    [
        "config",
        "tool",
        "credentials",
        "catalog",
        "clock",
        "wall_clock",
        "lifetime",
        "hooks",
        "pool",
        "tls_store",
    ],
)
def test_current_inputs_and_authority_are_rechecked_before_authentication(connection, certificates, fault):
    s = connection
    with s["make"](catalog=s["catalog"] if fault == "catalog" else None) as client:
        count = len(calls(s))
        if fault == "config":
            s["config"].write_text(s["config"].read_text() + "\n")
        elif fault == "tool":
            s["tool"].write_text(s["tool"].read_text() + "\n")
        elif fault == "credentials":
            s["identity"]["paths"]["credentials"].write_text("[foreign]\n")
        elif fault == "catalog":
            s["snapshot"]["service"]["desired_state"] = "present"
        elif fault == "clock":
            s["tick"] = -1
        elif fault == "wall_clock":
            s["now"] -= timedelta(seconds=1)
        elif fault == "lifetime":
            s["now"] += timedelta(seconds=901)
            s["tick"] = 901
        elif fault == "hooks":
            client.event_hooks["request"].append(lambda request: None)
        elif fault == "pool":
            client.pool._ssl_context = ssl._create_unverified_context()
        else:
            client.tls.load_verify_locations(cadata=certificates["extra_ca"])
        with pytest.raises(Rejected):
            client.token_review_access()
        assert len(calls(s)) == count and len(s["requests"]) == 1


def test_client_checks_inputs_after_response_and_preserves_no_success(connection):
    s = connection
    with s["make"]() as client:

        def changed(path):
            if path == kube.ACCESS:
                s["config"].write_text(s["config"].read_text() + "\n")

        s["after"] = changed
        with pytest.raises(Rejected):
            client.token_review_access()
        assert client.poisoned and len(s["requests"]) == 2


def test_no_token_is_prepared_after_client_close(connection):
    s = connection
    with s["make"]() as client:
        pass
    count = len(calls(s))
    with pytest.raises(Rejected):
        client.token_review_access()
    assert len(calls(s)) == count


def test_wrong_server_hostname_fails_real_tls_before_http_request(connection, certificates):
    s = connection

    def wrong_hostname(socket, server_name, context):
        socket.context = certificates["wrong_hostname"]

    s["server"].socket.context.set_servername_callback(wrong_hostname)
    with pytest.raises(Rejected):
        with s["make"]():
            pass
    assert not s["requests"] and len(calls(s)) == 1


def test_request_deadline_is_rechecked_after_server_acceptance(connection):
    s = connection
    with s["make"]() as client:

        def late(path):
            if path == kube.ACCESS:
                s["now"] += timedelta(seconds=16)
                s["tick"] += 16

        s["after"] = late
        with pytest.raises(Rejected):
            client.token_review_access()
        assert client.poisoned and len(s["requests"]) == 2


def test_overlapping_request_refuses_without_collecting_another_token(connection):
    s = connection
    with s["make"]() as client:
        client.mutex.acquire()
        try:
            with pytest.raises(Rejected):
                client.token_review_access()
        finally:
            client.mutex.release()
        assert len(calls(s)) == 1 and len(s["requests"]) == 1


def test_fixture_token_signing_follows_the_injected_client_clock(connection):
    s = connection
    s["now"] += timedelta(seconds=20)
    s["tick"] += 20
    with s["make"]() as client:
        assert client.authenticated and client.authentication_calls == 1
    assert len(s["requests"]) == 1


def startup_budget(s):
    catalog = s["catalog"]
    return HolderStartupBudget(
        catalog.binding,
        selection_for(catalog.binding),
        catalog.guard,
        clock=lambda: s["now"],
        monotonic=lambda: s["tick"],
    )


def test_startup_window_clamps_real_cli_and_https_waits(connection, monkeypatch):
    s = connection
    budget = startup_budget(s).start()
    s["tick"] += 58.75
    cli, http = [], []
    original_run = kube.subprocess.run

    def run(*args, **kwargs):
        cli.append(kwargs["timeout"])
        return original_run(*args, **kwargs)

    monkeypatch.setattr(kube.subprocess, "run", run)
    client = s["make"](catalog=s["catalog"], startup=budget)
    original_handle = client.transport.handle_request

    def handle(request):
        http.append(dict(request.extensions["timeout"]))
        return original_handle(request)

    monkeypatch.setattr(client.transport, "handle_request", handle)
    with client:
        assert client.token_review_access()
    assert cli == [1.25, 1.25]
    assert len(http) == 2 and all(0 < v <= 1.25 for waits in http for v in waits.values())
    assert budget.state == "active" and budget.remaining() == 1.25


def test_startup_expiring_during_cli_authentication_sends_no_https_request(connection, monkeypatch):
    s = connection
    budget = startup_budget(s).start()
    original_run = kube.subprocess.run

    def run(*args, **kwargs):
        result = original_run(*args, **kwargs)
        s["tick"] += 60
        return result

    monkeypatch.setattr(kube.subprocess, "run", run)
    client = s["make"](catalog=s["catalog"], startup=budget)
    with pytest.raises(Rejected, match="operator_authentication_unavailable"):
        client.__enter__()
    assert not s["requests"] and client.poisoned and budget.state == "failed"


def test_late_https_body_refuses_and_consumes_startup_attempt(connection):
    s = connection
    budget = startup_budget(s).start()
    client = s["make"](catalog=s["catalog"], startup=budget)
    s["after"] = lambda _: s.update(tick=s["tick"] + 60)
    with pytest.raises(Rejected, match="operator_authentication_unavailable"):
        client.__enter__()
    assert len(s["requests"]) == 1 and budget.state == "failed" and client.poisoned
    with pytest.raises(Rejected):
        client.token_review_access()
    assert len(s["requests"]) == 1


def test_startup_client_requires_original_action_and_guard(connection):
    s = connection
    budget = startup_budget(s)
    with pytest.raises(Rejected, match="original_startup"):
        s["make"](startup=budget)
    assert not s["requests"] and not calls(s)


def test_removing_client_startup_guard_refuses_original_attempt(connection):
    s = connection
    budget = startup_budget(s).start()
    client = s["make"](catalog=s["catalog"], startup=budget)
    client.startup = None
    with pytest.raises(Rejected, match="operator_authentication_unavailable"):
        client.__enter__()
    assert budget.state == "failed" and not s["requests"]


def test_completed_startup_restores_existing_runtime_request_limits(connection, monkeypatch):
    s = connection
    budget = startup_budget(s)
    client = s["make"](catalog=s["catalog"], startup=budget)
    limits = []
    original_run = kube.subprocess.run

    def run(*args, **kwargs):
        limits.append(kwargs["timeout"])
        return original_run(*args, **kwargs)

    monkeypatch.setattr(kube.subprocess, "run", run)
    with client:
        budget.start().complete()
        s["tick"] += 61
        assert client.token_review_access()
    assert limits == [10, 10] and budget.state == "completed"


@pytest.fixture
def updating(connection):
    s = connection
    selected = selection_for(s["catalog"].binding)
    repo = f"{ACCOUNT}.dkr.ecr.us-east-1.amazonaws.com/idp/holders/" + s["catalog"].binding["action_id"]
    plan = kube.RunnerHolderPod(s["catalog"], repo + "@sha256:" + "a" * 64)
    namespace = {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {
            "name": plan.namespace,
            "uid": selected["namespace"]["uid"],
            "resourceVersion": "1",
            "labels": {"idp-runner": "controlled"},
        },
        "status": {"phase": "Active"},
    }
    account = {
        "apiVersion": "v1",
        "kind": "ServiceAccount",
        "metadata": {
            "name": "terraform",
            "namespace": plan.namespace,
            "uid": selected["service_account"]["uid"],
            "resourceVersion": "1",
        },
        "automountServiceAccountToken": False,
    }
    pod = plan.manifest()
    pod["metadata"].update(uid=selected["pod"]["uid"], resourceVersion="1")
    pod["metadata"]["labels"] = admitted_holder_labels(pod)
    pod["spec"]["nodeName"] = "original-fixture-node"
    pod["spec"]["containers"][0]["env"] += deepcopy(IDENTITY_ENV)
    pod["spec"]["containers"][0]["volumeMounts"].append(deepcopy(IDENTITY_MOUNT))
    pod["spec"]["volumes"].insert(0, deepcopy(IDENTITY_VOLUME))
    pod["status"] = {"phase": "Pending", "conditions": [{"type": "PodScheduled", "status": "True"}]}
    from platform_core.deletion_inventory import object_pin

    issuer = selected["context"]["issuer"]
    plan.select(
        namespace, account, pod, issuer, reviewed_pod_pin=object_pin(pod, "Pod", plan.name, plan.namespace)
    )
    creation = HolderCreationJournal(s["identity"]["selection"], plan, create=True)
    creation.directory.mkdir(parents=True, mode=0o700)
    with creation:
        body = creation.prepare_pod()
        creation.dispatch("pod", body)
        creation.claim_send("pod", body)
        creation.acknowledge("pod", body, pod)
        revision = HolderImageRevision(
            creation, repo + "@sha256:" + "b" * 64, namespace, account, pod, issuer, secret=None
        )
        update = HolderImageUpdateJournal(revision, create=True)
        update.directory.mkdir(parents=True, mode=0o700)
        pod_path = f"/api/v1/namespaces/{plan.namespace}/pods/{plan.name}"
        secret_path = f"/api/v1/namespaces/{plan.namespace}/secrets/{plan.secret_name}"
        s.update(
            creation=creation,
            image_update=update,
            pod_path=pod_path,
            secret_path=secret_path,
            missing={secret_path},
            objects={
                f"/api/v1/namespaces/{plan.namespace}": namespace,
                f"/api/v1/namespaces/{plan.namespace}/serviceaccounts/terraform": account,
                pod_path: pod,
            },
        )
        with update:
            yield s


def update_client(s):
    return s["make"](catalog=s["catalog"], creation=s["creation"], image_update=s["image_update"])


def update_record(s):
    return json.loads((s["image_update"].directory / "update.json").read_bytes())


@pytest.fixture
def configured(updating, certificates):
    """Synthetic Secret bytes; actual profile construction is covered separately."""
    s = updating
    with update_client(s) as client:
        client.update_holder_image()
        plan = s["creation"].adopt_image_update(s["image_update"], **client._image_update_observations())
    body = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {
            "name": plan.secret_name,
            "namespace": plan.namespace,
            "labels": {"writer-action": plan.binding["action_id"]},
            "ownerReferences": [
                {"apiVersion": "v1", "kind": "Pod", "name": plan.name, "uid": plan.selected["pod"]["uid"]}
            ],
        },
        "type": "Opaque",
        "immutable": True,
        "data": {
            "profile.json": base64.b64encode(b"synthetic bounded profile").decode(),
            "ca.pem": base64.b64encode(certificates["ca"].encode()).decode(),
        },
    }
    s["creation"]._prepare("secret", body, holder_update=s["creation"]._holder_selection.record)
    s.update(
        startup_plan=plan,
        secret_body=body,
        creation_collections={s["secret_path"].rsplit("/", 1)[0]: s["secret_path"]},
    )
    return s


def updated_startup(s, *, selected=None):
    return HolderStartupBudget(
        s["catalog"].binding,
        s["startup_plan"].selected if selected is None else selected,
        s["catalog"].guard,
        clock=lambda: s["now"],
        monotonic=lambda: s["tick"],
    )


def test_updated_selection_reaches_the_existing_timed_secret_path(configured):
    s = configured
    pod_before = deepcopy(s["creation"]._read()["slots"]["pod"])
    budget = updated_startup(s)
    with s["make"](catalog=s["catalog"], creation=s["creation"], startup=budget) as client:
        assert budget.state == "prepared"
        response = client.create_holder("secret", s["secret_body"])
        assert response.status_code == 201 and budget.state == "active"
        assert client.creation.active_plan().selected == s["startup_plan"].selected
    assert s["creation"].plan.image != s["startup_plan"].image
    assert s["creation"]._read()["slots"]["pod"] == pod_before
    assert s["creation"]._read()["slots"]["secret"]["acknowledged"] is not None
    assert sum(r["method"] == "PATCH" for r in s["requests"]) == 1
    assert sum(r["method"] == "POST" and r["path"].endswith("/secrets") for r in s["requests"]) == 1
    # This fixture creates no process and performs no runner authentication.
    assert s["objects"][s["pod_path"]]["status"]["phase"] == "Pending"


def test_startup_budget_for_the_old_definition_cannot_release_new_configuration(configured):
    s = configured
    budget = updated_startup(s, selected=s["creation"].plan.selected)
    count = len(s["requests"])
    with pytest.raises(Rejected, match="scope_mismatch"):
        s["make"](catalog=s["catalog"], creation=s["creation"], startup=budget)
    assert budget.state == "failed" and len(s["requests"]) == count
    assert not s["creation"]._read()["slots"]["secret"]["dispatched"]


def test_historical_selection_does_not_replace_the_fresh_pending_check(configured):
    s = configured
    s["objects"][s["pod_path"]]["status"]["phase"] = "Running"
    budget = updated_startup(s)
    with s["make"](catalog=s["catalog"], creation=s["creation"], startup=budget) as client:
        with pytest.raises(Rejected):
            client.create_holder("secret", s["secret_body"])
    assert budget.state == "failed"
    assert not s["creation"]._read()["slots"]["secret"]["dispatched"]


def test_acknowledged_configuration_cannot_start_another_secret_attempt(configured):
    s = configured
    budget = updated_startup(s)
    with s["make"](catalog=s["catalog"], creation=s["creation"], startup=budget) as client:
        client.create_holder("secret", s["secret_body"])
    second = updated_startup(s)
    with s["make"](catalog=s["catalog"], creation=s["creation"], startup=second) as client:
        with pytest.raises(Rejected, match="prepared_body_required"):
            client.create_holder("secret", s["secret_body"])
    assert second.state == "failed"
    assert sum(r["method"] == "POST" and r["path"].endswith("/secrets") for r in s["requests"]) == 1


def test_image_update_client_cannot_survive_selection_adoption(updating):
    s = updating
    with update_client(s) as client:
        client.update_holder_image()
        observations = client._image_update_observations()
        s["creation"].adopt_image_update(s["image_update"], **observations)
        count = len(s["requests"])
        with pytest.raises(Rejected):
            client.get(s["pod_path"])
        assert client.poisoned and len(s["requests"]) == count


def test_image_update_crosses_real_https_once_and_verifies_fresh_definition(updating):
    s = updating
    before = (s["creation"].directory / "creation.json").read_bytes()
    with update_client(s) as client:
        observed = client.update_holder_image()
        assert observed["update_delivery_verified"] is True and observed["startup_authorized"] is False
    assert [r["method"] for r in s["requests"]].count("PATCH") == 1
    assert [r["method"] for r in s["requests"]].count("GET") == 8
    assert (s["creation"].directory / "creation.json").read_bytes() == before
    assert s["creation"]._read()["slots"]["secret"] is None
    assert update_record(s)["returned"]["body_complete"] is True


@pytest.mark.parametrize("mode", ["lost", "conflict", "wrong_uid", "running_reply"])
def test_uncertain_image_update_is_retained_without_http_resend(updating, mode):
    s = updating
    s["image_update_mode"] = mode
    with update_client(s) as client:
        with pytest.raises(Rejected):
            client.update_holder_image()
        assert client.poisoned
    record = update_record(s)
    assert record["dispatched"] and record["send_claimed"] and record["observation"] is None
    assert (record["returned"] is None) is (mode == "lost")
    with update_client(s) as another:
        with pytest.raises(Rejected):
            another.update_holder_image()
    assert [r["method"] for r in s["requests"]].count("PATCH") == 1


@pytest.mark.parametrize("mode", ["catalog", "deadline", "started", "secret"])
def test_returned_image_response_survives_later_refusal(updating, mode):
    s = updating

    def after(path):
        if path != s["pod_path"] or not any(r["method"] == "PATCH" for r in s["requests"]):
            return
        if mode == "catalog":
            s["snapshot"]["complete"] = False
        elif mode == "deadline":
            s["tick"] += 60
        elif mode == "started":
            s["objects"][s["pod_path"]]["status"]["phase"] = "Running"
        elif mode == "secret":
            s["missing"].discard(s["secret_path"])
            s["objects"][s["secret_path"]] = {"apiVersion": "v1", "kind": "Secret"}

    with update_client(s) as client:
        s["after"] = after
        with pytest.raises(Rejected):
            client.update_holder_image()
    record = update_record(s)
    assert record["dispatched"] and record["send_claimed"]
    assert record["returned"] is not None and record["observation"] is None
    assert [r["method"] for r in s["requests"]].count("PATCH") == 1


def test_direct_patch_cannot_bypass_image_update_or_consume_its_send(updating):
    s = updating
    proposed = s["image_update"].request
    with update_client(s) as client:
        count = len(calls(s))
        with pytest.raises(Rejected):
            client.patch(
                proposed["path"],
                content=json.dumps(proposed["body"]).encode(),
                headers={"Content-Type": proposed["content_type"]},
            )
        assert len(calls(s)) == count
    assert len(s["requests"]) == 1 and not update_record(s)["send_claimed"]


def test_image_update_send_is_consumed_before_fresh_operator_authentication(updating):
    s = updating

    def after(path):
        if path == s["secret_path"]:
            state = json.loads(s["cli_path"].read_bytes())
            state["mode"] = "lost"
            s["cli_path"].write_text(json.dumps(state))

    with update_client(s) as client:
        s["after"] = after
        with pytest.raises(Rejected):
            client.update_holder_image()
    record = update_record(s)
    assert record["dispatched"] and record["send_claimed"] and record["returned"] is None
    assert all(r["method"] != "PATCH" for r in s["requests"])


def test_image_update_guard_cannot_be_removed_from_an_authenticated_client(updating):
    s = updating
    client = update_client(s)
    client.image_update = None
    with pytest.raises(Rejected):
        client.__enter__()
    assert not s["requests"] and not update_record(s)["dispatched"]


@pytest.mark.parametrize("mode", ["version", "secret", "started"])
def test_changed_pre_send_observation_refuses_without_update_intent(updating, mode):
    s = updating
    if mode == "version":
        s["objects"][s["pod_path"]]["metadata"]["resourceVersion"] = "3"
    elif mode == "started":
        s["objects"][s["pod_path"]]["status"]["phase"] = "Running"
    else:
        s["missing"].discard(s["secret_path"])
        s["objects"][s["secret_path"]] = {"apiVersion": "v1", "kind": "Secret"}
    with update_client(s) as client:
        with pytest.raises(Rejected):
            client.update_holder_image()
    assert not update_record(s)["dispatched"]
    assert all(r["method"] != "PATCH" for r in s["requests"])


@pytest.fixture
def creating(connection):
    s = connection
    selection = s["identity"]["selection"]
    plan = kube.RunnerHolderPod(s["catalog"], "registry.test/holder@sha256:" + "d" * 64)
    journal = HolderCreationJournal(selection, plan, create=True)
    journal.directory.mkdir(parents=True, mode=0o700)
    pod = f"/api/v1/namespaces/{plan.namespace}/pods/{plan.name}"
    secret = f"/api/v1/namespaces/{plan.namespace}/secrets/{plan.secret_name}"
    s.update(
        creation=journal,
        creation_plan=plan,
        objects={},
        missing={pod, secret},
        creation_collections={pod.rsplit("/", 1)[0]: pod, secret.rsplit("/", 1)[0]: secret},
        pod_path=pod,
        secret_path=secret,
    )
    with journal:
        s["pod_body"] = journal.prepare_pod()
        yield s


def test_exact_holder_create_consumes_durable_send_before_real_https(creating):
    s = creating
    j = s["creation"]
    observed = []

    def check(path):
        if path in s["creation_collections"]:
            record = j._read()
            observed.append(record["slots"]["pod"]["dispatched"] and record["slots"]["pod"]["send_claimed"])

    s["after"] = check
    with s["make"](catalog=s["catalog"], creation=j) as client:
        response = client.create_holder("pod", s["pod_body"])
        assert response.status_code == 201
    assert observed == [True]
    record = j._read()
    assert record["slots"]["pod"]["acknowledged"]["uid"] == s["objects"][s["pod_path"]]["metadata"]["uid"]
    assert [r["path"] for r in s["requests"]] == [kube.SELF, s["pod_path"], s["pod_path"].rsplit("/", 1)[0]]


def test_uncertain_create_never_resends_or_adopts_a_later_matching_object(creating):
    s = creating
    j = s["creation"]
    s["creation_uncertain"] = True
    with s["make"](catalog=s["catalog"], creation=j) as client:
        with pytest.raises(Rejected, match="unacknowledged"):
            client.create_holder("pod", s["pod_body"])
    assert s["pod_path"] in s["objects"]
    with s["make"](catalog=s["catalog"], creation=j) as another:
        raw = json.loads(another.get(s["pod_path"]).content)
        assert j.observe("pod", raw)["acknowledged"] is False
        with pytest.raises(Rejected, match="prepared_body_required"):
            another.create_holder("pod", s["pod_body"])
    assert sum(r["method"] == "POST" and r["path"] in s["creation_collections"] for r in s["requests"]) == 1


def test_preexisting_name_refuses_before_durable_dispatch(creating):
    s = creating
    j = s["creation"]
    s["missing"].discard(s["pod_path"])
    s["objects"][s["pod_path"]] = deepcopy(s["pod_body"])
    with s["make"](catalog=s["catalog"], creation=j) as client:
        with pytest.raises(Rejected, match="not_proven_absent"):
            client.create_holder("pod", s["pod_body"])
    assert j._read()["slots"]["pod"]["dispatched"] is False
    assert not any(r["path"] in s["creation_collections"] for r in s["requests"])


@pytest.mark.parametrize("fault", ["kind", "reason", "code"])
def test_malformed_not_found_cannot_release_a_create_attempt(creating, fault):
    s = creating
    j = s["creation"]
    s["missing_body"] = {"apiVersion": "v1", "kind": "Status", "reason": "NotFound", "code": 404}
    s["missing_body"][fault] = "wrong"
    with s["make"](catalog=s["catalog"], creation=j) as client:
        with pytest.raises(Rejected, match="not_proven_absent"):
            client.create_holder("pod", s["pod_body"])
    assert not j._read()["slots"]["pod"]["dispatched"]


def test_uploaded_body_cannot_use_the_internal_create_route(creating):
    s = creating
    j = s["creation"]
    with s["make"](catalog=s["catalog"], creation=j) as client:
        with pytest.raises(Rejected, match="request_unavailable"):
            client.post(s["pod_path"].rsplit("/", 1)[0], json=s["pod_body"])
    assert not j._read()["slots"]["pod"]["dispatched"]
    assert len(s["requests"]) == 1


def test_changed_prepared_bytes_never_dispatch_even_to_the_exact_name(creating):
    s = creating
    j = s["creation"]
    body = deepcopy(s["pod_body"])
    body["spec"]["containers"][0]["image"] = "wrong:latest"
    with s["make"](catalog=s["catalog"], creation=j) as client:
        with pytest.raises(Rejected, match="prepared_body_required"):
            client.create_holder("pod", body)
    assert not j._read()["slots"]["pod"]["dispatched"] and len(s["requests"]) == 1


def test_the_same_create_cannot_be_sent_twice_after_success(creating):
    s = creating
    j = s["creation"]
    with s["make"](catalog=s["catalog"], creation=j) as client:
        client.create_holder("pod", s["pod_body"])
        with pytest.raises(Rejected, match="prepared_body_required"):
            client.create_holder("pod", s["pod_body"])
    assert sum(r["method"] == "POST" and r["path"] in s["creation_collections"] for r in s["requests"]) == 1


@pytest.mark.parametrize("suffix", ["", "/other", "/../other"])
def test_creation_selection_does_not_unlock_secret_collections_or_siblings(creating, suffix):
    s = creating
    j = s["creation"]
    base = s["secret_path"].rsplit("/", 1)[0]
    with s["make"](catalog=s["catalog"], creation=j) as client:
        with pytest.raises(Rejected, match="request_unavailable"):
            client.get(base + suffix)
    assert len(s["requests"]) == 1


@pytest.mark.parametrize(
    "fault,category,stage",
    [
        (
            subprocess.TimeoutExpired("private-command", 1, output=b"private-output"),
            "token_timeout",
            "operator_token",
        ),
        (httpx.ReadTimeout("private-endpoint"), "http_timeout", "http_headers"),
        (httpx.ConnectError("private-endpoint"), "transport_error", "http_headers"),
        (Rejected("private-guard-detail"), "guard_rejected", "operator_token"),
        (RuntimeError("private-output"), "unexpected_error", "operator_token"),
    ],
)
def test_failed_request_diagnostic_contains_only_fixed_labels_and_times(
    connection, monkeypatch, fault, category, stage
):
    s = connection
    with s["make"]() as client:

        def fail(*args, **kwargs):
            raise fault

        if stage == "operator_token":
            monkeypatch.setattr(client, "_token", fail)
        else:
            monkeypatch.setattr(httpx.Client, "send", fail)
        path = next(iter(client.get_paths))
        with pytest.raises(Rejected, match="writer_kube_request_unavailable_no_raw_credentials_or_response"):
            client.get(path)
        report = client.last_request_diagnostic
        assert report["outcome"] == "failed"
        assert report["category"] == category and report["stage"] == stage
        assert all(set(item) == {"stage", "elapsed_seconds"} for item in report["checkpoints"])
        times = [item["elapsed_seconds"] for item in report["checkpoints"]]
        assert times == sorted(times) and times[0] >= 0
        assert "private-" not in json.dumps(report) and KEY not in json.dumps(report)
        report["checkpoints"].clear()
        assert client.last_request_diagnostic["checkpoints"]
        assert client.poisoned
        retained = client.last_request_diagnostic
        # Observation must never turn a failed client into an available retry.
        with pytest.raises(Rejected):
            client.get(path)
        assert client.last_request_diagnostic == retained


def test_successful_request_diagnostic_is_bounded_and_replaced(connection):
    with connection["make"]() as client:
        first = client.last_request_diagnostic
        assert first["outcome"] == "complete"
        assert first["stage"] == "complete" and "category" not in first
        client.get(next(iter(client.get_paths)))
        report = client.last_request_diagnostic
        assert len(report["checkpoints"]) == 6
        assert report["checkpoints"] is not first["checkpoints"]
        assert "authorization" not in json.dumps(report).lower()


def test_local_signing_authenticates_each_request_without_a_cli_process(connection, monkeypatch):
    s = connection
    generated = []
    original = kube.local_operator_credential

    def sign(credentials):
        generated.append(True)
        return original(credentials)

    def forbid_process(*args, **kwargs):
        raise AssertionError("no subprocess should be started")

    monkeypatch.setattr(kube, "local_operator_credential", sign)
    monkeypatch.setattr(kube.subprocess, "run", forbid_process)
    with s["make"](local_signing=True) as client:
        path = next(iter(client.get_paths))
        assert client.get(path).status_code == 200
        assert client.get(path).status_code == 200
        assert len(generated) == client.authentication_calls == 3
        assert calls(s) == []
        client.local_signing = False
        with pytest.raises(Rejected):
            client.get(path)
        assert len(generated) == 3 and client.poisoned


@pytest.mark.parametrize("mode", [None, 0, 1, "yes"])
def test_local_signing_requires_an_explicit_boolean(connection, mode):
    with pytest.raises(Rejected, match="writer_kube_signing_mode"):
        connection["make"](local_signing=mode)


def test_failed_local_signing_never_falls_back_to_cli_or_sends_request(connection, monkeypatch):
    s = connection
    with s["make"](local_signing=True) as client:
        before = len(s["requests"])

        def fail(credentials):
            raise RuntimeError("private-signing-detail")

        monkeypatch.setattr(kube, "local_operator_credential", fail)
        with pytest.raises(Rejected, match="writer_kube_request_unavailable_no_raw_credentials_or_response"):
            client.get(next(iter(client.get_paths)))
        assert calls(s) == [] and len(s["requests"]) == before
        assert client.poisoned
        assert "private-signing-detail" not in json.dumps(client.last_request_diagnostic)


@pytest.mark.parametrize("legacy_fragment_checks", [False, True])
@pytest.mark.parametrize("local_signing", [False, True])
def test_fragmented_response_does_not_multiply_expensive_authority_checks(
    connection, monkeypatch, legacy_fragment_checks, local_signing
):
    s = connection
    with s["make"](local_signing=local_signing) as client:
        original = client._current
        checks = []

        def checked():
            original()
            checks.append(True)
            s["now"] += timedelta(seconds=1)
            s["tick"] += 1

        monkeypatch.setattr(client, "_current", checked)

        class Fragments(httpx.SyncByteStream):
            def __iter__(self):
                for _ in range(32):
                    # Reproduce the old full guard per transport fragment.
                    if legacy_fragment_checks:
                        client._current()
                    s["now"] += timedelta(seconds=0.01)
                    s["tick"] += 0.01
                    yield b"x"

        def respond(_client, request, **kwargs):
            return httpx.Response(200, request=request, stream=Fragments())

        monkeypatch.setattr(httpx.Client, "send", respond)
        path = next(iter(client.get_paths))
        if legacy_fragment_checks:
            with pytest.raises(Rejected, match="request_unavailable"):
                client.get(path)
            assert client.poisoned
        else:
            response = client.get(path)
            assert response.content == b"x" * 32
            # Local GET: before preparation, before send, after response.
            # CLI signing retains its own before/after checks as well.
            assert len(checks) == (3 if local_signing else 5)
            assert not client.poisoned
            assert client.last_request_diagnostic["outcome"] == "complete"


@pytest.mark.parametrize(
    "fault",
    ["config", "wall_deadline", "monotonic_deadline", "clock_reversed", "clock_reversed_within_window"],
)
@pytest.mark.parametrize("local_signing", [False, True])
def test_fragment_budget_still_refuses_changed_inputs_and_expired_or_reversed_clocks(
    connection, monkeypatch, fault, local_signing
):
    s = connection
    with s["make"](local_signing=local_signing) as client:
        responses = []

        class Fragments(httpx.SyncByteStream):
            def __iter__(self):
                if fault == "clock_reversed_within_window":
                    s["tick"] += 3
                yield b"first"
                if fault == "config":
                    s["config"].write_text("changed during response")
                elif fault == "wall_deadline":
                    s["now"] += timedelta(seconds=16)
                elif fault == "monotonic_deadline":
                    s["tick"] += 16
                else:
                    s["tick"] -= 1
                yield b"second"

        def respond(_client, request, **kwargs):
            response = httpx.Response(200, request=request, stream=Fragments())
            responses.append(response)
            return response

        monkeypatch.setattr(httpx.Client, "send", respond)
        with pytest.raises(Rejected, match="request_unavailable"):
            client.get(next(iter(client.get_paths)))
        assert client.poisoned and responses[0].is_closed
        assert client.last_request_diagnostic["outcome"] == "failed"
        with pytest.raises(Rejected):
            client.get(next(iter(client.get_paths)))
        assert len(responses) == 1


@pytest.mark.parametrize(
    "fault", ["config", "catalog", "transport", "wall", "tick", "clock_reverse", "signing_mode"]
)
def test_local_read_preparation_drift_refuses_before_http_send(connection, monkeypatch, fault):
    s = connection
    with s["make"](local_signing=True, catalog=s["catalog"]) as client:
        before = len(s["requests"])
        sign = kube.local_operator_credential

        def changed(credentials):
            token = sign(credentials)
            if fault == "config":
                s["config"].write_text("changed during local preparation")
            elif fault == "catalog":
                s["snapshot"]["binding"]["generation"] += 1
            elif fault == "transport":
                client.pool._retries = 1
            elif fault == "wall":
                s["now"] += timedelta(seconds=16)
            elif fault == "tick":
                s["tick"] += 16
            elif fault == "signing_mode":
                client.local_signing = False
            else:
                s["tick"] -= 1
            return token

        monkeypatch.setattr(kube, "local_operator_credential", changed)
        with pytest.raises(Rejected, match="request_unavailable"):
            client.get(next(iter(client.get_paths)))
        assert client.poisoned and len(s["requests"]) == before
        assert client.last_request_diagnostic["category"] == "guard_rejected"
        assert calls(s) == []
        with pytest.raises(Rejected):
            client.get(next(iter(client.get_paths)))
        assert len(s["requests"]) == before


def test_local_gets_keep_fresh_request_brackets_and_post_keeps_token_brackets(connection, monkeypatch):
    s = connection
    with s["make"](local_signing=True) as client:
        original, checks = client._current, []

        def checked():
            original()
            checks.append(True)

        monkeypatch.setattr(client, "_current", checked)
        path = next(iter(client.get_paths))
        assert client.get(path).status_code == 200
        assert len(checks) == 3
        assert client.get(path).status_code == 200
        assert len(checks) == 6
        assert client.post(kube.ACCESS, json=kube.ACCESS_BODY).status_code == 201
        assert len(checks) == 11
        assert client.authentication_calls == 4 and calls(s) == []

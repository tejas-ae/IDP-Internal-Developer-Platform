"""Original operator HTTP client; fixed reads, reviews and journaled holder writes.

Authentication tokens stay in memory. Holder TokenReviews additionally require
the original current catalog action. No generic resource writes or permission
grants are exposed.
"""

import base64
import hashlib
import json
import os
import re
import ssl
import subprocess
import threading
import time
from copy import deepcopy
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlsplit

import httpx
import yaml

from platform_core.delete_guard import validate_snapshot
from platform_core.deletion_inventory import checksum, require
from platform_core.holder_creation import HolderCreationJournal
from platform_core.holder_image_update import HolderImageUpdateJournal
from platform_core.local_manifests import service_name
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_connections import CLUSTER, POD_IDENTITY_ADDON, OriginalAwsReads
from platform_core.writer_installation import RetainedHolderInstallation
from platform_core.writer_mailbox import quiet_http
from platform_core.writer_messages import _json
from platform_core.writer_operator import WriterOperatorCatalog
from platform_core.writer_pod import RunnerHolderPod
from platform_core.writer_release import HolderReleaseGate
from platform_core.writer_startup import HolderStartupBudget
from platform_core.writer_token_signing import local_operator_credential

SELF = "/apis/authentication.k8s.io/v1/selfsubjectreviews"
ACCESS = "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews"
TOKEN = "/apis/authentication.k8s.io/v1/tokenreviews"
AGENT = "/apis/apps/v1/namespaces/kube-system/daemonsets/" + POD_IDENTITY_ADDON
SELF_BODY = {"apiVersion": "authentication.k8s.io/v1", "kind": "SelfSubjectReview"}
ACCESS_BODY = {
    "apiVersion": "authorization.k8s.io/v1",
    "kind": "SelfSubjectAccessReview",
    "spec": {
        "resourceAttributes": {"group": "authentication.k8s.io", "resource": "tokenreviews", "verb": "create"}
    },
}
LIMIT = 1048576


class _ConfigLoader(yaml.SafeLoader):
    pass


def _mapping(loader, node):
    pairs = loader.construct_pairs(node)
    value = dict(pairs)
    require(len(value) == len(pairs), "writer_kube_duplicate_configuration_key")
    return value


_ConfigLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def _original_config(raw, cluster, *, initial_profile=None):
    value = yaml.load(raw, Loader=_ConfigLoader)
    expected = {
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
        "contexts": [{"name": "idp-aws", "context": {"cluster": cluster["arn"], "user": "idp-operator"}}],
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
                            CLUSTER,
                            "--output",
                            "json",
                        ],
                    }
                },
            }
        ],
    }
    allowed = [expected]
    if initial_profile is not None:
        require(isinstance(initial_profile, str) and bool(initial_profile), "writer_kube_initial_profile")
        initial = deepcopy(expected)
        initial.pop("preferences")
        initial["clusters"][0]["name"] = "idp-aws"
        initial["contexts"][0]["context"]["cluster"] = "idp-aws"
        initial["users"][0]["user"]["exec"]["env"] = [{"name": "AWS_PROFILE", "value": initial_profile}]
        allowed.append(initial)
        # The retained account setup also keeps its original alias beside the selected ARN.
        # Both entries must name the same independently observed server and public CA.
        retained_alias = deepcopy(initial)
        retained_alias["clusters"].append(deepcopy(expected["clusters"][0]))
        retained_alias["contexts"][0]["context"]["cluster"] = cluster["arn"]
        allowed.append(retained_alias)
    require(value in allowed, "writer_kube_original_configuration")


class OriginalKubernetesClient(httpx.Client):
    """Real HTTPX responses for original readers; no write-capable generic route.

    Enter once to authenticate. Each request gets fresh operator authentication
    from the pinned CLI and frozen identity, without assuming another role or
    refreshing held writer credentials. Failed clients refuse further requests.
    """

    def __init__(
        self,
        reads,
        aws_executable,
        aws_digest,
        kubeconfig_digest,
        *,
        catalog=None,
        installation=None,
        startup=None,
        release=None,
        creation=None,
        image_update=None,
        retained_review=None,
        local_signing=False,
        seconds=900,
        clock=None,
        monotonic=None,
    ):
        require(
            isinstance(reads, OriginalAwsReads) and type(seconds) is int and 30 <= seconds <= 900,
            "writer_kube_original_reads",
        )
        require(type(local_signing) is bool, "writer_kube_signing_mode")
        self.local_signing = self._original_local_signing = local_signing
        self.reads = reads
        self.identity = reads.identity
        self.installation = self._original_installation = installation
        if installation is not None:
            require(
                isinstance(installation, RetainedHolderInstallation)
                and installation.selection is self.identity.selection,
                "writer_kube_original_installation",
            )
            installation.current()
        self.installation_scope = None if installation is None else installation.scope
        self.aws = _PinnedFile(aws_executable, aws_digest, executable=True)
        self.config = _PinnedFile(self.identity.selection.root / ".local/cloud/kubeconfig", kubeconfig_digest)
        self.clock, self.monotonic = clock or (lambda: datetime.now(UTC)), monotonic or time.monotonic
        self.started, self.tick = self.clock(), self.monotonic()
        self.last_wall, self.last_tick, self.seconds = self.started, self.tick, seconds
        self.authenticated, self.poisoned, self.authentication_calls = False, False, 0
        self.mutex = threading.Lock()
        self._last_request_diagnostic = None
        self.catalog, self.binding = catalog, None
        self.retained_review = self._original_retained_review = retained_review
        self._retained_paths = None
        self.startup = self._original_startup = startup
        self.release = self._original_release = release
        if release is not None:
            require(
                isinstance(release, HolderReleaseGate) and release.startup is startup,
                "writer_kube_original_release_gate",
            )
        self.creation = self._original_creation = creation
        self.creation_scope = None if creation is None else creation.scope
        self.creation_selection_scope = None
        self.creation_mutex = threading.Lock()
        self._pending_create = None
        self._pending_secret_release = None
        self.image_update = self._original_image_update = image_update
        self.image_update_scope = None if image_update is None else image_update.scope
        self._pending_image_update = None
        if catalog is not None:
            require(
                isinstance(catalog, WriterOperatorCatalog)
                and catalog.expected == self.identity.selection.expected
                and catalog.binding is not None,
                "writer_kube_current_original_action",
            )
            self.binding = deepcopy(catalog.binding)
            require(
                self.binding["service_id"] == self.identity.selection.expected["service_id"]
                and self.binding["evidence_mode"] == "aws"
                and self.binding["step"] == "writers_fenced",
                "writer_kube_current_original_action",
            )
            self._catalog()
        if retained_review is not None:
            from platform_core.writer_recovery_driver import _expectations
            from platform_core.writer_stopped_preparation import StoppedPreparationReview

            require(
                type(retained_review) is StoppedPreparationReview
                and catalog is not None
                and all(value is None for value in (creation, startup, release, installation, image_update)),
                "writer_kube_retained_review_components",
            )
            retained_review.current()
            namespace = "idp-run-" + self.identity.selection.expected["service_id"].replace("-", "")
            expected = _expectations(retained_review, retained_review.plan())
            pod = expected["pod"]
            require(
                self.identity.selection.root == retained_review.runtime
                and self.binding == retained_review.binding
                and pod["namespace"] == namespace
                and expected["service_account"]["name"] == "terraform"
                and all(
                    re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?", name)
                    for name in (pod["name"], expected["secret_name"])
                ),
                "writer_kube_retained_review_scope",
            )
            prefix = "/api/v1/namespaces/" + namespace
            self._retained_paths = frozenset(
                (
                    prefix,
                    prefix + "/serviceaccounts/terraform",
                    prefix + "/pods/" + pod["name"],
                    prefix + "/secrets/" + expected["secret_name"],
                    AGENT,
                )
            )
        self._original_retained_paths = self._retained_paths
        if startup is not None:
            require(
                isinstance(startup, HolderStartupBudget)
                and catalog is not None
                and startup.guard == catalog.guard,
                "writer_kube_original_startup",
            )
            startup.match(self.binding, startup.selected)
            self._limit(15)
        if creation is not None:
            require(
                isinstance(creation, HolderCreationJournal)
                and creation.selection is self.identity.selection
                and creation.plan.catalog is catalog
                and creation.fd is not None,
                "writer_kube_original_creation",
            )
            creation._guard()
            if startup is not None:
                plan = creation.active_plan()
                require(
                    startup.preserved_replacement is plan.preserved_replacement,
                    "writer_kube_startup_preserved_replacement_mismatch",
                )
                startup.match(self.binding, plan.selected)
            self.creation_selection_scope = creation.selection_scope()
        if image_update is not None:
            require(
                isinstance(image_update, HolderImageUpdateJournal)
                and image_update.creation is creation
                and creation is not None
                and image_update.revision.original.catalog is catalog
                and startup is None,
                "writer_kube_original_image_update",
            )
            image_update._read()
        caller = reads._call("sts", "get_caller_identity")
        if startup is not None:
            self._limit(15)
        require(
            caller["Account"] == self.identity.context["account_id"]
            and caller["Arn"] == self.identity.context["principal_arn"],
            "writer_kube_actual_operator",
        )
        cluster = reads._call("eks", "describe_cluster", name=CLUSTER)["cluster"]
        if startup is not None:
            self._limit(15)
        require(
            cluster["arn"] == f"arn:aws:eks:us-east-1:{caller['Account']}:cluster/{CLUSTER}"
            and cluster["status"] == "ACTIVE"
            and re.fullmatch(r"https://[A-Za-z0-9.-]+\.eks\.amazonaws\.com", cluster["endpoint"]),
            "writer_kube_existing_cluster",
        )
        _original_config(
            self.config.read(),
            cluster,
            initial_profile=(
                self.identity.context["profile"] if self.identity.selection.preparation == "initial" else None
            ),
        )
        ca = base64.b64decode(cluster["certificateAuthority"]["data"], validate=True).decode("ascii")
        require(len(ca) <= 65536 and "PRIVATE KEY" not in ca, "writer_kube_public_ca")
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.tls.minimum_version = ssl.TLSVersion.TLSv1_2
        self.tls.load_verify_locations(cadata=ca)
        self.transport = httpx.HTTPTransport(
            verify=self.tls,
            retries=0,
            trust_env=False,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
        )
        self.pool = self.transport._pool
        self.ca_hashes = self._ca_hashes()
        super().__init__(
            base_url=cluster["endpoint"],
            transport=self.transport,
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(5, connect=3),
            headers={"Accept": "application/json", "Accept-Encoding": "identity"},
        )
        self.selected_base_url = str(self.base_url)
        self.origin = str(self.base_url.copy_with(path="/", query=None, fragment=None))
        sid = self.identity.selection.expected["service_id"]
        namespace = "idp-run-" + sid.replace("-", "")
        self.get_paths = {
            f"/api/v1/namespaces/{namespace}",
            f"/api/v1/namespaces/{namespace}/serviceaccounts/terraform",
            f"/api/v1/namespaces/{namespace}/pods",
            f"/apis/batch/v1/namespaces/{namespace}/jobs",
            f"/apis/argoproj.io/v1alpha1/namespaces/argocd/applications/{service_name(sid)}",
        }
        self.pod_prefix = f"/api/v1/namespaces/{namespace}/pods/"
        self._current()

    def __repr__(self):
        return f"OriginalKubernetesClient(authenticated={self.authenticated}, private_authentication=True)"

    def _ca_hashes(self):
        return sorted(hashlib.sha256(raw).hexdigest() for raw in self.tls.get_ca_certs(binary_form=True))

    def _catalog(self):
        require(self.catalog is not None and self.binding is not None, "writer_kube_current_original_action")
        validate_snapshot(self.binding, self.catalog.guard(deepcopy(self.binding)))

    def _limit(self, seconds):
        if self.release is not None:
            return self.release.limit(seconds)
        return seconds if self.startup is None else self.startup.limit(seconds)

    def _current(self):
        require(self.local_signing is self._original_local_signing, "writer_kube_signing_mode_changed")
        require(
            getattr(self, "retained_review", None) is getattr(self, "_original_retained_review", None)
            and getattr(self, "_retained_paths", None) is getattr(self, "_original_retained_paths", None)
            and (getattr(self, "retained_review", None) is None or not self.retained_review.closed),
            "writer_kube_retained_review_changed",
        )
        quiet_http()
        self.identity.current()
        self.aws.read()
        self.config.read()
        require(self.creation is self._original_creation, "writer_kube_creation_changed")
        if self.creation is not None:
            require(self.creation.scope == self.creation_scope, "writer_kube_creation_changed")
            require(
                self.creation.selection_scope() == self.creation_selection_scope,
                "writer_kube_creation_selection_changed",
            )
        require(self.image_update is self._original_image_update, "writer_kube_image_update_changed")
        if self.image_update is not None:
            require(self.image_update.scope == self.image_update_scope, "writer_kube_image_update_changed")
            self.image_update._current()
            self.creation._guard()
        require(self.startup is self._original_startup, "writer_kube_startup_changed")
        require(self.release is self._original_release, "writer_kube_release_changed")
        if self.startup is not None:
            self.startup.match(self.binding, self.startup.selected)
            self._limit(15)
        require(self.installation is self._original_installation, "writer_kube_installation_changed")
        if self.installation is not None:
            self.installation.current()
            require(self.installation.scope == self.installation_scope, "writer_kube_installation_changed")
        now, tick = self.clock(), self.monotonic()
        require(
            now >= self.last_wall
            and tick >= self.last_tick
            and (now - self.started).total_seconds() <= self.seconds
            and tick - self.tick <= self.seconds,
            "writer_kube_deadline_or_clock",
        )
        self.last_wall, self.last_tick = now, tick
        require(
            not self.poisoned
            and not self.is_closed
            and str(self.base_url) == self.selected_base_url
            and self._transport is self.transport
            and self.transport._pool is self.pool
            and self.pool._ssl_context is self.tls
            and self.pool._retries == 0
            and self._ca_hashes() == self.ca_hashes
            and not self._mounts
            and self._auth is None
            and not self.follow_redirects
            and self.event_hooks == {"request": [], "response": []}
            and self.tls.verify_mode == ssl.CERT_REQUIRED
            and self.tls.check_hostname
            and self.tls.minimum_version >= ssl.TLSVersion.TLSv1_2
            and self.tls.keylog_filename is None,
            "writer_kube_frozen_client",
        )
        if self.catalog is not None:
            self._catalog()

    def _cli_credential(self, frozen):
        env = {
            "PATH": "/usr/bin:/bin",
            "AWS_ACCESS_KEY_ID": frozen.access_key,
            "AWS_SECRET_ACCESS_KEY": frozen.secret_key,
            "AWS_CONFIG_FILE": os.devnull,
            "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
            "AWS_EC2_METADATA_DISABLED": "true",
            "AWS_REGION": "us-east-1",
            "AWS_DEFAULT_REGION": "us-east-1",
            "AWS_STS_REGIONAL_ENDPOINTS": "regional",
            "AWS_ENDPOINT_URL_STS": "https://sts.us-east-1.amazonaws.com",
            "AWS_MAX_ATTEMPTS": "1",
            "AWS_RETRY_MODE": "standard",
            "AWS_CLI_AUTO_PROMPT": "off",
            "AWS_PAGER": "",
            "KUBERNETES_EXEC_INFO": '{"apiVersion":"client.authentication.k8s.io/v1","kind":"ExecCredential","spec":{"interactive":false}}',
        }
        result = subprocess.run(
            [
                str(self.aws.path),
                "--region",
                "us-east-1",
                "eks",
                "get-token",
                "--cluster-name",
                CLUSTER,
                "--output",
                "json",
                "--no-cli-pager",
                "--no-cli-auto-prompt",
            ],
            input=b"",
            env=env,
            capture_output=True,
            timeout=self._limit(10),
            close_fds=True,
        )
        require(
            result.returncode == 0 and len(result.stdout) <= 32768 and len(result.stderr) <= 65536,
            "writer_kube_operator_token_unavailable",
        )
        return _json(result.stdout)

    def _token(self):
        self._current()
        token = self._operator_credential()
        self._current()
        return token

    def _operator_credential(self):
        """Construct private bytes inside the caller's authority brackets."""
        frozen = self.identity._credentials.get_frozen_credentials()
        self.authentication_calls += 1
        self._limit(10)
        value = local_operator_credential(frozen) if self.local_signing else self._cli_credential(frozen)
        self._limit(10)
        require(
            value.get("kind") == "ExecCredential"
            and value.get("apiVersion") == "client.authentication.k8s.io/v1",
            "writer_kube_exec_credential",
        )
        token = value["status"]["token"]
        expires = datetime.fromisoformat(value["status"]["expirationTimestamp"].replace("Z", "+00:00"))
        require(
            isinstance(token, str)
            and re.fullmatch(r"k8s-aws-v1\.[A-Za-z0-9_-]{40,16384}", token)
            and 30 < (expires - self.clock()).total_seconds() <= 900,
            "writer_kube_token_shape_or_expiry",
        )
        raw = base64.urlsafe_b64decode(token[11:] + "=" * (-len(token[11:]) % 4)).decode("ascii")
        url = urlsplit(raw)
        pairs = parse_qsl(url.query, keep_blank_values=True, max_num_fields=16)
        query = dict(pairs)
        require(
            len(query) == len(pairs)
            and set(query)
            == {
                "Action",
                "Version",
                "X-Amz-Algorithm",
                "X-Amz-Credential",
                "X-Amz-Date",
                "X-Amz-Expires",
                "X-Amz-SignedHeaders",
                "X-Amz-Signature",
            }
            and url.scheme == "https"
            and url.netloc == "sts.us-east-1.amazonaws.com"
            and url.path == "/"
            and not url.fragment
            and query["Action"] == "GetCallerIdentity"
            and query["Version"] == "2011-06-15"
            and query["X-Amz-Algorithm"] == "AWS4-HMAC-SHA256"
            and query["X-Amz-Expires"] == "60"
            and query["X-Amz-SignedHeaders"] == "host;x-k8s-aws-id"
            and re.fullmatch(r"[a-f0-9]{64}", query["X-Amz-Signature"])
            and query["X-Amz-Credential"]
            == frozen.access_key + "/" + query["X-Amz-Date"][:8] + "/us-east-1/sts/aws4_request",
            "writer_kube_operator_token_scope",
        )
        signed = datetime.strptime(query["X-Amz-Date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        require(-5 <= (self.clock() - signed).total_seconds() <= 15, "writer_kube_operator_token_time")
        return token

    def _route(self, request):
        require(
            str(request.url.copy_with(path="/", query=None, fragment=None)) == self.origin
            and not request.url.query
            and not request.url.fragment
            and set(request.extensions) <= {"timeout"}
            and "authorization" not in request.headers
            and "cookie" not in request.headers
            and request.headers.get("host") == self.base_url.netloc.decode("ascii")
            and request.headers.get("accept-encoding") == "identity"
            and not any(k.lower().startswith("impersonate-") for k in request.headers),
            "writer_kube_fixed_origin",
        )
        path = request.url.path
        if getattr(self, "_retained_paths", None) is not None:
            if request.method == "GET":
                require(
                    self.authenticated and path in self._retained_paths,
                    "writer_kube_retained_fixed_read",
                )
                return
            require(
                request.method == "POST" and path in {SELF, ACCESS},
                "writer_kube_retained_fixed_read",
            )
        if request.method == "GET":
            pod = path.removeprefix(self.pod_prefix)
            require(
                self.authenticated
                and (
                    path in self.get_paths
                    or self.creation is not None
                    and path == self._creation_path("secret")
                    or self.installation is not None
                    and path in self.installation.paths().values()
                    or path.startswith(self.pod_prefix)
                    and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}[a-z0-9]|[a-z0-9]", pod)
                ),
                "writer_kube_fixed_service_read",
            )
        elif request.method == "PATCH":
            require(
                self.authenticated
                and self.image_update is not None
                and len(request.content) <= 65536
                and request.headers.get("content-type") == "application/json-patch+json",
                "writer_kube_scoped_image_update_required",
            )
            proposed = {
                "method": "PATCH",
                "path": path,
                "content_type": request.headers["content-type"],
                "body": _json(request.content),
            }
            require(
                self._pending_image_update == checksum(proposed) and proposed == self.image_update.request,
                "writer_kube_image_update_dispatch_required",
            )
            self.image_update.claim_send(proposed)
        else:
            require(request.method == "POST" and len(request.content) <= 65536, "writer_kube_reviews_only")
            value = _json(request.content)
            if path == SELF:
                require(not self.authenticated and value == SELF_BODY, "writer_kube_identity_review")
            elif path == ACCESS:
                require(
                    self.authenticated
                    and (
                        value == ACCESS_BODY
                        or self.installation is not None
                        and value in self.installation.access_reviews().values()
                    ),
                    "writer_kube_access_review",
                )
            elif self.creation is not None and path in {
                self._creation_path("pod", collection=True),
                self._creation_path("secret", collection=True),
            }:
                kind = "pod" if path == self._creation_path("pod", collection=True) else "secret"
                require(
                    self.authenticated and self._pending_create == (kind, checksum(value)),
                    "writer_kube_creation_dispatch_required",
                )
                if self._pending_secret_release is None:
                    self.creation.claim_send(kind, value)
                else:
                    from platform_core.writer_secret_release import PreparedSecretRelease

                    require(
                        kind == "secret" and type(self._pending_secret_release) is PreparedSecretRelease,
                        "writer_kube_original_prepared_release",
                    )
                    self._pending_secret_release._authorize(self, value)
            else:
                self._catalog()
                require(
                    self.authenticated
                    and path == TOKEN
                    and set(value) == {"apiVersion", "kind", "spec"}
                    and value["apiVersion"] == "authentication.k8s.io/v1"
                    and value["kind"] == "TokenReview"
                    and set(value["spec"]) == {"token", "audiences"}
                    and value["spec"]["audiences"] == ["urn:idp:writer-holder:" + checksum(self.binding)]
                    and isinstance(value["spec"]["token"], str)
                    and 0 < len(value["spec"]["token"]) <= 32768,
                    "writer_kube_original_holder_review",
                )

    @property
    def last_request_diagnostic(self):
        """Last request only: fixed stage labels and relative times, never payloads.

        This observation grants no retry or deadline extension. Copy it before
        closing the client if a private operator record needs the failure stage.
        """
        return deepcopy(self._last_request_diagnostic)

    def send(
        self,
        request,
        *,
        stream=False,
        auth=httpx.USE_CLIENT_DEFAULT,
        follow_redirects=httpx.USE_CLIENT_DEFAULT,
    ):
        require(self.mutex.acquire(blocking=False), "writer_kube_busy")
        response = None
        already_poisoned = self.poisoned
        observed_at = time.perf_counter()
        stage = "validation"
        checkpoints = []

        def mark(next_stage):
            nonlocal stage
            checkpoints.append({"stage": stage, "elapsed_seconds": time.perf_counter() - observed_at})
            stage = next_stage

        try:
            self._current()
            require(
                not stream
                and auth is httpx.USE_CLIENT_DEFAULT
                and follow_redirects in (False, httpx.USE_CLIENT_DEFAULT),
                "writer_kube_no_stream_auth_or_redirect_override",
            )
            self._route(request)
            image_update = self.image_update if request.method == "PATCH" else None
            started, tick = self.clock(), self.monotonic()
            last_wall, last_tick = started, tick

            def budget(*, current=False):
                nonlocal last_wall, last_tick
                # Validate authority at request boundaries, not once per TLS
                # fragment. Fragmentation must not multiply catalog/file reads.
                if current:
                    self._current()
                wall, observed_tick = self.clock(), self.monotonic()
                require(
                    wall >= last_wall
                    and observed_tick >= last_tick
                    and 0 <= (wall - started).total_seconds() <= 15
                    and 0 <= observed_tick - tick <= 15,
                    "writer_kube_request_deadline",
                )
                last_wall, last_tick = wall, observed_tick
                if self.startup is not None:
                    self._limit(15)

            mark("operator_token")
            # GET preparation and local signing have no external effects. The
            # initial check and pre-send budget bracket that work together;
            # CLI signing and every non-GET route retain the token brackets.
            token = (
                self._operator_credential()
                if request.method == "GET" and self.local_signing
                else self._token()
            )
            request.headers["Authorization"] = "Bearer " + token
            mark("request_budget")
            budget(current=True)
            remaining = min(15 - (self.clock() - started).total_seconds(), 15 - (self.monotonic() - tick))
            if self.startup is not None:
                remaining = self._limit(remaining)
            require(remaining > 0, "writer_kube_request_deadline")
            request.extensions["timeout"] = {
                "connect": min(3, remaining),
                "read": min(5, remaining),
                "write": min(5, remaining),
                "pool": min(1, remaining),
            }
            if self._pending_secret_release is not None and request.method == "POST":
                self._pending_secret_release._check_send_budget()
            mark("http_headers")
            response = super().send(request, stream=True, follow_redirects=False)
            mark("response_body")
            require(
                response.headers.get("content-encoding", "identity") == "identity",
                "writer_kube_uncompressed_response",
            )
            if response.is_stream_consumed:
                raw = response.content
            elif image_update is not None:
                body = bytearray()
                try:
                    for block in response.iter_raw():
                        body.extend(block)
                        require(len(body) <= LIMIT, "writer_kube_response_limit")
                        # Bound reads without consulting mutable catalog state
                        # before the returned bytes have durable local custody.
                        require(
                            0 <= (self.clock() - started).total_seconds() <= 15
                            and 0 <= self.monotonic() - tick <= 15,
                            "writer_kube_request_deadline",
                        )
                    raw = bytes(body)
                except Exception:
                    image_update.record_response(response.status_code, bytes(body[:LIMIT]), complete=False)
                    raise
            else:
                body = bytearray()
                for block in response.iter_raw():
                    budget()
                    body.extend(block)
                    require(len(body) <= LIMIT, "writer_kube_response_limit")
                raw = bytes(body)
            require(len(raw) <= LIMIT, "writer_kube_response_limit")
            response._content = raw
            response.close()
            self.cookies.clear()
            if image_update is not None:
                image_update.record_response(response.status_code, raw)
            mark("final_budget")
            budget(current=True)
            mark("complete")
            self._last_request_diagnostic = {
                "outcome": "complete",
                "stage": stage,
                "checkpoints": checkpoints,
            }
            return response
        except Exception as exc:
            # Never stringify the exception: subprocess/HTTP failures may contain
            # bearer headers, private endpoints, output or request bodies.
            category = (
                "token_timeout"
                if isinstance(exc, subprocess.TimeoutExpired)
                else "http_timeout"
                if isinstance(exc, httpx.TimeoutException)
                else "transport_error"
                if isinstance(exc, httpx.TransportError)
                else "guard_rejected"
                if isinstance(exc, Rejected)
                else "unexpected_error"
            )
            mark(stage)
            if not already_poisoned:
                self._last_request_diagnostic = {
                    "outcome": "failed",
                    "stage": stage,
                    "category": category,
                    "checkpoints": checkpoints,
                }
            self.poisoned = True
            if self._original_startup is not None:
                self._original_startup.fail()
            raise Rejected("writer_kube_request_unavailable_no_raw_credentials_or_response") from None
        finally:
            if response is not None:
                response.close()
            self.mutex.release()

    def __enter__(self):
        super().__enter__()
        try:
            response = self.post(SELF, json=SELF_BODY, follow_redirects=False)
            value = _json(response.content)
            user = value.get("status", {}).get("userInfo", {})
            require(
                response.status_code == 201
                and value.get("apiVersion") == "authentication.k8s.io/v1"
                and value.get("kind") == "SelfSubjectReview"
                and user.get("username") == self.identity.context["principal_arn"]
                and "system:authenticated" in user.get("groups", [])
                and "system:unauthenticated" not in user.get("groups", []),
                "writer_kube_actual_authenticated_operator",
            )
            self._current()
            self.authenticated = True
            return self
        except Exception:
            self.poisoned = True
            if self._original_startup is not None:
                self._original_startup.fail()
            self.close()
            raise Rejected("writer_kube_original_operator_authentication_unavailable") from None

    def token_review_access(self):
        return self._access_review(ACCESS_BODY)

    def _creation_path(self, kind, *, collection=False):
        plan = self.creation.plan
        path = f"/api/v1/namespaces/{plan.namespace}/" + {"pod": "pods", "secret": "secrets"}[kind]
        return path if collection else path + "/" + (plan.name if kind == "pod" else plan.secret_name)

    def _absent_creation(self, kind):
        response = self.get(self._creation_path(kind), follow_redirects=False)
        value = _json(response.content)
        require(
            response.status_code == 404
            and value.get("apiVersion") == "v1"
            and value.get("kind") == "Status"
            and value.get("reason") == "NotFound"
            and value.get("code") == 404,
            "writer_kube_creation_name_not_proven_absent",
        )

    def _pending_holder(self):
        plan = self.creation.active_plan()
        require(plan.selected is not None, "writer_kube_creation_selection_required")
        observed = []
        for path in (
            f"/api/v1/namespaces/{plan.namespace}",
            f"/api/v1/namespaces/{plan.namespace}/serviceaccounts/terraform",
            self._creation_path("pod"),
        ):
            response = self.get(path, follow_redirects=False)
            require(response.status_code == 200, "writer_kube_creation_pending_read_unavailable")
            observed.append(_json(response.content))
        namespace, account, pod = observed
        # Reuse the complete Pending/never-started validator without changing the
        # original selection. Scheduler/defaulted bytes retain their reviewed pin.
        check = RunnerHolderPod(plan.catalog, plan.image, preserved_replacement=plan.preserved_replacement)
        selected = check.select(
            namespace,
            account,
            pod,
            plan.selected["context"]["issuer"],
            reviewed_pod_pin=plan.selected["pod"],
        )
        require(selected == plan.selected, "writer_kube_creation_identity_changed")

    def create_holder(self, kind, body):
        """One exact journaled create; no generic write, resend or remote cleanup."""
        require(self.creation_mutex.acquire(blocking=False), "writer_kube_creation_busy")
        try:
            require(self.creation is not None and kind in {"pod", "secret"}, "writer_kube_original_creation")
            self._current()
            record = self.creation._read()
            slot = record["slots"][kind]
            require(
                slot is not None and not slot["dispatched"] and slot["body_sha256"] == checksum(body),
                "writer_kube_creation_prepared_body_required",
            )
            if kind == "secret":
                require(
                    self.startup is not None and self.startup.state == "prepared",
                    "writer_kube_creation_startup_required",
                )
                self.startup.match(self.binding, self.creation.active_plan().selected)
                self._pending_holder()
            else:
                require(self.creation.plan.selected is None, "writer_kube_creation_pod_already_selected")
            self._absent_creation(kind)
            if kind == "secret":
                if self.release is None:
                    self.startup.start()
                else:
                    self.release.start()
            self.creation.dispatch(kind, body)
            self._pending_create = kind, checksum(body)
            response = self.post(
                self._creation_path(kind, collection=True), json=body, follow_redirects=False
            )
            require(response.status_code == 201, "writer_kube_creation_unacknowledged")
            self.creation.acknowledge(kind, body, _json(response.content))
            self._current()
            return response
        except BaseException:
            self.poisoned = True
            if self._original_startup is not None:
                self._original_startup.fail()
            raise
        finally:
            self._pending_create = None
            self.creation_mutex.release()

    def release_prepared_holder(self, handoff):
        """Send the exact Secret once through its reserved in-memory handoff."""
        from platform_core.writer_secret_release import PreparedSecretRelease

        require(type(handoff) is PreparedSecretRelease, "writer_kube_original_prepared_release")
        require(self.creation_mutex.acquire(blocking=False), "writer_kube_creation_busy")
        try:
            self._current()
            handoff._before_send(self)
            self._pending_holder()
            self._absent_creation("secret")
            self.release.start()
            handoff._start_send(self)
            body = deepcopy(handoff._body)
            self._pending_create = "secret", checksum(body)
            self._pending_secret_release = handoff
            response = self.post(
                self._creation_path("secret", collection=True), json=body, follow_redirects=False
            )
            require(response.status_code == 201, "writer_kube_creation_unacknowledged")
            handoff._acknowledge(body, _json(response.content))
            handoff._complete()
            self._current()
            return response
        except BaseException:
            self.poisoned = True
            handoff._fail()
            if self._original_startup is not None:
                self._original_startup.fail()
            raise
        finally:
            self._pending_create = self._pending_secret_release = None
            self.creation_mutex.release()

    def _image_update_observations(self):
        plan = self.image_update.revision.original
        observed = []
        for path in (
            f"/api/v1/namespaces/{plan.namespace}",
            f"/api/v1/namespaces/{plan.namespace}/serviceaccounts/terraform",
            self._creation_path("pod"),
        ):
            response = self.get(path, follow_redirects=False)
            require(response.status_code == 200, "writer_kube_image_update_read_unavailable")
            observed.append(_json(response.content))
        self._absent_creation("secret")
        return dict(
            namespace=observed[0],
            service_account=observed[1],
            pod=observed[2],
            issuer=plan.selected["context"]["issuer"],
            secret=None,
        )

    def update_holder_image(self):
        """One recorded image-only PATCH, followed by independent fixed reads.

        A true delivery result permits no Secret installation or holder startup.
        The caller must have separately reviewed publication and live authority.
        """
        require(self.creation_mutex.acquire(blocking=False), "writer_kube_creation_busy")
        try:
            require(self.image_update is not None, "writer_kube_original_image_update")
            self._current()
            update = self.image_update
            update.revision.check_before_send(**self._image_update_observations())
            proposed = update.revision.request()
            update.dispatch(proposed)
            self._pending_image_update = checksum(proposed)
            self.patch(
                proposed["path"],
                content=json.dumps(proposed["body"]).encode(),
                headers={"Content-Type": proposed["content_type"]},
                follow_redirects=False,
            )
            require(
                update._acknowledged(update._read()["returned"]), "writer_kube_image_update_unacknowledged"
            )
            observed = update.observe_updated(**self._image_update_observations())
            require(observed["update_delivery_verified"], "writer_kube_image_update_unverified")
            self._current()
            return observed
        except BaseException:
            self.poisoned = True
            raise
        finally:
            self._pending_image_update = None
            self.creation_mutex.release()

    def installation_access_review(self, key):
        require(
            self.installation is not None and key in self.installation.access_reviews(),
            "writer_kube_fixed_installation_review",
        )
        return self._access_review(self.installation.access_reviews()[key])

    def _access_review(self, body):
        try:
            response = self.post(ACCESS, json=body, follow_redirects=False)
            value = _json(response.content)
            require(
                response.status_code == 201
                and value.get("apiVersion") == "authorization.k8s.io/v1"
                and value.get("kind") == "SelfSubjectAccessReview"
                and value.get("spec") == body["spec"]
                and not value.get("status", {}).get("evaluationError"),
                "writer_kube_access_review_unavailable",
            )
            status = value["status"]
            require(
                type(status.get("allowed")) is bool
                and type(status.get("denied", False)) is bool
                and not (status["allowed"] and status.get("denied", False)),
                "writer_kube_access_review_status",
            )
            return status["allowed"]
        except Exception:
            self.poisoned = True
            if self._original_startup is not None:
                self._original_startup.fail()
            raise Rejected("writer_kube_access_review_unavailable_no_raw_response") from None

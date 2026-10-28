"""Attach one reviewed EKS holder to the existing binary TLS transport.

Trusted operator code supplies the original reader and reviewed file digests.
This creates no Pod, permission, endpoint, credential or replacement controller.
"""

import base64
import hashlib
import json
import os
import re
import select
import ssl
import stat
import subprocess
import threading
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_context import PodHoldingReader
from platform_core.writer_startup import HolderStartupBudget
from platform_core.writer_stdio import StdioSocket
from platform_core.writer_tokens import PROJECTED_TOKEN

HOLDER_DIRECTORY = "/var/run/secrets/idp-writer-holder"
CONFIG_DIRECTORY = "/var/run/secrets/idp-writer-config"
HOLDER_COMMAND = ["/opt/idp/.venv/bin/python", "/opt/idp/scripts/writer_holder.py"]
HOLDER_ARGS = [
    "--profile",
    CONFIG_DIRECTORY + "/profile.json",
    "--ca",
    CONFIG_DIRECTORY + "/ca.pem",
    "--stdio",
]
STDERR_LIMIT = 65536


class PodStdioHoldingReader(PodHoldingReader):
    """Add the main-process/stream contract to the unchanged Pod identity checks."""

    def _running(self, pod):
        process = super()._running(pod)
        spec = pod["spec"]
        container = spec["containers"][0]
        require(
            container.get("name") == "holder"
            and container.get("command") == HOLDER_COMMAND
            and container.get("args") == HOLDER_ARGS
            and container.get("stdin") is True
            and container.get("stdinOnce") is True
            and container.get("tty", False) is False
            and not container.get("lifecycle")
            and not container.get("envFrom")
            and all(not v.get("valueFrom") for v in container.get("env", [])),
            "holder_attach_main_process",
        )
        # The application purpose token is separate from the EKS Pod Identity token.
        audience = "urn:idp:writer-holder:" + checksum(self.binding)
        volumes = spec.get("volumes", [])
        require(isinstance(volumes, list), "holder_attach_volumes")
        token_volumes = [v for v in volumes if isinstance(v, dict) and v.get("name") == "holder-purpose"]
        require(
            len(token_volumes) == 1
            and token_volumes[0]
            == {
                "name": "holder-purpose",
                "projected": {
                    "defaultMode": 0o440,
                    "sources": [
                        {
                            "serviceAccountToken": {
                                "audience": audience,
                                "expirationSeconds": 600,
                                "path": "token",
                            }
                        }
                    ],
                },
            },
            "holder_attach_purpose_projection",
        )
        mounts = container.get("volumeMounts", [])

        def shadows(mount, target):
            path = mount.get("mountPath")
            require(
                isinstance(path, str)
                and path.startswith("/")
                and ".." not in path.split("/")
                and "//" not in path,
                "holder_attach_mount_path",
            )
            path = path.rstrip("/")
            return target == path or target.startswith(path + "/")

        require(
            isinstance(mounts, list)
            and all(isinstance(v, dict) for v in mounts)
            and [v for v in mounts if v.get("name") == "holder-purpose"]
            == [
                {
                    "name": "holder-purpose",
                    "mountPath": HOLDER_DIRECTORY,
                    "readOnly": True,
                }
            ]
            and all(v.get("name") == "holder-purpose" or not shadows(v, str(PROJECTED_TOKEN)) for v in mounts)
            and [v for v in mounts if v.get("name") == "holder-config"]
            == [
                {
                    "name": "holder-config",
                    "mountPath": CONFIG_DIRECTORY + "/" + name,
                    "subPath": name,
                    "readOnly": True,
                }
                for name in ("profile.json", "ca.pem")
            ]
            and all(
                v.get("name") == "holder-config"
                or not any(shadows(v, CONFIG_DIRECTORY + "/" + name) for name in ("profile.json", "ca.pem"))
                for v in mounts
            )
            and all(not v.get("hostPath") for v in volumes),
            "holder_attach_purpose_mount",
        )
        return process


class _PinnedFile:
    """A reviewed local file; hashes are supplied by trusted code, never discovered here."""

    def __init__(self, path, digest, *, executable=False):
        require(
            isinstance(path, Path)
            and path.is_absolute()
            and path.resolve() == path
            and isinstance(digest, str)
            and re.fullmatch(r"[a-f0-9]{64}", digest),
            "holder_attach_reviewed_file",
        )
        self.path, self.digest, self.executable = path, digest, executable
        self.identity = None
        self.read()

    def read(self):
        descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(descriptor, "rb") as handle:
            before = os.fstat(handle.fileno())
            mode = stat.S_IMODE(before.st_mode)
            require(
                stat.S_ISREG(before.st_mode)
                and before.st_uid in {0, os.getuid()}
                and before.st_nlink == 1
                and (not mode & 0o022 and bool(mode & 0o111) if self.executable else mode == 0o600)
                and 0 < before.st_size <= (128 * 1024 * 1024 if self.executable else 65536),
                "holder_attach_file_permissions",
            )
            digest, raw = hashlib.sha256(), bytearray()
            while block := handle.read(65536):
                digest.update(block)
                if not self.executable:
                    raw.extend(block)
                require(handle.tell() <= before.st_size, "holder_attach_file_changed")
            after = os.fstat(handle.fileno())
        attrs = (
            "st_dev",
            "st_ino",
            "st_mode",
            "st_uid",
            "st_gid",
            "st_nlink",
            "st_size",
            "st_mtime_ns",
            "st_ctime_ns",
        )
        identity = tuple(getattr(before, k) for k in attrs)
        require(
            identity == tuple(getattr(after, k) for k in attrs)
            and (self.identity is None or identity == self.identity)
            and digest.hexdigest() == self.digest,
            "holder_attach_file_changed",
        )
        self.identity = identity
        return bytes(raw)


def _unique(items):
    value = dict(items)
    require(len(value) == len(items), "holder_attach_duplicate_configuration_key")
    return value


class KubectlHolderAttachment:
    """One owned kubectl child and stream, after fresh original Pod admission.

    The caller retains all original controllers/journals and wraps connection in
    OperatorHolderConnection. File pins select reviewed bytes; no uploaded config
    can create this trusted object. A failed/expired child is never reattached.
    """

    def __init__(
        self,
        reader,
        *,
        kubectl,
        kubectl_sha256,
        aws,
        aws_sha256,
        kubeconfig,
        kubeconfig_sha256,
        seconds=900,
        startup=None,
    ):
        require(isinstance(reader, PodStdioHoldingReader), "holder_attach_original_reader")
        require(type(seconds) is int and 1 <= seconds <= 1800, "holder_attach_lifetime")
        self.reader, self.scope, self.seconds = reader, reader.scope, seconds
        self.startup = self._original_startup = startup
        if startup is not None:
            require(
                isinstance(startup, HolderStartupBudget)
                and startup.guard == reader.guard
                and getattr(reader.client, "startup", None) is startup,
                "holder_attach_original_startup",
            )
            startup.match(reader.binding, reader.selected)
        self.kubectl = _PinnedFile(kubectl, kubectl_sha256, executable=True)
        self.aws = _PinnedFile(aws, aws_sha256, executable=True)
        self.kubeconfig = _PinnedFile(kubeconfig, kubeconfig_sha256)
        self._configuration()
        self.used = self.expired = False
        self.child = self.stream = self.timer = self.startup_timer = self.stderr_thread = None
        self.stderr_bytes, self.stderr_error = 0, False
        self.stop = threading.Event()
        self.connection = None

    def _configuration(self):
        value = json.loads(self.kubeconfig.read(), object_pairs_hook=_unique)
        require(isinstance(value, dict), "holder_attach_configuration")
        try:
            ca = value["clusters"][0]["cluster"]["certificate-authority-data"]
            pem = base64.b64decode(ca, validate=True).decode("ascii")
            ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=pem)
        except KeyError, IndexError, TypeError, ValueError, ssl.SSLError:
            raise Rejected("holder_attach_cluster_ca") from None
        expected = {
            "apiVersion": "v1",
            "kind": "Config",
            "preferences": {},
            "current-context": "idp-aws",
            "clusters": [
                {
                    "name": "idp-development",
                    "cluster": {
                        "server": str(self.reader.client.base_url).rstrip("/"),
                        "certificate-authority-data": ca,
                    },
                }
            ],
            "contexts": [
                {"name": "idp-aws", "context": {"cluster": "idp-development", "user": "idp-operator"}}
            ],
            "users": [
                {
                    "name": "idp-operator",
                    "user": {
                        "exec": {
                            "apiVersion": "client.authentication.k8s.io/v1beta1",
                            "command": str(self.aws.path),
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
                            "interactiveMode": "Never",
                            "provideClusterInfo": False,
                        }
                    },
                }
            ],
        }
        require(
            value == expected and value["users"][0]["user"]["exec"]["provideClusterInfo"] is False,
            "holder_attach_configuration",
        )

    def _current(self):
        require(self.startup is self._original_startup, "holder_attach_startup_changed")
        if self.startup is not None:
            self.startup.match(self.reader.binding, self.reader.selected)
            self.startup.limit(60)
        require(self.reader.scope == self.scope, "holder_attach_reader_changed")
        self.reader._current()
        self.kubectl.read()
        self.aws.read()
        self._configuration()
        if self.startup is not None:
            self.startup.limit(60)

    def _command(self):
        c = self.reader.selected["context"]
        return [
            str(self.kubectl.path),
            "--kubeconfig",
            str(self.kubeconfig.path),
            "--context",
            "idp-aws",
            "--namespace",
            c["namespace"],
            "--request-timeout=" + str(self.seconds) + "s",
            "attach",
            c["pod_name"],
            "--container=holder",
            "--stdin=true",
            "--tty=false",
            "--quiet=true",
            "--pod-running-timeout=1s",
        ]

    def _environment(self):
        allowed = {
            "HOME",
            "AWS_PROFILE",
            "AWS_CONFIG_FILE",
            "AWS_SHARED_CREDENTIALS_FILE",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_SESSION_TOKEN",
        }
        env = {k: v for k, v in os.environ.items() if k in allowed}
        env.update(
            PATH=str(self.aws.path.parent) + ":/usr/bin:/bin",
            KUBECTL_KUBERC="false",
            AWS_MAX_ATTEMPTS="1",
            AWS_RETRY_MODE="standard",
            AWS_PAGER="",
            AWS_CLI_AUTO_PROMPT="off",
        )
        return env

    def _stderr(self):
        try:
            descriptor = self.child.stderr.fileno()
            while not self.stop.is_set():
                ready, _, _ = select.select([descriptor], [], [], 0.1)
                if not ready:
                    continue
                block = os.read(descriptor, 4096)
                if not block:
                    return
                self.stderr_bytes += len(block)
                if self.stderr_bytes > STDERR_LIMIT:
                    self.stderr_error = True
                    self._terminate()
                    return
        except Exception:
            if not self.stop.is_set():
                self.stderr_error = True
                self._terminate()

    def _terminate(self):
        if self.child is not None:
            try:
                self.child.terminate()
            except ProcessLookupError:
                pass

    def _expire(self):
        self.expired = True
        self._terminate()

    def _startup_expire(self):
        if self._original_startup.expire():
            self._expire()

    def __enter__(self):
        require(not self.used, "holder_attach_already_used")
        self.used = True
        try:
            if self.startup is not None:
                self.startup.remaining()
            self._current()
            self.reader.collect()
            self._current()
            self.child = subprocess.Popen(
                self._command(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=self._environment(),
                bufsize=0,
                close_fds=True,
                start_new_session=True,
            )
            if self.startup is not None:
                self.startup_timer = threading.Timer(self.startup.remaining(), self._startup_expire)
                self.startup_timer.daemon = True
                self.startup_timer.start()
            self.timer = threading.Timer(self.seconds, self._expire)
            self.timer.daemon = True
            self.timer.start()
            self.stderr_thread = threading.Thread(target=self._stderr, daemon=True)
            self.stderr_thread.start()
            # Attach has no UID precondition. Re-read before sending even the startup marker.
            self.reader.collect()
            self._current()
            require(
                self.child.poll() is None and not self.expired and not self.stderr_error,
                "holder_attach_child_unavailable",
            )
            self.stream = StdioSocket(
                self.child.stdout.fileno(),
                self.child.stdin.fileno(),
                side="operator",
                seconds=self.seconds,
                startup=self.startup,
            )
            self.stream.__enter__()
            self._current()
            require(not self.expired, "holder_attach_startup_expired")
            self.connection = self.stream.connection
            return self
        except BaseException:
            if self._original_startup is not None:
                self._original_startup.fail()
            self.close()
            raise

    def close(self):
        errors = []
        for timer in (self.startup_timer, self.timer):
            try:
                if timer is not None:
                    timer.cancel()
                    if timer.ident is not None:
                        timer.join(1)
                        require(not timer.is_alive(), "holder_attach_timer_unresolved")
            except BaseException as error:
                errors.append(error)
        try:
            if self.stream is not None:
                self.stream.close()
        except BaseException as error:
            errors.append(error)
        # A failure above must not skip reaping this owned child or closing pipes.
        try:
            if self.child is not None:
                self._terminate()
                try:
                    self.child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.child.kill()
                    self.child.wait(timeout=1)
        except BaseException as error:
            errors.append(error)
        self.stop.set()
        try:
            if self.stderr_thread is not None and self.stderr_thread.ident is not None:
                self.stderr_thread.join(1)
                require(not self.stderr_thread.is_alive(), "holder_attach_stderr_unresolved")
        except BaseException as error:
            errors.append(error)
        if self.child is not None:
            for handle in (self.child.stdin, self.child.stdout, self.child.stderr):
                try:
                    handle.close()
                except BaseException as error:
                    errors.append(error)
        for error in errors:
            if not isinstance(error, Exception):
                raise error
        require(not errors, "holder_attach_cleanup_unresolved_no_retry")

    def __exit__(self, error_type, error, traceback):
        try:
            if error_type is None:
                self.stream.__exit__(None, None, None)
                self.child.stdin.close()
                require(
                    self.child.wait(timeout=2) == 0 and not self.expired and not self.stderr_error,
                    "holder_attach_unresolved_no_retry",
                )
                self.stderr_thread.join(1)
                require(
                    not self.stderr_thread.is_alive() and not self.stderr_error,
                    "holder_attach_stderr_unresolved",
                )
                # A successful holder may now have exited; do not require its Pod to be Running.
                self._current()
        finally:
            self.close()

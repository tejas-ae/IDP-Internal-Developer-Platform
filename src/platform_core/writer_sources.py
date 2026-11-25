"""Connect original resource collectors to one frozen operator CLI identity.

Selection makes only scoped reads. Policy writes additionally require the same
open operator and its existing dispatched child record; there is no apply CLI.
"""

import json
import os
import re
import subprocess
from copy import deepcopy
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import POLICY_NAME as PUBLISHER_POLICY
from platform_core.publication_fence import AwsFenceApi, policies, target
from platform_core.runner_association import CLUSTER, RunnerAssociationReader
from platform_core.runner_fence import POLICY_NAME as RUNNER_POLICY
from platform_core.runner_fence import AwsRunnerFenceApi, runner_policy, runner_target
from platform_core.state_reservation import MAX_OBJECT_BYTES, _object
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_bootstrap import OriginalWriterOperator, WriterBootstrapSources
from platform_core.writer_connections import RetainedAwsIdentity
from platform_core.writer_operator import WriterOperatorCatalog
from platform_core.writer_readers import RunnerIdentityStateReader

ENDPOINTS = {
    "sts": "https://sts.us-east-1.amazonaws.com",
    "iam": "https://iam.amazonaws.com",
    "ecr": "https://api.ecr.us-east-1.amazonaws.com",
    "eks": "https://eks.us-east-1.amazonaws.com",
    "s3api": "https://s3.us-east-1.amazonaws.com",
}


class WriterResourceFailure(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class OriginalWriterResources:
    """First selection of the original publisher/runner; caller owns clients.

    No action or journal is created. Initial selection rejects pre-existing
    fences. Reopening an existing operator still requires its original targets
    and histories; a new selection cannot replace them.
    """

    def __init__(self, identity, catalog, aws_executable, aws_digest):
        require(
            isinstance(identity, RetainedAwsIdentity)
            and isinstance(catalog, WriterOperatorCatalog)
            and catalog.expected == identity.selection.expected
            and catalog.binding is not None,
            "writer_sources_original_components",
        )
        self.identity, self.catalog = identity, catalog
        self.binding = deepcopy(catalog.binding)
        self.tool = _PinnedFile(aws_executable, aws_digest, executable=True)
        sid = self.binding["service_id"]
        self.account = identity.context["account_id"]
        self.roles = {
            kind: "idp-" + prefix + sid.replace("-", "")
            for kind, prefix in (("publisher", "publish-"), ("runner", "run-"))
        }
        self.repository = "idp/services/" + sid
        self.repository_arn = f"arn:aws:ecr:us-east-1:{self.account}:repository/{self.repository}"
        self.backend = {
            "bucket": identity.foundation["state_bucket_name"],
            "key": f"operator/identity/services/{sid}/terraform.tfstate",
            "region": "us-east-1",
            "encrypt": True,
            "use_lockfile": True,
            "workspace_key_prefix": "operator-discovery/identity/" + sid,
            "allowed_account_ids": [self.account],
        }
        self.scope = checksum(self._scope())
        self.operator = self.bundle = self.selected = None
        self._publisher_selection = None
        self.policy_arns, self.sent_policy_slots = set(), set()
        self.commands = 0
        self.publisher_api = AwsFenceApi(
            self.call, self.roles["publisher"], self.repository, WriterResourceFailure
        )
        self.runner_api = AwsRunnerFenceApi(self.call, self.roles["runner"], WriterResourceFailure)
        self.state = FrozenIdentityStateReader(self.binding, self.backend, catalog.guard, self)
        self.associations = RunnerAssociationReader(self.call, self.account)
        self.current()

    def __repr__(self):
        return "OriginalWriterResources(original_action=True, credentials_hidden=True)"

    def _scope(self):
        return {
            "binding": self.binding,
            "account": self.account,
            "roles": self.roles,
            "repository": self.repository,
            "repository_arn": self.repository_arn,
            "backend": self.backend,
            "tool": str(self.tool.path),
            "tool_sha256": self.tool.digest,
            "identity": self.identity.selection.scope,
        }

    def current(self):
        require(checksum(self._scope()) == self.scope, "writer_sources_scope_changed")
        self.tool.read()
        self.identity.current()
        return self.catalog.guard(deepcopy(self.binding))

    def _arguments(self, args):
        require(
            isinstance(args, list) and len(args) >= 2 and all(isinstance(v, str) for v in args),
            "writer_sources_command_shape",
        )
        service, operation, *tail = args
        options = {}
        while tail:
            key = tail.pop(0)
            require(key.startswith("--") and key not in options, "writer_sources_command_options")
            if key == "--no-paginate":
                options[key] = True
            else:
                require(tail and not tail[0].startswith("--"), "writer_sources_command_value")
                options[key] = tail.pop(0)
        if "--region" in options:
            require(options.pop("--region") == "us-east-1", "writer_sources_region")
        pagination = options.pop("--no-paginate", False)
        if service == "sts":
            allowed = operation == "get-caller-identity" and not options and not pagination
        elif service == "iam":
            role = options.get("--role-name")
            if operation in {
                "get-role",
                "list-role-policies",
                "list-attached-role-policies",
                "list-role-tags",
            }:
                allowed = set(options) == {"--role-name"} and role in self.roles.values()
            elif operation == "get-role-policy":
                allowed = (
                    set(options) == {"--role-name", "--policy-name"}
                    and role in self.roles.values()
                    and re.fullmatch(r"[A-Za-z0-9+=,.@_-]{1,128}", options["--policy-name"])
                )
            elif operation in {"get-policy", "get-policy-version"}:
                required = {"--policy-arn"} | ({"--version-id"} if operation.endswith("version") else set())
                allowed = set(options) == required and options.get("--policy-arn") in self.policy_arns
                if "--version-id" in options:
                    allowed = allowed and re.fullmatch(r"v[1-9][0-9]{0,5}", options["--version-id"])
            elif operation == "put-role-policy":
                return self._write_slot(service, operation, options, pagination)
            else:
                allowed = False
        elif service == "ecr":
            expected = (
                {"--repository-names": self.repository}
                if operation == "describe-repositories"
                else (
                    {"--resource-arn": self.repository_arn}
                    if operation == "list-tags-for-resource"
                    else {"--repository-name": self.repository}
                )
            )
            if operation == "set-repository-policy":
                return self._write_slot(service, operation, options, pagination)
            allowed = (
                operation in {"describe-repositories", "list-tags-for-resource", "get-repository-policy"}
                and options == expected
            )
        elif service == "eks":
            allowed = options.get("--cluster-name") == CLUSTER
            if operation == "list-pod-identity-associations":
                allowed = (
                    allowed
                    and set(options)
                    in (
                        {"--cluster-name", "--max-results"},
                        {"--cluster-name", "--max-results", "--next-token"},
                    )
                    and options.get("--max-results") == "100"
                )
                token = options.get("--next-token", "ok")
                allowed = allowed and 0 < len(token) <= 4096 and all(32 < ord(c) < 127 for c in token)
            elif operation == "describe-pod-identity-association":
                allowed = (
                    allowed
                    and set(options) == {"--cluster-name", "--association-id"}
                    and re.fullmatch(r"a-[a-z0-9]{10,40}", options.get("--association-id", ""))
                )
            else:
                allowed = False
        else:
            allowed = False
        require(allowed, "writer_sources_read_scope")
        return None

    def _write_slot(self, service, operation, options, pagination):
        require(not pagination and self.operator is not None, "writer_sources_unbound_policy_write")
        op = self.operator
        op.guard(deepcopy(self.binding))
        require(op.sources is self.bundle and self.selected is not None, "writer_sources_original_operator")
        if service == "iam":
            require(
                set(options) == {"--role-name", "--policy-name", "--policy-document"},
                "writer_sources_policy_scope",
            )
            kind = "publisher" if options["--role-name"] == self.roles["publisher"] else "runner"
            require(options["--role-name"] == self.roles[kind], "writer_sources_policy_scope")
            name = PUBLISHER_POLICY if kind == "publisher" else RUNNER_POLICY
            expected = policies(self.repository_arn)["identity"] if kind == "publisher" else runner_policy()
            require(
                options["--policy-name"] == name and json.loads(options["--policy-document"]) == expected,
                "writer_sources_policy_scope",
            )
            slot = "publisher:identity" if kind == "publisher" else "runner"
        else:
            require(
                service == "ecr"
                and operation == "set-repository-policy"
                and set(options) == {"--repository-name", "--policy-text"}
                and options["--repository-name"] == self.repository
                and json.loads(options["--policy-text"]) == policies(self.repository_arn)["repository"],
                "writer_sources_policy_scope",
            )
            slot = "publisher:repository"
        state = (
            op.runner.journal["state"]
            if slot == "runner"
            else op.publisher.journal["steps"].get(slot.split(":")[1], {}).get("state")
        )
        require(
            state == "dispatched" and slot not in self.sent_policy_slots,
            "writer_sources_original_dispatch_required",
        )
        return slot

    def _execute(self, args, slot=None):
        self.current()
        frozen = self.identity._credentials.get_frozen_credentials()
        env = {
            "PATH": str(self.tool.path.parent) + ":/usr/bin:/bin",
            "AWS_ACCESS_KEY_ID": frozen.access_key,
            "AWS_SECRET_ACCESS_KEY": frozen.secret_key,
            "AWS_CONFIG_FILE": os.devnull,
            "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
            "AWS_EC2_METADATA_DISABLED": "true",
            "AWS_REGION": "us-east-1",
            "AWS_DEFAULT_REGION": "us-east-1",
            "AWS_MAX_ATTEMPTS": "1",
            "AWS_RETRY_MODE": "standard",
            "AWS_PAGER": "",
            "AWS_CLI_AUTO_PROMPT": "off",
        }
        if slot is not None:
            self._write_slot(args[0], args[1], self._policy_options(args), False)
            self.sent_policy_slots.add(slot)
        self.commands += 1
        response = subprocess.run(
            [
                str(self.tool.path),
                "--region",
                "us-east-1",
                "--endpoint-url",
                ENDPOINTS[args[0]],
                "--output",
                "json",
                "--no-cli-pager",
                "--no-cli-auto-prompt",
                *args,
            ],
            env=env,
            capture_output=True,
            timeout=20,
            check=False,
        )
        self.current()
        if response.returncode:
            match = re.search(rb"An error occurred \(([A-Za-z0-9_.-]{1,128})\)", response.stderr)
            raise WriterResourceFailure(match[1].decode() if match else "unclassified_no_raw_diagnostics")
        require(len(response.stdout) <= 2_000_000, "writer_sources_response_size")
        value = json.loads(response.stdout) if response.stdout.strip() else {}
        require(isinstance(value, dict), "writer_sources_response_shape")
        return value

    @staticmethod
    def _policy_options(args):
        return dict(zip(args[2::2], args[3::2], strict=True))

    def call(self, args):
        args = deepcopy(args)
        self.current()
        slot = self._arguments(args)
        value = self._execute(args, slot)
        if args[:2] == ["iam", "get-role"]:
            role = value.get("Role", {})
            name = args[args.index("--role-name") + 1]
            require(
                role.get("RoleName") == name
                and role.get("Arn") == f"arn:aws:iam::{self.account}:role/{name}",
                "writer_sources_returned_role",
            )
            arn = role.get("PermissionsBoundary", {}).get("PermissionsBoundaryArn")
            if arn:
                require(
                    arn.startswith(f"arn:aws:iam::{self.account}:policy/"), "writer_sources_boundary_account"
                )
                self.policy_arns.add(arn)
        if args[:2] == ["iam", "list-attached-role-policies"]:
            for policy in value.get("AttachedPolicies", []):
                arn = policy["PolicyArn"]
                require(
                    arn.startswith(f"arn:aws:iam::{self.account}:policy/"), "writer_sources_attached_account"
                )
                self.policy_arns.add(arn)
        return value

    def select_publisher(self):
        require(
            self.selected is None and self._publisher_selection is None, "writer_sources_already_selected"
        )
        caller = self.call(["sts", "get-caller-identity"])
        require(
            caller.get("Account") == self.account
            and caller.get("Arn") == self.identity.context["principal_arn"],
            "writer_sources_actual_operator",
        )
        publisher = target(self.publisher_api.snapshot(), self.binding["service_id"], self.account)
        self._publisher_selection = publisher, checksum(publisher)

    def select(self):
        require(self.selected is None, "writer_sources_already_selected")
        if self._publisher_selection is None:
            self.select_publisher()
        publisher, digest = self._publisher_selection
        self._publisher_selection = None
        require(checksum(publisher) == digest, "writer_sources_publisher_selection_changed")
        state, observation = self.state.collect()
        role = self.runner_api.snapshot()
        associations = self.associations.collect()
        runner = runner_target(
            role,
            state,
            self.backend,
            observation,
            self.binding["service_id"],
            self.account,
            association_observation=associations,
            now=self.catalog.clock(),
        )
        ownership = self.current()["execution"]["plan"]["ownership"]
        require(
            publisher["role"]["id"] == ownership.get("publisher_role_id")
            and publisher["repository"]["arn"] == ownership.get("repository_arn")
            and publisher["repository"]["created_at"] == ownership.get("repository_created_at"),
            "writer_sources_original_ownership",
        )
        self.selected = {"publisher": publisher, "runner": runner}
        self.selected_sha256 = checksum(self.selected)
        return deepcopy(self.selected)

    def sources(
        self, publisher_holder, runner_holder, publications, jobs, deployment_selection, deployment_reader
    ):
        self.current()
        require(
            self.selected is not None
            and checksum(self.selected) == self.selected_sha256
            and self.bundle is None,
            "writer_sources_original_selection",
        )
        require(
            publisher_holder.guard == runner_holder.guard == self.catalog.guard
            and publisher_holder.binding == runner_holder.binding == self.binding,
            "writer_sources_original_holders",
        )
        self.bundle = WriterBootstrapSources(
            self.selected["publisher"],
            self.publisher_api,
            self.selected["runner"],
            self.runner_api,
            self.state.observation,
            self.associations.collect,
            publisher_holder,
            runner_holder,
            publications,
            jobs,
            deployment_selection,
            deployment_reader,
        )
        return self.bundle

    def bind(self, operator):
        require(
            self.operator is None
            and isinstance(operator, OriginalWriterOperator)
            and operator.sources is self.bundle
            and self.bundle is not None
            and operator.catalog is self.catalog
            and operator.selection is self.identity.selection
            and operator.publisher.raw_api is self.publisher_api
            and operator.runner.api is self.runner_api,
            "writer_sources_original_operator",
        )
        operator._guard_resource_binding(deepcopy(self.binding))
        self.operator = operator


class FrozenIdentityStateReader(RunnerIdentityStateReader):
    def __init__(self, binding, backend, guard, resources):
        self.resources = resources
        super().__init__(binding, backend, guard)

    def _get(self, key, directory, *, lock=False):
        r = self.resources
        require(
            self.backend == r.backend
            and key in {r.backend["key"], r.backend["key"] + ".tflock"}
            and lock == key.endswith(".tflock"),
            "writer_sources_state_scope",
        )
        path = Path(directory) / "object"
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        os.close(descriptor)
        try:
            try:
                meta = r._execute(
                    [
                        "s3api",
                        "get-object",
                        "--bucket",
                        r.backend["bucket"],
                        "--key",
                        key,
                        "--expected-bucket-owner",
                        r.account,
                        str(path),
                    ]
                )
            except WriterResourceFailure as error:
                if lock and error.code == "NoSuchKey":
                    return None
                raise
            require(
                meta.get("ServerSideEncryption") == "AES256"
                and meta.get("DeleteMarker", False) is False
                and type(meta.get("ContentLength")) is int
                and 0 < meta["ContentLength"] <= MAX_OBJECT_BYTES,
                "writer_sources_state_metadata",
            )
            require(path.stat().st_size == meta["ContentLength"], "writer_sources_state_length")
            raw = path.read_bytes()
            require(len(raw) == meta["ContentLength"], "writer_sources_state_length")
            value = {"body": raw, "version_id": meta.get("VersionId"), "etag": meta.get("ETag")}
            _object(value)
            return value
        finally:
            path.unlink()

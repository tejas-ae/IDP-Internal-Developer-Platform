"""Bind the existing publisher barrier to an original current deletion action.

This operator component does not reserve actions, admit proof or start deletion.
Policy readback does not establish permission propagation or complete writer drain.
"""

import re
from copy import deepcopy
from datetime import UTC, datetime

from platform_core.delete_guard import fresh, validate_binding, validate_snapshot
from platform_core.deletion_inventory import require
from platform_core.publication_fence import KINDS, PublicationFence, target


class ActionPublicationFence(PublicationFence):
    """Use trusted catalog/ownership collectors and serialized administration.

    New journals wrap the unchanged policy component in an action-bound envelope.
    An old component journal cannot be imported or upgraded. The save callback
    must persist privately and durably; a failed acknowledgement poisons this
    instance until a fresh controller reloads the original journal.
    """

    def __init__(self, binding, selected, api, guard, save, *, journal=None):
        self.binding, self.selected = deepcopy(binding), deepcopy(selected)
        self.raw_api, self.guard, self.persist = api, guard, save
        self.poisoned = False
        validate_binding(self.binding)
        require(
            self.binding["evidence_mode"] == "aws" and self.binding["step"] == "writers_fenced",
            "publication_action_live_action_required",
        )
        if journal is not None:
            require(
                isinstance(journal, dict)
                and set(journal) == {"schema", "binding", "component"}
                and type(journal["schema"]) is int
                and journal["schema"] == 2
                and journal["binding"] == self.binding
                and isinstance(journal["component"], dict)
                and set(journal["component"]) == {"schema", "target", "target_sha256", "steps"}
                and type(journal["component"]["schema"]) is int
                and journal["component"]["schema"] == 1,
                "publication_action_journal_changed",
            )
        self._guard()
        super().__init__(
            self.selected,
            _ActionApi(self),
            self._persist_component,
            journal=deepcopy(journal["component"]) if journal is not None else None,
        )

    def _guard(self):
        require(not self.poisoned, "publication_action_restart_required")
        snapshot = self.guard(deepcopy(self.binding))
        validate_snapshot(self.binding, snapshot)
        selected = self.selected
        require(
            isinstance(selected, dict)
            and set(selected) == {"service_id", "role", "repository"}
            and isinstance(selected["role"], dict)
            and isinstance(selected["repository"], dict),
            "publication_action_selection_required",
        )
        role, repo = selected["role"], selected["repository"]
        arn = repo.get("arn")
        match = (
            re.fullmatch(r"arn:aws:ecr:us-east-1:([0-9]{12}):repository/idp/services/[a-f0-9-]+", arn)
            if isinstance(arn, str)
            else None
        )
        require(match is not None, "publication_action_repository_scope")
        require(
            target(
                {**selected, "identity_fence": None, "repository_fence": None},
                self.binding["service_id"],
                match[1],
            )
            == selected,
            "publication_action_selection_changed",
        )
        ownership = snapshot["execution"]["plan"]["ownership"]
        require(
            all(
                value.get("tags", {}).get(k) == v
                for value in (role, repo)
                for k, v in {"Project": "idp", "ManagedBy": "terraform"}.items()
            )
            and role["id"] == ownership.get("publisher_role_id")
            and repo["arn"] == ownership.get("repository_arn")
            and repo["created_at"] == ownership.get("repository_created_at"),
            "publication_action_plan_ownership_changed",
        )

    def _persist_component(self, component):
        require(not self.poisoned, "publication_action_restart_required")
        self.poisoned = True
        self.persist({"schema": 2, "binding": deepcopy(self.binding), "component": deepcopy(component)})
        self.poisoned = False

    def read(self):
        started = datetime.now(UTC)
        self._guard()
        current = super().read()
        self._guard()
        fresh(started.isoformat(), datetime.now(UTC))
        return current


class _ActionApi:
    """Recheck the current action and ownership after durable dispatch, before put."""

    def __init__(self, controller):
        self.controller = controller

    def snapshot(self):
        return self.controller.raw_api.snapshot()

    def put(self, kind, policy):
        c = self.controller
        require(
            kind in KINDS
            and c.journal["steps"].get(kind, {}).get("state") == "dispatched"
            and policy == c.expected[kind],
            "publication_action_unbound_dispatch",
        )
        current = c.read()
        if current[kind + "_fence"] is None:
            c.raw_api.put(kind, deepcopy(policy))

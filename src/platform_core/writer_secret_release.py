"""One original Secret send after empty operator preparation, without retries.

Reservation consumes the existing durable send slot before preparation. Only
this in-memory object can hand it to its original client; saved flags cannot
restore the capability. Construction and reservation do not send HTTP writes.
"""

import base64
import os
import stat
import threading
from copy import deepcopy
from dataclasses import replace

from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_acquisition import WriterAcquisitions
from platform_core.writer_messages import _json
from platform_core.writer_release import HolderReleaseGate


class PreparedSecretRelease:
    def __init__(self, client, sources, body, *, preparation=None, successor=None, preparation_budget=None):
        from platform_core.writer_bootstrap import WriterBootstrapSources
        from platform_core.writer_kubernetes import OriginalKubernetesClient
        from platform_core.writer_preparation_continuation import OriginalPreparationContinuation

        require(
            isinstance(client, OriginalKubernetesClient)
            and client.authenticated is True
            and not client.poisoned
            and not client.is_closed
            and isinstance(sources, WriterBootstrapSources)
            and client.creation is not None
            and isinstance(client.release, HolderReleaseGate)
            and client.release.startup is client.startup
            and client.release.state == client.startup.state == "prepared"
            and sources.runner_holder.client is client
            and sources.runner_holder.selected == client.startup.selected,
            "secret_release_original_prepared_components",
        )
        creation = client.creation
        retained = False
        preserved = False
        if successor is not None:
            from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
            from platform_core.writer_binding_successor import BindingPreparationSuccessor
            from platform_core.writer_preserved_launch import PreservedLaunchPreparation
            from platform_core.writer_preserved_verification import PreservedConfigurationReservation
            from platform_core.writer_retained_account import _RetainedConfigurationReservation
            from platform_core.writer_retained_native import RetainedPreparation
            from platform_core.writer_unsent_binding import UnsentBindingSecretReservation
            from platform_core.writer_unstarted_recovery import UnstartedPreparationSuccessor

            retained = type(preparation) is RetainedPreparation
            preserved = (
                type(preparation) is PreservedLaunchPreparation and preparation.recovery_parent is not None
            )
            if retained or preserved or type(preparation) is BindingPreparationSuccessor:
                preparation.match_creation(creation)
            require(
                (
                    type(successor) is _RetainedConfigurationReservation
                    and retained
                    and preparation.account._configuration is not None
                    and successor is preparation.account._configuration[0]
                    and successor.custody is preparation.custody
                    or preserved
                    and type(successor) is PreservedConfigurationReservation
                    and successor is preparation._configuration
                    and successor.custody is preparation.configuration_custody
                    or not (retained or preserved)
                    and type(successor) in {UnstartedSecretReservation, UnsentBindingSecretReservation}
                )
                and successor.custody.creation is creation,
                "secret_release_original_successor",
            )
            if retained or preserved:
                preparation.match_sources(creation.selection, creation.plan.catalog, sources)
            if type(successor) is UnsentBindingSecretReservation:
                successor.recovery.match(preparation, creation)
                successor.recovery.match_sources(sources)
            successor._read()
            require(
                (creation.replacement is None and preparation is None)
                or (
                    creation.replacement is not None
                    and (
                        retained
                        and preparation.predecessor is creation.replacement.writer_preparation
                        or preserved
                        and preparation.recovery_parent is creation.replacement.writer_preparation
                        or type(preparation) in {UnstartedPreparationSuccessor, BindingPreparationSuccessor}
                        and preparation.retained_preparation is creation.replacement.writer_preparation
                    )
                    and preparation.create is True
                ),
                "secret_release_successor_preparation",
            )
            if preparation is not None:
                preparation.match(creation.selection, creation.plan.catalog, creation.binding)
        elif creation.replacement is None:
            require(preparation is None, "secret_release_initial_preparation")
        else:
            require(
                isinstance(preparation, OriginalPreparationContinuation)
                and preparation.create is True
                and creation.replacement.writer_preparation is preparation,
                "secret_release_original_preparation",
            )
            preparation.match(creation.selection, creation.plan.catalog, creation.binding)
        self.client, self.sources, self.preparation = client, sources, preparation
        self.creation, self.startup, self.release = creation, client.startup, client.release
        self._original = client, sources, preparation, creation, self.startup, self.release
        self.successor = self._original_successor = successor
        from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline

        require(
            preparation_budget is None or type(preparation_budget) is PublisherBootstrapDeadline,
            "secret_release_preparation_budget",
        )
        self.preparation_budget = self._original_preparation_budget = preparation_budget
        self._body = deepcopy(body)
        self.binding = deepcopy(creation.binding)
        self.source_scope = sources.scope()
        self.scope = self._scope = checksum(self._selection())
        self._phase = "new"
        self._record_pin = self._journal().pinned.digest
        self._operator = self._acquisitions = self._thread = None
        self._reservation = self._original_reservation = None
        self._authorized = False
        self._mutex = threading.RLock()
        if successor is not None:
            successor.bind(self)
        self._current()
        if retained or preserved:
            # The retained account rendered this exact body and reserved its hash
            # after validating publisher and runner observations. Keep the original
            # sources and clock, and let assembly refresh runner authority as usual.
            successor.match_render_inputs(sources, preparation_budget)
            return
        data = self._body.get("data", {})
        try:
            profile = _json(base64.b64decode(data["profile.json"], validate=True))
            ca = base64.b64decode(data["ca.pem"], validate=True).decode("ascii")
        except ValueError, KeyError, TypeError, UnicodeError:
            raise Rejected("secret_release_original_configuration") from None
        require(
            creation.active_plan().configuration(self._configuration_sources(), profile["endpoint"], ca)
            == self._body,
            "secret_release_original_configuration",
        )

    def __repr__(self):
        return f"PreparedSecretRelease(phase={self._phase}, configuration_private=True)"

    def _journal(self):
        return self.creation if self.successor is None else self.successor

    def _selection(self):
        value = {
            "binding": self.binding,
            "creation": self.creation.scope,
            "sources": self.sources.scope(),
            "selected": self.startup.selected,
            "release": self.release.scope,
            "preparation": None if self.preparation is None else self.preparation.scope,
            "body_sha256": checksum(self._body),
        }
        if self.successor is not None:
            value["successor_reservation"] = self.successor.scope
        if self.preparation_budget is not None:
            value["publisher_bootstrap_deadline"] = self.preparation_budget.scope
        return value

    def _current(self):
        require(
            self.preparation_budget is self._original_preparation_budget,
            "secret_release_preparation_budget_changed",
        )
        if self.preparation_budget is not None and self._phase in {"new", "reserved", "assembling", "ready"}:
            self.preparation_budget.remaining(self.sources.publisher_holder.scope)
        current = self.client, self.sources, self.preparation, self.creation, self.startup, self.release
        require(
            all(a is b for a, b in zip(current, self._original, strict=True))
            and self.successor is self._original_successor
            and self._phase != "failed"
            and self.scope == self._scope == checksum(self._selection())
            and self.sources.scope() == self.source_scope
            and self.client.creation is self.creation
            and self.client.startup is self.startup
            and self.client.release is self.release,
            "secret_release_components_changed",
        )
        require(
            self.client.authenticated is True and not self.client.poisoned and not self.client.is_closed,
            "secret_release_client_unavailable",
        )
        require(
            self._phase == "new"
            or self._reservation is not None
            and self._reservation is self._original_reservation,
            "secret_release_reservation_not_retained",
        )
        journal = self._journal()
        if journal is self.creation:
            record, active_plan = self.creation.read_selected_plan()
            selected = active_plan.selected
        else:
            # A successor read validates its custody against the current original plan.
            require(journal.custody.creation is self.creation, "secret_release_original_successor")
            record = journal._read()
            selected = journal.custody.selected
        self.startup.match(self.binding, selected)
        require(journal.pinned.digest == self._record_pin, "secret_release_record_changed")
        slot = record["slots"]["secret"]
        require(
            slot is not None and slot["body_sha256"] == checksum(self._body),
            "secret_release_original_slot",
        )
        return slot

    def _unprogressed(self):
        if self.preparation is not None:
            self.preparation.unprogressed()
            return
        root = self.creation.selection.root / ".local/cloud/writer-actions" / checksum(self.binding)
        require(root.resolve() == root, "secret_release_original_directory")
        if root.exists():
            info = root.lstat()
            require(
                stat.S_ISDIR(info.st_mode)
                and info.st_uid == os.getuid()
                and stat.S_IMODE(info.st_mode) == 0o700
                and not any(root.iterdir()),
                "secret_release_operator_already_started",
            )

    def reserve(self):
        with self._mutex:
            require(self.client.creation_mutex.acquire(blocking=False), "secret_release_busy")
            try:
                slot = self._current()
                require(
                    self._phase == "new"
                    and not slot["dispatched"]
                    and not slot["send_claimed"]
                    and slot["acknowledged"] is None
                    and self.startup.state == self.release.state == "prepared",
                    "secret_release_already_reserved",
                )
                self._unprogressed()
                self.client._pending_holder()
                self.client._absent_creation("secret")
                if self.successor is None:
                    self.creation.dispatch("secret", self._body)
                    self.creation.claim_send("secret", self._body)
                else:
                    self.successor.dispatch(self, self._body)
                    self.successor.claim_send(self, self._body)
                self._record_pin = self._journal().pinned.digest
                self._reservation = self._original_reservation = object()
                self._phase = "reserved"
                self._current()
                return self
            except BaseException:
                self._fail()
                raise
            finally:
                self.client.creation_mutex.release()

    def _match(self, operator):
        self._current()
        require(
            operator.sources is self.sources
            and operator.selection is self.creation.selection
            and operator.catalog is self.creation.plan.catalog
            and operator.continuation is self.preparation
            and operator.startup is self.startup
            and operator.create is True
            and operator.pre_release is self
            and operator._original_pre_release is self
            and (self._operator is None or self._operator is operator),
            "secret_release_original_operator",
        )

    def _begin(self, operator):
        with self._mutex:
            self._match(operator)
            require(self._phase == "reserved" and self._operator is None, "secret_release_preparation_used")
            require(self.startup.state == self.release.state == "prepared", "secret_release_started_early")
            self._unprogressed()
            self.client._pending_holder()
            self.client._absent_creation("secret")
            self._operator, self._thread = operator, threading.get_ident()
            self._phase = "assembling"

    def _guard(self, operator):
        self._match(operator)
        if self._phase == "assembling":
            require(
                threading.get_ident() == self._thread
                and operator._preparing
                and self.startup.state == self.release.state == "prepared",
                "secret_release_constructor_only",
            )
        else:
            require(
                self._phase == "released"
                and not operator._preparing
                and self.startup.state in {"active", "completed"},
                "secret_release_effects_not_started",
            )

    def _register_acquisitions(self, acquisitions):
        self._guard(self._operator)
        require(self._acquisitions is None, "secret_release_acquisitions_already_bound")
        self._acquisitions = acquisitions

    def _binding_guard(self, operator):
        """Validate adapter attachment without granting an effectful guard."""
        with self._mutex:
            if self._phase != "ready":
                require(self._phase == "released", "secret_release_binding_not_ready")
                self._guard(operator)
                return
            self._match(operator)
            require(
                threading.get_ident() == self._thread
                and not operator._preparing
                and self.startup.state == self.release.state == "prepared",
                "secret_release_binding_preparation_only",
            )
            self._check_empty_journals(operator)

    def _runner_selection(self, operator):
        """Refresh observations without changing the frozen configuration sources."""

        def current():
            self._guard(operator)
            require(self._phase == "assembling", "secret_release_constructor_only")

        return self._read_runner_selection(current)

    def _configuration_sources(self):
        from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
        from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
        from platform_core.writer_binding_successor import BindingPreparationSuccessor
        from platform_core.writer_preserved_launch import PreservedLaunchPreparation
        from platform_core.writer_unsent_binding import UnsentBindingSecretReservation

        if type(self.preparation) not in {
            BindingPreparationSuccessor,
            AcknowledgedPreparationSuccessor,
            PreservedLaunchPreparation,
        }:
            return self.sources
        require(
            (
                type(self.preparation) is BindingPreparationSuccessor
                and type(self.successor) in {UnstartedSecretReservation, UnsentBindingSecretReservation}
                or type(self.preparation) in {AcknowledgedPreparationSuccessor, PreservedLaunchPreparation}
                and self.successor is None
            )
            and self._phase == "new",
            "secret_release_configuration_refresh_phase",
        )
        # Custody, attachment and durable reservation may outlive a source read.
        # Re-read unchanged native authority here; keep the original bundle and
        # body frozen, and still use the ordinary configuration freshness checks.
        selected = self._read_runner_selection(self._current)
        return replace(self.sources, runner_selected=selected)

    def _read_runner_selection(self, current_check):
        from platform_core import runner_fence
        from platform_core.runner_association import association_read, no_reuse
        from platform_core.writer_preparation_continuation import _runner_identity

        current_check()
        original = self.sources.runner_selected
        current = self.sources.runner_api.snapshot()
        state = self.sources.state_reader()
        associations = self.sources.association_reader()
        now = runner_fence.datetime.now(runner_fence.UTC)
        for observation in (current, state, associations):
            runner_fence._fresh_read(observation, now)
        require(
            current["role"] == original["role"]
            and current["runner_fence"] is None
            and set(state) == set(original["state_observation"])
            and all(
                state[k] == original["state_observation"][k]
                for k in ("backend_sha256", "state_sha256", "version_id")
            ),
            "secret_release_runner_target_changed",
        )
        rows = association_read(associations, original["backend"]["allowed_account_ids"][0])
        no_reuse(rows, original["association"])
        selected = deepcopy(original)
        selected["selected_at"] = current["observed_at"]
        selected["state_observation"] = deepcopy(state)
        require(
            _runner_identity(selected) == _runner_identity(original), "secret_release_runner_identity_changed"
        )
        current_check()
        now = runner_fence.datetime.now(runner_fence.UTC)
        for observation in (current, state, associations):
            runner_fence._fresh_read(observation, now)
        return selected

    def _initializing(self, acquisitions):
        self._guard(self._operator)
        require(
            self._phase == "assembling" and self._acquisitions is acquisitions,
            "secret_release_initialization_finished",
        )

    def _check_empty_journals(self, operator):
        operator._inventory(complete=True)
        require(
            operator.acquisitions is self._acquisitions
            and not operator.acquisitions.held
            and not operator.acquisitions.poisoned
            and operator.acquisitions._load()["slots"] == {}
            and operator.remote.read()["requests"] == {}
            and operator.observations._load()["observations"] == {}
            and operator.probes._load()["requests"] == {}
            and operator.publisher.journal["steps"] == {}
            and operator.runner.journal["state"] == "prepared",
            "secret_release_operator_progressed",
        )

    def _finish(self, operator):
        with self._mutex:
            self._guard(operator)
            self._check_empty_journals(operator)
            self.client._pending_holder()
            self.client._absent_creation("secret")
            self._phase = "ready"

    def _before_send(self, client):
        with self._mutex:
            require(client is self.client and self._phase == "ready", "secret_release_not_ready")
            require(self.startup.state == self.release.state == "prepared", "secret_release_started_early")
            self._match(self._operator)
            self._check_empty_journals(self._operator)

    def _start_send(self, client):
        with self._mutex:
            require(client is self.client and self._phase == "ready", "secret_release_already_sent")
            self._current()
            self._phase = "sending"

    def _authorize(self, client, body):
        with self._mutex:
            slot = self._current()
            require(
                client is self.client
                and self._phase == "sending"
                and not self._authorized
                and slot["dispatched"]
                and slot["send_claimed"]
                and slot["acknowledged"] is None
                and body == self._body
                and self.startup.state == "prepared"
                and self.release.state == "waiting",
                "secret_release_original_send_required",
            )
            self._check_send_budget()
            self._authorized = True

    def _check_send_budget(self):
        require(
            self.preparation_budget is self._original_preparation_budget,
            "secret_release_preparation_budget_changed",
        )
        if self.preparation_budget is not None:
            self.preparation_budget.remaining(self.sources.publisher_holder.scope)

    def _acknowledge(self, body, returned):
        require(self._phase == "sending" and self._authorized, "secret_release_send_unclaimed")
        if self.successor is None:
            self.creation.acknowledge("secret", body, returned)
        else:
            self.successor.acknowledge(self, body, returned)

    def _complete(self):
        with self._mutex:
            require(self._phase == "sending" and self._authorized, "secret_release_send_unclaimed")
            self._record_pin = self._journal().pinned.digest
            require(self._current()["acknowledged"] is not None, "secret_release_unacknowledged")
            self._phase = "released"

    def _fail(self):
        self._phase = "failed"
        self.startup.fail()


class _PreparedAcquisitions(WriterAcquisitions):
    """Only empty constructor checks differ; dispatch uses the original checks."""

    def __init__(self, release, *args, **kwargs):
        self._release = release
        release._register_acquisitions(self)
        super().__init__(*args, **kwargs)

    def _check_initial_sources(self):
        # An empty prepared journal has no per-writer session yet. Check both
        # policies under the acquisition lock before creating that journal.
        self._release._initializing(self)
        self._components_current()
        self.publisher.read()
        self.runner.read()

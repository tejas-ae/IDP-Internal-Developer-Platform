"""Review one unsent-binding successor; execute only a separately approved scope.

Review records live outside the canonical execution directory. No command can
restore a consumed claim, sender, delivery nonce or unknown acknowledgment.
"""

import argparse
import importlib.util
import json
import os
import re
import sys
from copy import deepcopy
from pathlib import Path

from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.writer_operator import _private_json
from platform_core.writer_unsent_recovery import UnsentBindingRecoveryReview

if sys.flags.optimize:
    raise RuntimeError("unsent_window_requires_assertion_checks")

HERE = Path(__file__).resolve()
LEDGER = Path(os.environ["IDP_WRITER_LEDGER"])
RUNTIME = Path(os.environ["IDP_RETAINED_RUNTIME"])
CODE = Path(os.environ["IDP_VERIFIED_CODE"])
RELATIVE = "evidence/aws-rebuild/writer-startup/unsent-binding-window.py"
BASE_RELATIVE = "evidence/aws-rebuild/writer-startup/binding-helper-window.py"


def base_driver():
    path = CODE / BASE_RELATIVE
    spec = importlib.util.spec_from_file_location("unsent_binding_base", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def review_paths(plan):
    key = checksum(
        {k: plan[k] for k in ("consumed_scope_sha256", "reservation_sha256", "failed_delivery_sha256")}
    )
    paths = {
        "review": LEDGER / ("writer-unsent-review-" + key),
        "cache": LEDGER / ("writer-unsent-cache-" + key),
        "execution": Path(plan["paths"]["window_directory"]),
    }
    assert paths["execution"] == LEDGER / "writer-unsent-binding-windows" / checksum(
        {
            "scope": plan["consumed_scope_sha256"],
            "reservation": plan["reservation_sha256"],
            "delivery": plan["failed_delivery_sha256"],
        }
    )
    return paths


def scoped_live(live, intake):
    scope = deepcopy(live["scope"])
    recovery = live["recovery"]
    recovery.current()
    assert scope["unsent_binding_recovery_scope"] == recovery.scope
    assert scope["unsent_binding_plan"] == recovery.plan
    assert scope["secret_reservation_directory"] == recovery.plan["paths"]["secret_successor_directory"]
    assert scope["delivery_directory"] == recovery.plan["paths"]["delivery_successor_directory"]
    assert scope["window_directory"] == recovery.plan["paths"]["window_directory"]
    assert intake["native_readback_succeeded"] is True
    assert intake["execution_authorized"] is False and intake["cloud_writes"] == 0
    assert intake["scope_sha256"] == recovery.plan["consumed_scope_sha256"]
    scope["fresh_read_only_intake_sha256"] = checksum(intake)
    scope["driver_sha256"] = live["driver_sha256"]
    live["scope"] = scope
    return scope


def operations(base, live, published):
    class RecoveryOperations(base.NativeOperations):
        def current(self):
            assert self.live["scope"] == self.scope
            recovery = self.live["recovery"]
            recovery.current()
            self.live["preparation"].unprogressed()
            self.live["custody"].observe()
            self.live["helper"].guard()
            assert not (base.CACHE / "approval.json").exists()
            assert not (base.CACHE / "execution.json").exists()
            assert str(base.FOLDER) == self.scope["window_directory"]

        def prepare_delivery(self):
            live = self.live
            recovery = live["recovery"]
            recovery.current()
            live["preparation"].unprogressed()
            assert base.retained_binding_inputs() == live["binding_candidate"]
            report = base.make_delivery(live, create=True, creation=live["creation"]).inspect_parents()
            assert report["parents"] == self.scope["failed_deliveries"]
            assert report["branch_ancestry"] == self.scope["branch_ancestry"]
            assert report["unsent_binding_ancestry"] == self.scope["unsent_binding_ancestry"]
            directory = Path(recovery.plan["paths"]["delivery_successor_directory"])
            assert report["directory"] == directory == Path(self.scope["delivery_directory"])
            assert not directory.exists() and not directory.is_symlink()
            operator = live["preparation"].directory
            base.private_directory(operator)
            assert str(operator) == self.scope["operator_child_directory"]
            assert not any(operator.iterdir()) and not live["preparation"].claim_path.exists()
            namespace = RUNTIME / ".local/cloud/writer-binding-delivery-successors"
            assert directory.parent.parent == namespace
            for parent in (namespace, directory.parent):
                parent.mkdir(mode=0o700, exist_ok=True)
                base.private_directory(parent)
            directory.mkdir(mode=0o700)
            live["delivery"] = live["stack"].enter_context(
                base.make_delivery(live, create=True, creation=live["creation"])
            )
            # The concrete delivery stays owned by this stack through release.
            assert recovery._delivery is live["delivery"]

    return RecoveryOperations(live, published)


def authority(base, paths):
    review = _private_json(paths["review"] / "window-review.json")[0]
    approval = _private_json(paths["review"] / "window-approval.json")[0]
    assert set(approval) == {
        "scope_sha256",
        "controller_sha256",
        "published_scope_commit",
        "explicit_owner_approval",
    }
    assert approval["explicit_owner_approval"] is True
    assert approval["scope_sha256"] == review["scope_sha256"] == checksum(review["scope"])
    assert approval["controller_sha256"] == review["controller_sha256"] == base.digest(HERE)
    assert re.fullmatch("[a-f0-9]{40}", approval["published_scope_commit"])
    assert base.digest(CODE / RELATIVE) == base.digest(HERE)
    import hashlib

    assert hashlib.sha256(
        base.committed(approval["published_scope_commit"], RELATIVE)
    ).hexdigest() == base.digest(HERE)
    assert not paths["execution"].exists() and not paths["execution"].is_symlink()
    return review, approval


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("review", "run"))
    parser.add_argument("--intake", type=Path, required=True)
    args = parser.parse_args()
    base = base_driver()
    # File-only planning precedes native preparation and creates no capability.
    manifest = LEDGER / "binding-helper-claimed-window-custody.json"
    with UnsentBindingRecoveryReview(RUNTIME, LEDGER, base.digest(manifest)) as held:
        plan = held.plan()
    paths = review_paths(plan)
    for path in paths.values():
        assert path.is_absolute() and path.resolve() == path
    reviewed = approved = None
    if args.operation == "run":
        # Missing, foreign or consumed authority stops before native clients.
        reviewed, approved = authority(base, paths)
    else:
        assert not paths["review"].exists() and not paths["review"].is_symlink()
    intake, _ = _private_json(args.intake)
    assert args.intake.is_absolute() and args.intake.resolve() == args.intake
    assert args.intake.is_relative_to(LEDGER)
    assert intake["verification_source"] == os.environ["IDP_VERIFIED_SOURCE"]
    base.private_directory(paths["cache"])
    if args.operation == "review":
        paths["review"].mkdir(mode=0o700)
    base.FOLDER, base.CACHE = paths["review"], paths["cache"]
    assert base.digest(CODE / RELATIVE) == base.digest(HERE)
    with base.original(recover_unsent=True) as live:
        live["driver_sha256"] = base.digest(HERE)
        scope = scoped_live(live, intake)
        assert scope["verified_code"]["source_commit"] == os.environ["IDP_VERIFIED_SOURCE"]
        before = base.catalog_rows(live["settings"])
        assert before == _private_json(LEDGER / "writer-binding-helper-window/catalog-before.json")[0]
        live["custody"].observe()
        assert base.catalog_rows(live["settings"]) == before
        if args.operation == "review":
            durable_save(paths["review"] / "catalog-before.json", before)
            durable_save(
                paths["review"] / "window-review.json",
                {
                    "prepared_at": base.stamp(),
                    "scope": scope,
                    "scope_sha256": checksum(scope),
                    "controller_sha256": base.digest(HERE),
                    "actual_read_only_preflight": True,
                    "approved": False,
                    "execution_claim_created": False,
                },
            )
            print(
                json.dumps(
                    {
                        "review": "prepared",
                        "scope_sha256": checksum(scope),
                        "native_changes": 0,
                        "approved": False,
                        "execution_claim_created": False,
                    }
                )
            )
            return
        assert reviewed["scope"] == scope
        execution = paths["execution"]
        execution.parent.mkdir(mode=0o700, exist_ok=True)
        base.private_directory(execution.parent)
        execution.mkdir(mode=0o700)
        base.FOLDER = execution
        base.execute_combined(
            execution,
            scope,
            approved,
            operations(base, live, approved["published_scope_commit"]),
            base.digest(HERE),
        )


if __name__ == "__main__":
    main()

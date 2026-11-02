"""Read a fixed reviewed report bundle after operation authorization."""

import hashlib
import json
import re
from pathlib import Path
from uuid import UUID

from platform_api.retained import RetainedUnavailable
from platform_api.saved_history import private_bytes
from platform_core.report_artifacts import (
    DIRECT_REPORTS,
    REPORTS,
    artifact_view,
    commit,
    unavailable_artifacts,
)


class ReportArtifacts:
    def __init__(self, root, path, binding):
        self.root, self.path, self.binding = root, Path(path).resolve(), binding
        try:
            raw = private_bytes(root, self.path, 100_000)
            manifest = json.loads(raw)
            self.digest = hashlib.sha256(raw).hexdigest()
            if manifest["catalog_binding_sha256"] != binding.files[0][1]:
                raise ValueError("Report catalog binding mismatch")
            if manifest["schema"] == 1:
                self.layout = "recovery"
                self.report_paths = {
                    key: "evidence/service-releases/" + value[0] for key, value in REPORTS.items()
                }
            elif manifest["schema"] == 2 and manifest["layout"] == "direct_success":
                self.layout = "direct_success"
                self.report_paths = {key: value[0] for key, value in DIRECT_REPORTS.items()}
            else:
                raise ValueError("Unsupported report bundle")
            self.repository_commit = commit(manifest["repository_commit"])
            self.descriptors = manifest["reports"]
            if set(self.descriptors) != set(self.report_paths):
                raise ValueError("Complete reviewed bundle required")
            self.operations = manifest["operations"]
            if not isinstance(self.operations, dict) or len(self.operations) > 100:
                raise ValueError("Invalid report operation selection")
            for oid, selected in self.operations.items():
                if str(UUID(oid)) != oid or selected["kind"] not in {"create", "release"}:
                    raise ValueError("Invalid report identity")
            self.read_reports()
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            raise RetainedUnavailable("Reviewed reports unavailable") from error

    def read_reports(self):
        reports = {}
        for key, relative_path in self.report_paths.items():
            descriptor = self.descriptors[key]
            if not re.fullmatch(r"[a-f0-9]{64}", descriptor["sha256"]):
                raise ValueError("Invalid report digest")
            path = (self.root / relative_path).resolve()
            if not path.is_relative_to(self.root.resolve() / Path(relative_path).parent):
                raise ValueError("Report source escaped its fixed directory")
            with path.open("rb") as source:
                raw = source.read(200_001)
            if len(raw) > 200_000 or hashlib.sha256(raw).hexdigest() != descriptor["sha256"]:
                raise ValueError("Reviewed report changed")
            blob = hashlib.sha1(
                b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False
            ).hexdigest()
            if blob != descriptor["git_blob"]:
                raise ValueError("Report Git blob mismatch")
            reports[key] = json.loads(raw)
        return reports

    def read(self, operation):
        try:
            self.binding.check()
            if hashlib.sha256(private_bytes(self.root, self.path, 100_000)).hexdigest() != self.digest:
                raise ValueError("Report selection changed")
            selected = self.operations.get(str(operation["id"]))
            if selected is None:
                return unavailable_artifacts(operation)
            if any(
                str(operation[key]) != str(selected[key])
                for key in ("service_id", "generation", "kind", "workflow_id", "workflow_run_id")
            ):
                raise ValueError("Report operation differs from catalog")
            return artifact_view(
                operation,
                self.read_reports(),
                self.descriptors,
                self.repository_commit,
                layout=self.layout,
            )
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            raise RetainedUnavailable("Reviewed reports unavailable") from error

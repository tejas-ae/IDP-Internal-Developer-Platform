"""Fixed private history exports, scoped only after catalog authorization."""

import hashlib
import json
import re
from pathlib import Path
from uuid import UUID

from platform_api.retained import RetainedBinding, RetainedUnavailable
from platform_core.workflow_events import MAX_HISTORY_BYTES, project_history, unavailable_events


def private_bytes(root: Path, path: Path, maximum: int) -> bytes:
    path = path.resolve()
    if not path.is_relative_to((root / ".local").resolve()):
        raise ValueError("Private source required")
    with path.open("rb") as source:
        raw = source.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Saved source too large")
    return raw


class SavedHistories:
    def __init__(self, root: Path, path: str, binding: RetainedBinding):
        self.root, self.path, self.binding = root, Path(path).resolve(), binding
        try:
            raw = private_bytes(root, self.path, 100_000)
            manifest = json.loads(raw)
            self.digest = hashlib.sha256(raw).hexdigest()
            if manifest["schema"] != 1 or manifest["catalog_binding_sha256"] != binding.files[0][1]:
                raise ValueError("History catalog selection mismatch")
            self.entries = manifest["entries"]
            if not isinstance(self.entries, dict) or len(self.entries) > 100:
                raise ValueError("Invalid history manifest")
            for oid, entry in self.entries.items():
                if str(UUID(oid)) != oid or str(UUID(entry["service_id"])) != entry["service_id"]:
                    raise ValueError("Invalid operation identity")
                if not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"]):
                    raise ValueError("Invalid history digest")
                if type(entry["generation"]) is not int or entry["generation"] < 1:
                    raise ValueError("Invalid generation")
                if entry["classification"] != "saved_actual_aws_workflow_history":
                    raise ValueError("Unsupported history classification")
                self.read_source(entry)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            raise RetainedUnavailable("Saved workflow history unavailable") from error

    def read_source(self, entry):
        raw = private_bytes(self.root, self.root / entry["path"], MAX_HISTORY_BYTES)
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError("Saved history source changed")
        return raw

    def read(self, operation: dict) -> dict:
        try:
            self.binding.check()
            if hashlib.sha256(private_bytes(self.root, self.path, 100_000)).hexdigest() != self.digest:
                raise ValueError("History manifest changed")
            entry = self.entries.get(str(operation["id"]))
            if entry is None:
                return unavailable_events(operation)
            if any(
                str(operation[key]) != str(entry[key])
                for key in ("service_id", "generation", "workflow_id", "workflow_run_id")
            ):
                raise ValueError("History selection differs from catalog")
            return project_history(self.read_source(entry), operation, entry["sha256"])
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            raise RetainedUnavailable("Saved workflow history unavailable") from error

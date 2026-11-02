from pathlib import Path

from platform_core.cloud_bootstrap import ROOT
from platform_core.deletion_inventory import checksum, require, retained_scope
from platform_core.writer_operator import _private_json


class RetainedWriterSelection:
    def __init__(self, root):
        require(Path(root) == ROOT, "new_execution_root_required")
        self.root = ROOT
        self.expected, self.inputs = self._read()
        self.scope = checksum({"expected": self.expected, "inputs": self.inputs})

    def _read(self):
        release, rh = _private_json(ROOT / ".local/cloud/aws-release-fixture.json")
        retained_scope(release)
        pointer, ph = _private_json(ROOT / ".local/cloud/aws-delete-preparation.json")
        directory = Path(pointer["directory"])
        require(
            directory.resolve() == directory
            and directory.is_relative_to(ROOT / ".local/cloud")
            and directory != ROOT / ".local/cloud",
            "original_new_preparation_path",
        )
        selected, sh = _private_json(directory / "selection.json")
        require(
            selected["authorizes_removal"] is False
            and selected["service_id"] == release["service_id"]
            and selected["previous_operation_id"] == release["operation_id"]
            and selected["provisioning_operation_id"] == release["create_operation_id"],
            "original_new_preparation_correspondence",
        )
        require(
            isinstance(release.get("existing_catalog"), dict)
            and release["existing_catalog"]["database"] == release["database"],
            "existing_shared_catalog_required",
        )
        return {
            "service_id": release["service_id"],
            "previous_operation_id": release["operation_id"],
            "provisioning_operation_id": release["create_operation_id"],
            "database": release["database"],
        }, {"retained_release": rh, "original_preparation": ph, "original_selection": sh}

    def current(self):
        expected, inputs = self._read()
        require(expected == self.expected and inputs == self.inputs, "original_new_selection_changed")

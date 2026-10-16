"""Select a runner receipt without replacing earlier image evidence."""

import json
import re
from pathlib import Path

LEGACY_RECEIPT = "evidence/aws-foundations/terraform-runner-image.json"


def receipt_path(root, selection):
    name = selection.get("receipt_file", LEGACY_RECEIPT)
    if not isinstance(name, str) or (
        name != LEGACY_RECEIPT
        and not re.fullmatch(r"evidence/continuous-delivery/runner-images/[a-f0-9]{12}\.json", name)
    ):
        raise ValueError("Invalid runner receipt selection")
    root = Path(root).resolve()
    path = root / name
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise ValueError("Runner receipt must remain inside the project")
    return path


def selected_receipt(root, selection, *, require_image=True):
    if (
        not isinstance(selection, dict)
        or not re.fullmatch(r"[a-f0-9]{12}", str(selection.get("fixture_id", "")))
        or not re.fullmatch(r"[a-f0-9]{40}", str(selection.get("source_commit", "")))
        or (
            not re.fullmatch(r"sha256:[a-f0-9]{64}", str(selection.get("image_digest", "")))
            and (require_image or selection.get("image_digest") is not None)
        )
        or selection.get("repository_name") != "idp-check/" + selection["fixture_id"]
    ):
        raise ValueError("Invalid selected runner identity")
    report = json.loads(receipt_path(root, selection).read_text())
    if not isinstance(report, dict) or any(
        report.get(k) != selection.get(k)
        for k in ["fixture_id", "source_commit", "repository_name", "image_digest"]
    ):
        raise ValueError("Runner receipt does not match the selected image")
    return report

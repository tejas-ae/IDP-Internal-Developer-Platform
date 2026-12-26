"""Bring an installation to the version of this checkout.

check     say what is behind, and change nothing
update    back up and migrate the catalog, then build the worker images that are too old

Update the checkout first (git pull --ff-only), and stop the watching program and the portal API. Nothing is
touched while a service is created, released or deleted. Running it again continues where it ended.
"""

import argparse
import json
import os
import subprocess
from datetime import UTC, datetime

import aws_release_check as release
import cloud_worker_image
import delete_worker_image
import psycopg
import release_worker_image
from aws_delete_prepare import catalog_rows
from local_catalog import COMPOSE

from platform_core.admin import initialize
from platform_core.cloud_bootstrap import PRIVATE, ROOT
from platform_core.config import CATALOG_REVISION, Settings

# The receipt of the image in use, what it was built from, and how it is built.
IMAGES = {
    "create worker": ("cloud-worker-image.json", cloud_worker_image.inputs, release.images),
    "release worker": ("release-worker-image.json", release_worker_image.inputs, release_worker_image.build),
    "delete worker": ("delete-worker-image.json", delete_worker_image.inputs, delete_worker_image.build),
}
# The build of the create worker writes these two and never overwrites them.
REPORTS = (release.EVIDENCE / "aws-create-worker-build.json", release.WORKER_REPORT)


class NotNow(RuntimeError):
    """Nothing was changed. The text says what is in the way."""


def revision(settings):
    with psycopg.connect(settings.conninfo("owner")) as connection:
        return connection.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0]


def nothing_at_work(settings):
    with psycopg.connect(settings.conninfo("owner")) as connection:
        busy = connection.execute(
            "SELECT s.name,o.kind FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id "
            "WHERE o.state='running' OR (o.state='accepted' AND o.execution_step<>'accepted') ORDER BY 1"
        ).fetchall()
    if busy:
        what = ", ".join(f"{name} ({kind})" for name, kind in busy)
        raise NotNow(f"Somebody is at work or stopped halfway: {what}. Finish that first.")


def current(receipt, inputs):
    """Whether the image in use was built from the files of this checkout, and is still on this machine."""
    path = PRIVATE / receipt
    if not path.exists():
        return False
    image = json.loads(path.read_text())
    return image["input_checksums"] == inputs() and not (
        subprocess.run(["docker", "image", "inspect", image["image_id"]], capture_output=True).returncode
    )


def backup(settings, name):
    """A complete copy of the catalog. Its table of contents is read once, so an empty file is noticed."""
    folder = PRIVATE / "catalog-backups"
    folder.mkdir(exist_ok=True, mode=0o700)
    path = folder / f"before-{name}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.dump"
    dump = ["pg_dump", "-U", settings.admin_user, "-d", settings.database, "-Fc"]
    with path.open("xb") as output:
        path.chmod(0o600)
        saved = subprocess.run([*COMPOSE, "exec", "-T", "postgres", *dump], stdout=output, timeout=300)
    listed = subprocess.run(
        [*COMPOSE, "exec", "-T", "postgres", "pg_restore", "--list"],
        input=path.read_bytes(),
        capture_output=True,
        timeout=60,
    )
    if saved.returncode or b"catalog operations" not in listed.stdout:
        raise RuntimeError("the_backup_of_the_catalog_is_not_usable")
    return path


def migrate(settings, save=backup):
    """Migrate, then compare every row that was there before. New columns and tables may appear."""

    def rows():
        with psycopg.connect(settings.conninfo("owner")) as connection:
            return catalog_rows(connection)

    path, before = save(settings, CATALOG_REVISION), rows()
    initialize(settings)
    after = rows()
    for table, old in before.items():
        columns = old[0].keys() if old else ()
        seen = [{key: row[key] for key in columns} for row in after[table]]
        if len(seen) != len(old) or any(row not in seen for row in old):
            raise RuntimeError("the_migration_changed_rows_of_" + table)
    return path, sum(map(len, before.values()))


def build(make):
    """The files of an image have to be readable for its own user, whatever the mask of this shell is."""
    kept = PRIVATE / "earlier-image-reports" / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    for report in REPORTS if make is release.images else ():
        if report.exists():
            kept.mkdir(parents=True, exist_ok=True)
            report.rename(kept / report.name)
    mask = os.umask(0o022)
    try:
        make()
    finally:
        os.umask(mask)


def behind(settings):
    """What has to be done, by name."""
    found = [] if revision(settings) == CATALOG_REVISION else ["catalog"]
    return found + [name for name, (receipt, inputs, _) in IMAGES.items() if not current(receipt, inputs)]


def update(settings, save=backup):
    nothing_at_work(settings)
    todo = behind(settings)
    if "catalog" in todo:
        path, count = migrate(settings, save)
        print(f"Catalog: now at {CATALOG_REVISION}, {count} rows unchanged. Backup: {path}")
    for name in todo:
        if name in IMAGES:
            build(IMAGES[name][2])
            print(f"Image of the {name}: built")
    print("Everything is current. Start the portal API and the watching program again.")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["check", "update"])
    command = parser.parse_args().command
    settings = Settings.load(ROOT)
    try:
        if command == "update":
            update(settings)
        else:
            nothing_at_work(settings)
            print("Behind: " + (", ".join(behind(settings)) or "nothing"))
    except NotNow as reason:
        raise SystemExit(str(reason)) from None


if __name__ == "__main__":
    main()

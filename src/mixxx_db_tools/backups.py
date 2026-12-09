"""Snapshots of the Mixxx database.

Each database has its own folder of snapshots, named after the database's
full path, e.g. `home%me%.mixxx%mixxxdb.sqlite`.  Every snapshot is a separate
file named after the time it was taken (UTC) and the operation that triggered
it, e.g. `2026-12-09T14-03-22Z.dedup.sqlite`.  Nothing here ever deletes a
snapshot.
"""

import logging
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from mixxx_db_tools.errors import ToolError

logger = logging.getLogger(__name__)


def default_dir():
    # Backups are not disposable, so they go in XDG state rather than
    # ~/.cache, which cleaners are allowed to wipe.
    state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(state) / "mixxx-db-tools" / "backups"


def folder(db_path, backup_dir):
    """Where the snapshots of `db_path` (an absolute path) are kept."""
    return backup_dir / "%".join(db_path.parts[1:])


def copy_database(src, dst):
    """Copy a SQLite database with the online backup API, so the copy is
    consistent even if the source has a journal or WAL pending."""
    with closing(sqlite3.connect(Path(src).as_uri() + "?mode=ro", uri=True)) as s:
        with closing(sqlite3.connect(dst)) as d:
            s.backup(d)


def create(db_path, backup_dir, label):
    """Snapshot `db_path` and return the snapshot path."""
    directory = folder(db_path, backup_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    # Names sort in creation order: a second backup within the same second
    # gets `_001` after the time, and "_" sorts after the "." of the first.
    when, n = stamp, 0
    while any(directory.glob(f"{when}.*")):
        n += 1
        when = f"{stamp}_{n:03}"
    path = directory / f"{when}.{label}.sqlite"
    # Write under a temporary name so an interrupted copy never looks like
    # a valid snapshot.
    partial = path.with_name(path.name + ".partial")
    copy_database(db_path, partial)
    partial.rename(path)
    logger.info("backed up %s to %s", db_path, path)
    return path


def mark_failed(path):
    """Rename a snapshot taken before an operation that then failed."""
    failed = path.with_suffix(".failed.sqlite")
    path.rename(failed)
    return failed


def list_all(db_path, backup_dir):
    """Snapshots of `db_path`, newest first."""
    return sorted(folder(db_path, backup_dir).glob("*.sqlite"), reverse=True)


def resolve(db_path, backup_dir, spec):
    """Find a snapshot by `spec`: None for the newest, a number as shown by
    `mixxx-db backups` (1 is the newest), or a file path."""
    if spec is None or spec.isdigit():
        backups = list_all(db_path, backup_dir)
        index = int(spec or 1)
        if not 1 <= index <= len(backups):
            raise ToolError(
                f"no backup number {index}: {db_path} has {len(backups)} backups"
            )
        return backups[index - 1]
    path = Path(spec).expanduser().absolute()
    if not path.is_file():
        raise ToolError(f"backup not found: {path}")
    return path

"""Access to the target Mixxx database.

Commands never open the database themselves: they ask the `Context` for a
connection, which takes care of the safety steps (Mixxx must be closed, a
backup is taken before every write, and a failed command changes nothing).
"""

import logging
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from mixxx_db_tools import backups
from mixxx_db_tools.errors import ToolError

logger = logging.getLogger(__name__)

DEFAULT_PATH = Path.home() / ".mixxx" / "mixxxdb.sqlite"


# On NixOS `mixxx` is a wrapper that runs `.mixxx-wrapped`.
MIXXX_PROCESS_NAMES = {"mixxx", ".mixxx-wrapped"}


def mixxx_running():
    for comm in Path("/proc").glob("[0-9]*/comm"):
        try:
            if comm.read_text().strip() in MIXXX_PROCESS_NAMES:
                return True
        except OSError:
            continue  # the process exited while we were looking
    return False


def ensure_mixxx_closed():
    # Mixxx keeps its own view of the library in memory and writes it back,
    # so changes made under a running Mixxx get lost or mixed up.
    if mixxx_running():
        raise ToolError("Mixxx is running; close it before changing its database")


@dataclass(frozen=True)
class Context:
    db_path: Path
    backup_dir: Path
    command: str

    def ensure_exists(self):
        if not self.db_path.is_file():
            raise ToolError(f"database not found: {self.db_path}")

    @contextmanager
    def read(self):
        """A read-only connection to the database."""
        self.ensure_exists()
        uri = self.db_path.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            yield db

    @contextmanager
    def modify(self):
        """A connection whose changes are committed only if the block
        finishes without raising.  The database is backed up first."""
        self.ensure_exists()
        ensure_mixxx_closed()
        backup = backups.create(self.db_path, self.backup_dir, self.command)
        # uri=True lets commands ATTACH other databases read-only.
        with closing(sqlite3.connect(self.db_path, uri=True)) as db:
            try:
                yield db
            except BaseException:
                db.rollback()
                backups.mark_failed(backup)
                raise
            logger.info("committing")
            db.commit()

    def restore(self, backup):
        """Replace the database with `backup`, backing up the current one."""
        ensure_mixxx_closed()
        if self.db_path.exists():
            backups.create(self.db_path, self.backup_dir, self.command)
        backups.copy_database(backup, self.db_path)
        logger.info("restored %s from %s", self.db_path, backup)

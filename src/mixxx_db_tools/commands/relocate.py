"""Point library entries whose file is missing to the same track elsewhere.

Mixxx only relinks a moved file during a scan, and only to a file that the
same scan added, so moves it notices late, renamed files, re-tagged files
and changed durations stay broken.  For every entry whose file no longer
exists, this looks among the files that do exist for the same track, by the
rules in `mixxx_db_tools.tracks`: same file name and duration, then same
tags and duration, then similar tags (re-tagged downloads) and duration, and
as a last resort same tags at any duration, which can be another version.

The entry is then pointed at that file and merged with the entry already
there, as `dedup` does: the cues, plays and playlist entries of both are kept.
Entries under a library folder that is not available (e.g. an unplugged
drive) are left alone.
"""

import logging
import os
import sqlite3

from mixxx_db_tools.commands.dedup import merge_at
from mixxx_db_tools.tracks import Index

logger = logging.getLogger(__name__)


def configure(parser):
    pass


def run(ctx, args):
    with ctx.modify() as db:
        db.row_factory = sqlite3.Row
        entries = db.execute('''
          SELECT library.*, track_locations.location AS path
          FROM library JOIN track_locations ON track_locations.id = library.location
        ''').fetchall()
        unavailable = [
            os.path.join(d, '') for d, in db.execute('SELECT directory FROM directories')
            if not os.path.isdir(d)
        ]

        exists = {p: os.path.exists(p) for p in {e["path"] for e in entries}}
        index = Index(e for e in entries if exists[e["path"]])
        missing = [e for e in entries if not exists[e["path"]]]
        skipped = 0
        relocated = []
        for e in missing:
            if any(e["path"].startswith(d) for d in unavailable):
                skipped += 1
                continue
            match = index.find(e)
            if match is None:
                logger.warning("no alternative found for: %s", e["path"])
                continue
            logger.info("relocating: %s\n        to: %s", e["path"], match["path"])
            db.execute('''
              UPDATE library SET location=? WHERE id=?
            ''', (match["location"], e["id"]))
            relocated.append(match["location"])

        for d in unavailable:
            logger.warning("library folder not available: %s", d)
        merged = merge_at(db, relocated)
        logger.info("relocated %d of %d missing entries (%d skipped in "
                    "unavailable folders), merged %d duplicates",
                    len(relocated), len(missing), skipped, merged)

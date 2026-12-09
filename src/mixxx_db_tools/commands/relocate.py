"""Point library entries whose file is missing to the same track elsewhere.

Mixxx only relinks a moved file during a scan, and only to a file that the
same scan added, so moves it notices late, renamed files and changed
durations stay broken.  For every entry whose file no longer exists, this
looks among the files that do exist for:

1. one with the same file name and a duration within a second (or unknown),
   preferring the path that ends most like the old one.  This is the rule
   Mixxx uses, without the same-scan limit.
2. otherwise, an entry with the same artist and title, preferring the one that
   shares the most attributes.  This can be another version of the track.

The entry is then pointed at that file, so two entries share it: run `dedup`
afterwards to merge them.  Entries under a library folder that is not
available (e.g. an unplugged drive) are left alone.
"""

import logging
import os
import sqlite3
from collections import defaultdict

logger = logging.getLogger(__name__)


def configure(parser):
    pass


def run(ctx, args):
    with ctx.modify() as db:
        db.row_factory = sqlite3.Row
        columns = [c["name"] for c in db.execute("PRAGMA table_info(library)")]
        entries = db.execute('''
          SELECT library.*, track_locations.location AS path
          FROM library JOIN track_locations ON track_locations.id = library.location
        ''').fetchall()
        unavailable = [
            os.path.join(d, '') for d, in db.execute('SELECT directory FROM directories')
            if not os.path.isdir(d)
        ]

        exists = {p: os.path.exists(p) for p in {e["path"] for e in entries}}
        by_filename = defaultdict(list)
        by_tags = defaultdict(list)
        for e in entries:
            if exists[e["path"]]:
                by_filename[os.path.basename(e["path"])].append(e)
                if tags(e):
                    by_tags[tags(e)].append(e)

        missing = [e for e in entries if not exists[e["path"]]]
        skipped = relocated = 0
        for e in missing:
            if any(e["path"].startswith(d) for d in unavailable):
                skipped += 1
                continue
            match = (same_file(e, by_filename[os.path.basename(e["path"])])
                     or same_tags(e, by_tags[tags(e)] if tags(e) else [], columns))
            if match is None:
                logger.warning("no alternative found for: %s", e["path"])
                continue
            logger.info("relocating: %s\n        to: %s", e["path"], match["path"])
            db.execute('''
              UPDATE library SET location=? WHERE id=?
            ''', (match["location"], e["id"]))
            relocated += 1

        for d in unavailable:
            logger.warning("library folder not available: %s", d)
        logger.info("relocated %d of %d missing entries (%d skipped in "
                    "unavailable folders)", relocated, len(missing), skipped)
        if relocated:
            logger.info("run `mixxx-db dedup` to merge the entries that now "
                        "share a file")


def tags(entry):
    if entry["artist"] and entry["title"]:
        return entry["artist"].casefold(), entry["title"].casefold()
    return None


def same_file(entry, candidates):
    def close(a, b):
        return not a or not b or abs(a - b) < 1

    def suffix_match(path):
        return len(os.path.commonprefix([path[::-1], entry["path"][::-1]]))

    candidates = [c for c in candidates if close(c["duration"], entry["duration"])]
    return max(candidates, key=lambda c: suffix_match(c["path"]), default=None)


def same_tags(entry, candidates, columns):
    def shared(c):
        return sum(entry[k] == c[k] for k in columns)

    return max(candidates, key=shared, default=None)

"""Point library entries whose file is missing to the same track elsewhere.

Mixxx only relinks a moved file during a scan, and only to a file that the
same scan added, so moves it notices late, renamed files and changed
durations stay broken.  For every entry whose file no longer exists, this
looks among the files that do exist for:

1. one with the same file name and a duration within a second (or unknown),
   preferring the path that ends most like the old one.  This is the rule
   Mixxx uses, without the same-scan limit.
2. otherwise, an entry with the same artist and title and a duration within
   a second, preferring the one that shares the most attributes.
3. otherwise, an entry with a duration within a second and similar tags, as
   in re-tagged downloads: the same artist names in any order, ignoring a
   leading track number and joiners ("1. Aasco x DJ Illaminara" vs "Aasco,
   DJ ILLAMINARA"), and the same title ignoring a leading "artist - " and a
   "feat. ..." part ("Crawler" vs "Brtinzz - Crawler", "Lavender" vs
   "Lavender (feat. Tony Castrati)").  Case and punctuation never matter.
4. otherwise, an entry with the same artist and title whatever its duration.
   This can be another version of the track.

The entry is then pointed at that file, so two entries share it: run `dedup`
afterwards to merge them.  Entries under a library folder that is not
available (e.g. an unplugged drive) are left alone.
"""

import logging
import os
import re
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
        by_artist = defaultdict(list)
        for e in entries:
            if exists[e["path"]]:
                by_filename[os.path.basename(e["path"])].append(e)
                if tags(e):
                    by_tags[tags(e)].append(e)
                    by_artist[artist_names(e)].append(e)

        missing = [e for e in entries if not exists[e["path"]]]
        skipped = relocated = 0
        for e in missing:
            if any(e["path"].startswith(d) for d in unavailable):
                skipped += 1
                continue
            same = by_tags[tags(e)] if tags(e) else []
            match = (same_file(e, by_filename[os.path.basename(e["path"])])
                     or same_tags(e, [c for c in same if close(c, e)], columns)
                     or similar_tags(e, by_artist[artist_names(e)] if tags(e) else [])
                     or same_tags(e, same, columns))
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


def close(a, b):
    """Whether two entries' durations are within a second, or one is unknown."""
    return not a["duration"] or not b["duration"] or abs(a["duration"] - b["duration"]) < 1


def same_file(entry, candidates):
    def suffix_match(path):
        return len(os.path.commonprefix([path[::-1], entry["path"][::-1]]))

    candidates = [c for c in candidates if close(c, entry)]
    return max(candidates, key=lambda c: suffix_match(c["path"]), default=None)


def same_tags(entry, candidates, columns):
    def shared(c):
        return sum(entry[k] == c[k] for k in columns)

    return max(candidates, key=shared, default=None)


def simplify(text):
    """Lowercase words only, without punctuation."""
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


# Words that join artist names: "A x B", "A & B", "A feat. B", "A vs B"...
JOINERS = {"x", "feat", "ft", "featuring", "vs", "and", "with"}


def artist_names(entry):
    """The words of the artist names, in any order, without joiners or a
    leading track number (Mixxx parses "1. Artist - Title" file names)."""
    words = simplify(entry["artist"]).split()
    if words and words[0].isdigit():
        words = words[1:]
    return frozenset(w for w in words if w not in JOINERS)


FEATURING = re.compile(r"[(\[]\s*(feat|ft|featuring)\b[^)\]]*[)\]]|\s(feat|ft|featuring)\b.*$",
                       re.IGNORECASE)


def bare_title(entry):
    artist = simplify(entry["artist"])
    title = simplify(FEATURING.sub("", entry["title"]))
    return title.removeprefix(artist + " ")


def similar_tags(entry, candidates):
    if not entry["duration"]:
        return None
    title = bare_title(entry)
    candidates = [
        c for c in candidates
        if c["duration"] and abs(c["duration"] - entry["duration"]) < 1
        and bare_title(c) == title
    ]
    return min(candidates, key=lambda c: abs(c["duration"] - entry["duration"]), default=None)

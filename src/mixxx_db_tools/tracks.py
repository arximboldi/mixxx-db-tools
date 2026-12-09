"""Telling whether two library entries are the same track.

`relocate` uses this to find where a missing file went, and `audit` to
follow entries that were relocated and merged, so both must agree.  Entries
are mappings (e.g. `sqlite3.Row`) with at least `path`, `artist`, `title`
and `duration`.  In order of preference, two entries are the same track if
they have:

1. the same file name and a duration within a second (or unknown).  This is
   the rule Mixxx uses for moved files.
2. the same artist and title and a duration within a second.
3. similar tags and a duration within a second, as in re-tagged downloads:
   the same artist names in any order, ignoring a leading track number and
   joiners ("1. Aasco x DJ Illaminara" vs "Aasco, DJ ILLAMINARA"), and the
   same title ignoring a leading "artist - " and a "feat. ..." part
   ("Crawler" vs "Brtinzz - Crawler", "Lavender" vs "Lavender (feat. Tony
   Castrati)").  Case and punctuation never matter.
4. the same artist and title whatever the duration.  This can be another
   version of the track, so it is the last resort.
"""

import os
import re
from collections import defaultdict


def close(a, b):
    """Whether two entries' durations are within a second, or one is unknown."""
    return not a["duration"] or not b["duration"] or abs(a["duration"] - b["duration"]) < 1


def tags(entry):
    if entry["artist"] and entry["title"]:
        return entry["artist"].casefold(), entry["title"].casefold()
    return None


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


def same_file(a, b):
    return (bool(a["path"]) and bool(b["path"]) and close(a, b)
            and os.path.basename(a["path"]) == os.path.basename(b["path"]))


def same_tags(a, b):
    return tags(a) is not None and tags(a) == tags(b)


def similar_tags(a, b):
    return (tags(a) is not None and tags(b) is not None
            and bool(a["duration"]) and bool(b["duration"]) and close(a, b)
            and artist_names(a) == artist_names(b) and bare_title(a) == bare_title(b))


def same_track(a, b):
    """Whether `a` and `b` are the same track by any of the rules."""
    return same_file(a, b) or same_tags(a, b) or similar_tags(a, b)


class Index:
    """Entries indexed to find the one that is the same track as another."""

    def __init__(self, entries):
        self.by_filename = defaultdict(list)
        self.by_tags = defaultdict(list)
        self.by_artist = defaultdict(list)
        for e in entries:
            if e["path"]:
                self.by_filename[os.path.basename(e["path"])].append(e)
            if tags(e):
                self.by_tags[tags(e)].append(e)
                self.by_artist[artist_names(e)].append(e)

    def find(self, entry):
        """The entry that is the same track as `entry` by the first rule
        that finds one, or None.  Among several, prefer the path that ends
        most alike (rule 1), the most attributes in common (2 and 4) or the
        nearest duration (3)."""
        def suffix_match(c):
            return len(os.path.commonprefix([c["path"][::-1], entry["path"][::-1]]))

        def shared(c):
            return sum(entry[k] == c[k] for k in entry.keys() if k in c.keys())

        def nearest(c):
            return -abs(c["duration"] - entry["duration"])

        same = self.by_tags[tags(entry)] if tags(entry) else []
        names = self.by_artist[artist_names(entry)] if tags(entry) else []
        filename = os.path.basename(entry["path"]) if entry["path"] else None
        for candidates, best in (
            ([c for c in self.by_filename.get(filename, []) if same_file(entry, c)], suffix_match),
            ([c for c in same if close(entry, c)], shared),
            ([c for c in names if similar_tags(entry, c)], nearest),
            (same, shared),
        ):
            if candidates:
                return max(candidates, key=best)
        return None

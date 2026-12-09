"""Check that nothing was lost since a backup.

Compares the database with a backup and reports playlist entries, crate
entries, cues, play counts, ratings, BPMs and keys that the backup has and the
database lost, and files that were found then but are missing now.  Exits with
an error if it finds any.  The database is only read.

Entries are followed across merges and relocations: an entry of the backup
is the entry with the same id now or, if that is gone, the one at the same
file, then with the same file name and duration, then with the same artist,
title and duration (within a second).
"""

import collections
import os
import sqlite3
from contextlib import closing

from mixxx_db_tools import backups
from mixxx_db_tools.commands.dedup import cue_slot
from mixxx_db_tools.errors import ToolError

PLAYLIST_KINDS = {0: "playlist", 1: "auto dj", 2: "history"}


def configure(parser):
    parser.add_argument(
        "backup", nargs="?",
        help="a number from `mixxx-db backups` or a path (default: the newest backup)",
    )


def run(ctx, args):
    source = backups.resolve(ctx.db_path, ctx.backup_dir, args.backup)
    print(f"comparing {ctx.db_path}\n     with {source}")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as b:
        before = Snapshot(b)
    with ctx.read() as db:
        after = Snapshot(db)
    report = Report()
    compare(before, after, report)
    report.summary()
    if report.problems:
        raise ToolError(f"{sum(report.problems.values())} possible losses found")


class Snapshot:
    def __init__(self, db):
        db.row_factory = sqlite3.Row
        self.tracks = {r["id"]: r for r in db.execute('''
          SELECT l.id, l.artist, l.title, l.duration, l.timesplayed, l.rating,
                 l.bpm, l.key, t.location AS path
          FROM library l LEFT JOIN track_locations t ON t.id = l.location''')}
        self.playlists = {r["id"]: r for r in db.execute(
            'SELECT id, name, hidden FROM Playlists')}
        self.playlist_tracks = collections.defaultdict(dict)
        for r in db.execute('SELECT playlist_id, position, track_id FROM PlaylistTracks'):
            self.playlist_tracks[r["playlist_id"]][r["position"]] = r["track_id"]
        self.crates = {r["id"]: r["name"] for r in db.execute('SELECT id, name FROM crates')}
        self.crate_tracks = collections.defaultdict(set)
        for r in db.execute('SELECT crate_id, track_id FROM crate_tracks'):
            self.crate_tracks[r["crate_id"]].add(r["track_id"])
        self.cues = collections.defaultdict(list)
        for r in db.execute('SELECT track_id, type, position, length, hotcue FROM cues'):
            self.cues[r["track_id"]].append(r)

        self.by_path = collections.defaultdict(list)
        self.by_filename = collections.defaultdict(list)
        self.by_tags = collections.defaultdict(list)
        for t in self.tracks.values():
            if t["path"]:
                self.by_path[t["path"]].append(t)
                self.by_filename[os.path.basename(t["path"])].append(t)
            if t["artist"] and t["title"]:
                self.by_tags[tags(t)].append(t)


def tags(t):
    return t["artist"].casefold(), t["title"].casefold()


def close_duration(a, b):
    return not a["duration"] or not b["duration"] or abs(a["duration"] - b["duration"]) < 1


def describe(t):
    return f'{t["artist"]} - {t["title"]}' if t else "<no library entry>"


class Report:
    SHOWN = 20

    def __init__(self):
        self.problems = collections.Counter()

    def problem(self, kind, message):
        self.problems[kind] += 1
        if self.problems[kind] <= self.SHOWN:
            print(f"  {kind}: {message}")

    def summary(self):
        print("== summary")
        for kind, n in sorted(self.problems.items()):
            more = f" ({n - self.SHOWN} not shown)" if n > self.SHOWN else ""
            print(f"  {kind}: {n}{more}")
        if not self.problems:
            print("  nothing lost")


def same_track(old, new):
    """Whether `new` may be what entry `old` of the backup became."""
    if new is None:
        return False
    if new["id"] == old["id"] or (new["path"] and new["path"] == old["path"]):
        return True
    if not close_duration(old, new):
        return False
    if new["path"] and old["path"] and \
            os.path.basename(new["path"]) == os.path.basename(old["path"]):
        return True
    return bool(old["artist"] and old["title"] and new["artist"] and new["title"]
                and tags(old) == tags(new))


def compare(before, after, report):
    checked = {}

    def exists(t):
        if t is None or not t["path"]:
            return False
        if t["path"] not in checked:
            checked[t["path"]] = os.path.exists(t["path"])
        return checked[t["path"]]

    print("== library")
    print(f"  entries: {len(before.tracks)} -> {len(after.tracks)}")
    missing_before = sum(not exists(t) for t in before.tracks.values())
    missing_after = sum(not exists(t) for t in after.tracks.values())
    print(f"  entries whose file is missing: {missing_before} -> {missing_after}")
    plays_before = sum(t["timesplayed"] or 0 for t in before.tracks.values())
    plays_after = sum(t["timesplayed"] or 0 for t in after.tracks.values())
    print(f"  total plays: {plays_before} -> {plays_after}")

    print("== playlists")
    print(f"  playlists: {len(before.playlists)} -> {len(after.playlists)}")
    for pid, p in before.playlists.items():
        name = f'{PLAYLIST_KINDS.get(p["hidden"], p["hidden"])} "{p["name"]}"'
        if pid not in after.playlists:
            report.problem("playlist removed", name)
            continue
        now = after.playlist_tracks[pid]
        for pos, tid in sorted(before.playlist_tracks[pid].items()):
            old = before.tracks.get(tid)
            if old is None:
                continue  # already pointed at no entry in the backup
            where = f"{name} #{pos}: {describe(old)}"
            if pos not in now:
                report.problem("playlist entry removed", where)
                continue
            new = after.tracks.get(now[pos])
            if not same_track(old, new):
                report.problem("playlist entry changed", f"{where} -> {describe(new)}")
            elif exists(old) and not exists(new):
                report.problem("playlist file lost", f'{where}: {new["path"]}')

    print("== crates")
    print(f"  crates: {len(before.crates)} -> {len(after.crates)}")
    for cid, name in before.crates.items():
        if cid not in after.crates:
            report.problem("crate removed", name)
            continue
        now = [after.tracks.get(t) for t in after.crate_tracks[cid]]
        for tid in before.crate_tracks[cid]:
            old = before.tracks.get(tid)
            if old is not None and not any(same_track(old, new) for new in now):
                report.problem("crate entry lost", f"{name}: {describe(before.tracks.get(tid))}")

    print("== tracks")
    for tid, old in before.tracks.items():
        cues = before.cues.get(tid, [])
        valuable = cues or old["timesplayed"] or old["rating"]
        succ = find_successor(old, after)
        if succ is None:
            if valuable:
                report.problem("entry with cues or plays gone", f'{describe(old)}: {old["path"]}')
            continue
        if (succ["timesplayed"] or 0) < (old["timesplayed"] or 0):
            report.problem("plays lost", f'{describe(old)}: {old["timesplayed"]} -> {succ["timesplayed"]}')
        if (succ["rating"] or 0) < (old["rating"] or 0):
            report.problem("rating lost", f'{describe(old)}: {old["rating"]} -> {succ["rating"]}')
        if old["bpm"] and not succ["bpm"]:
            report.problem("bpm lost", describe(old))
        if old["key"] and not succ["key"]:
            report.problem("key lost", describe(old))
        now_cues = after.cues.get(succ["id"], [])
        slots = {cue_slot(c["type"], c["hotcue"]) for c in now_cues}
        exact = {(c["type"], c["position"], c["length"]) for c in now_cues}
        for c in cues:
            slot = cue_slot(c["type"], c["hotcue"])
            kept = slot in slots if slot else (c["type"], c["position"], c["length"]) in exact
            if not kept:
                report.problem("cue lost", f'{describe(old)}: type {c["type"]} at {c["position"]}')


def find_successor(old, after):
    if old is None:
        return None
    same = after.tracks.get(old["id"])
    if same is not None:
        return same
    for candidates in (
        after.by_path.get(old["path"], []),
        [t for t in after.by_filename.get(os.path.basename(old["path"] or ""), [])
         if close_duration(t, old)],
        [t for t in after.by_tags.get(tags(old), []) if close_duration(t, old)]
        if old["artist"] and old["title"] else [],
    ):
        if candidates:
            # prefer the entry that was kept on a merge: the most played one
            return max(candidates, key=lambda t: t["timesplayed"] or 0)
    return None

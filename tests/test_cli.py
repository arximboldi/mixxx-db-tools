import shutil
import sqlite3
import subprocess
import time
from contextlib import closing

import pytest

from mixxx_db_tools import backups, cli, database
from mixxx_db_tools.commands import dedup, repath

SCHEMA = '''
CREATE TABLE track_locations (id INTEGER PRIMARY KEY, location TEXT, fs_deleted INTEGER DEFAULT 0);
CREATE TABLE library (id INTEGER PRIMARY KEY, location INTEGER, artist TEXT, title TEXT,
                      bpm REAL DEFAULT 0, cuepoint REAL DEFAULT 0,
                      timesplayed INTEGER DEFAULT 0, rating INTEGER DEFAULT 0,
                      duration REAL DEFAULT 0, key TEXT);
CREATE TABLE directories (directory TEXT UNIQUE);
CREATE TABLE Playlists (id INTEGER PRIMARY KEY, name TEXT, position INTEGER, hidden INTEGER DEFAULT 0,
                        date_created TEXT, date_modified TEXT);
CREATE TABLE PlaylistTracks (id INTEGER PRIMARY KEY, playlist_id INTEGER, track_id INTEGER,
                             position INTEGER, pl_datetime_added TEXT);
CREATE TABLE crates (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE crate_tracks (crate_id INTEGER, track_id INTEGER);
CREATE TABLE cues (id INTEGER PRIMARY KEY, track_id INTEGER, type INTEGER DEFAULT 0,
                   position INTEGER DEFAULT -1, length INTEGER DEFAULT 0,
                   hotcue INTEGER DEFAULT -1, label TEXT DEFAULT '');
CREATE TABLE track_analysis (id INTEGER PRIMARY KEY, track_id INTEGER);

INSERT INTO track_locations VALUES (1, '/music/kept.flac', 0), (2, '/music/gone.flac', 1);
INSERT INTO library (id, location, artist, title, bpm, cuepoint, timesplayed, rating) VALUES (10, 1, 'A', 'Kept', 120.0, 0, 3, 0),
                           (11, 1, 'A', 'Kept', 119.7, 5, 1, 4);
INSERT INTO Playlists VALUES (1, 'set', 0, 0, NULL, NULL);
INSERT INTO PlaylistTracks VALUES (1, 1, 11, 1, NULL);
'''


real_mixxx_running = database.mixxx_running


@pytest.fixture(autouse=True)
def mixxx_closed(monkeypatch):
    monkeypatch.setattr(database, "mixxx_running", lambda: False)


def make_db(path):
    with closing(sqlite3.connect(path)) as con:
        con.executescript(SCHEMA)
    return path


@pytest.fixture
def db(tmp_path):
    return make_db(tmp_path / "mixxxdb.sqlite")


@pytest.fixture
def mixxx_db(db, tmp_path):
    backup_dir = tmp_path / "backups"

    def run(*argv):
        return cli.main(["--db", str(db), "--backup-dir", str(backup_dir), *argv])

    run.backup_dir = backup_dir
    run.backups = lambda: backups.list_all(db, backup_dir)[::-1]  # oldest first
    return run


def query(path, sql):
    with closing(sqlite3.connect(path)) as con:
        return con.execute(sql).fetchall()


def test_command_changes_db_in_place_after_backing_it_up(db, mixxx_db):
    assert mixxx_db("forget") == 0

    assert query(db, "SELECT id FROM track_locations") == [(1,)]
    [backup] = mixxx_db.backups()
    assert "forget" in backup.name
    assert query(backup, "SELECT id FROM track_locations") == [(1,), (2,)]


def test_every_command_keeps_a_new_backup(mixxx_db):
    for _ in range(3):
        assert mixxx_db("forget") == 0
    assert len(mixxx_db.backups()) == 3


def test_restore_brings_back_newest_backup_and_can_be_undone(db, mixxx_db):
    mixxx_db("forget")
    assert mixxx_db("restore") == 0
    assert query(db, "SELECT id FROM track_locations") == [(1,), (2,)]

    # the restore saved the state it replaced, so restoring again undoes it
    assert mixxx_db("restore") == 0
    assert query(db, "SELECT id FROM track_locations") == [(1,)]
    assert len(mixxx_db.backups()) == 3


def test_restore_by_number(db, mixxx_db):
    mixxx_db("forget")  # saves the original db, later backup number 2
    mixxx_db("dedup")   # saves the db after forget, backup number 1
    assert mixxx_db("restore", "2") == 0
    assert query(db, "SELECT id FROM track_locations") == [(1,), (2,)]
    assert query(db, "SELECT id FROM library") == [(10,), (11,)]


def test_restore_unknown_backup_fails_without_changes(db, mixxx_db):
    assert mixxx_db("restore", "1") == 1
    assert not mixxx_db.backup_dir.exists()


def test_failed_command_leaves_db_unchanged(db, mixxx_db, monkeypatch):
    def merge_then_fail(con, location):
        con.execute("DELETE FROM library")
        raise RuntimeError("boom")

    monkeypatch.setattr(dedup, "merge", merge_then_fail)
    with pytest.raises(RuntimeError):
        mixxx_db("dedup")
    assert query(db, "SELECT COUNT(*) FROM library") == [(2,)]
    [backup] = mixxx_db.backups()
    assert backup.name.endswith(".dedup.failed.sqlite")


def test_backups_sort_newest_first_within_one_second(db, tmp_path):
    made = [backups.create(db, tmp_path / "b", label) for label in "zyx"]
    assert backups.list_all(db, tmp_path / "b") == made[::-1]


def test_refuses_to_write_while_mixxx_runs(db, mixxx_db, monkeypatch):
    monkeypatch.setattr(database, "mixxx_running", lambda: True)
    assert mixxx_db("forget") == 1
    assert mixxx_db("restore") == 1
    assert query(db, "SELECT COUNT(*) FROM track_locations") == [(2,)]
    assert not mixxx_db.backup_dir.exists()


def test_dedup_keeps_the_entry_in_playlists_and_merges_the_rest(db, mixxx_db):
    assert mixxx_db("dedup") == 0
    assert query(db, "SELECT id, cuepoint, bpm, timesplayed, rating FROM library") == [
        (11, 5, 120.0, 4, 4)
    ]
    assert query(db, "SELECT track_id FROM PlaylistTracks") == [(11,)]


def test_dedup_keeps_one_cue_per_slot(db, mixxx_db):
    # Entry 11 is kept (it is in a playlist); 10 is merged into it.
    with closing(sqlite3.connect(db)) as con:
        con.executescript('''
          INSERT INTO cues (track_id, type, position, hotcue) VALUES
            (11, 2, 100, -1),   -- main cue
            (11, 1, 200, 0),    -- hotcue 1
            (10, 2, 999, -1),   -- main cue: kept entry has one, dropped
            (10, 1, 300, 0),    -- hotcue 1: taken, dropped
            (10, 1, 400, 1),    -- hotcue 2: free, moved
            (10, 4, 500, -1);   -- loop without hotcue: moved
        ''')
        con.commit()
    assert mixxx_db("dedup") == 0
    assert query(db, "SELECT track_id, type, position, hotcue FROM cues ORDER BY position") == [
        (11, 2, 100, -1), (11, 1, 200, 0), (11, 1, 400, 1), (11, 4, 500, -1),
    ]


def test_backups_default_to_xdg_state(db, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert cli.main(["--db", str(db), "backup"]) == 0
    assert cli.main(["--db", str(db), "backups"]) == 0
    out = capsys.readouterr().out
    assert str(tmp_path / "state" / "mixxx-db-tools" / "backups") in out
    assert "manual" in out


def test_export_then_reimport_round_trip(db, mixxx_db, tmp_path):
    track = tmp_path / "kept.flac"
    track.write_bytes(b"audio")
    with closing(sqlite3.connect(db)) as con:
        con.execute("UPDATE track_locations SET location=? WHERE id=1", (str(track),))
        con.commit()

    out = tmp_path / "export"
    assert mixxx_db("export", "--to", str(out)) == 0
    [exported] = (out / "tracks").iterdir()
    assert exported.name == "A__Kept__119.7__11.flac"
    assert exported.read_bytes() == b"audio"
    assert "File1=../tracks/A__Kept__119.7__11.flac" in (out / "playlists" / "set.pls").read_text()
    # export only reads the database
    assert not mixxx_db.backup_dir.exists()

    playlist = tmp_path / "from-rekordbox.m3u8"
    playlist.write_text(f"#EXTM3U\n#EXTINF:300,A - Kept\n{exported}\n")
    assert mixxx_db("reimport", str(playlist)) == 0
    assert query(db, '''
      SELECT name, track_id, PlaylistTracks.position FROM Playlists
      JOIN PlaylistTracks ON playlist_id = Playlists.id
      WHERE name = 'from-rekordbox'
    ''') == [("from-rekordbox", 11, 1)]


def test_backups_of_other_databases_are_kept_apart(db, mixxx_db, tmp_path):
    for other in [tmp_path / "mixxxdb.fixed.sqlite", tmp_path / "copy" / "mixxxdb.sqlite"]:
        other.parent.mkdir(exist_ok=True)
        make_db(other)
        assert cli.main(["--db", str(other), "--backup-dir", str(mixxx_db.backup_dir), "forget"]) == 0
    assert mixxx_db.backups() == []
    assert mixxx_db("restore") == 1


def test_relative_paths(db, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--db", "mixxxdb.sqlite", "--backup-dir", "b", "forget"]) == 0
    [backup] = backups.list_all(db, tmp_path / "b")
    assert cli.main(["--db", "mixxxdb.sqlite", "--backup-dir", "b",
                     "restore", str(backup.relative_to(tmp_path))]) == 0
    assert query(db, "SELECT COUNT(*) FROM track_locations") == [(2,)]


@pytest.mark.parametrize("name", ["mixxx", ".mixxx-wrapped"])
def test_detects_running_mixxx(tmp_path, name):
    sleep = shutil.which("sleep")
    if sleep is None:
        pytest.skip("no sleep binary")
    fake = tmp_path / name
    fake.symlink_to(sleep)
    proc = subprocess.Popen([fake, "30"])
    try:
        deadline = time.monotonic() + 5
        while not real_mixxx_running() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert real_mixxx_running()
    finally:
        proc.kill()
        proc.wait()


def test_repath_reports_each_unmovable_file_once(db, mixxx_db, monkeypatch, caplog):
    monkeypatch.setattr(repath, "TRANSFORMS", [("/old", "/new/2024"), ("/old", "/new/2025")])
    with closing(sqlite3.connect(db)) as con:
        con.executescript('''
          INSERT INTO track_locations VALUES (3, '/old/moved.flac', 0),
                                             (4, '/new/2025/moved.flac', 0),
                                             (5, '/old/lost.flac', 0);
          INSERT INTO library (id, location, artist, title, bpm, cuepoint, timesplayed, rating) VALUES (12, 3, 'B', 'Moved', 0, 0, 0, 0),
                                     (13, 5, 'C', 'Lost', 0, 0, 0, 0);
        ''')
        con.commit()

    with caplog.at_level("INFO"):
        assert mixxx_db("repath") == 0

    assert query(db, "SELECT location FROM library WHERE id = 12") == [(4,)]
    assert [r.getMessage() for r in caplog.records if "no replacement" in r.getMessage()] == [
        "no replacement for: /old/lost.flac",
        "1 missing files have no replacement",
    ]


@pytest.fixture
def library(db, tmp_path):
    """Add an entry for a file under `tmp_path`, created unless `exists` is false."""
    def add(id, path, artist="X", title=None, duration=300.0, exists=True, plays=0):
        path = tmp_path / path
        if exists:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"audio")
        with closing(sqlite3.connect(db)) as con:
            con.execute("INSERT INTO track_locations VALUES (?, ?, 0)", (id, str(path)))
            con.execute("""INSERT INTO library (id, location, artist, title, duration, timesplayed)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (id, id, artist, title or f"T{id}", duration, plays))
            con.commit()
    return add


def entries_at(db, path):
    """(id, plays) of the entries at `path`."""
    return query(db, f"""SELECT library.id, timesplayed FROM library
                         JOIN track_locations ON track_locations.id = library.location
                         WHERE track_locations.location = '{path}'""")


def location_of(db, id):
    [(path,)] = query(db, f"""SELECT track_locations.location FROM library
                              JOIN track_locations ON track_locations.id = library.location
                              WHERE library.id = {id}""")
    return path


def test_relocate_finds_moved_file_by_name_and_duration(db, mixxx_db, library, tmp_path):
    library(20, "old/a/song.flac", exists=False, plays=1)
    library(21, "new/b/song.flac", title="other tags")
    library(22, "new/a/song.flac", title="other tags")        # path ends most alike
    library(23, "new/c/a/song.flac", duration=250.0)          # different duration
    assert mixxx_db("relocate") == 0
    assert entries_at(db, tmp_path / "new/a/song.flac") == [(20, 1)]


def test_relocate_falls_back_to_artist_and_title(db, mixxx_db, library, tmp_path):
    library(30, "old/Song.flac", artist="DJ", title="Song", exists=False, plays=1)
    library(31, "elsewhere/song-missing.flac", artist="dj", title="SONG", exists=False)
    library(32, "renamed/01 song.mp3", artist="dj", title="song")
    assert mixxx_db("relocate") == 0
    assert entries_at(db, tmp_path / "renamed/01 song.mp3") == [(30, 1)]


def test_relocate_leaves_unavailable_folders_alone(db, mixxx_db, library, tmp_path):
    with closing(sqlite3.connect(db)) as con:
        con.execute("INSERT INTO directories VALUES (?)", (str(tmp_path / "drive"),))
        con.commit()
    library(40, "drive/song.flac", exists=False)
    library(41, "local/song.flac")
    assert mixxx_db("relocate") == 0
    assert location_of(db, 40) == str(tmp_path / "drive/song.flac")


def test_audit_finds_nothing_lost_after_dedup(db, mixxx_db, capsys):
    with closing(sqlite3.connect(db)) as con:
        con.execute("INSERT INTO cues (track_id, type, position, hotcue) VALUES (10, 1, 300, 0)")
        con.commit()
    assert mixxx_db("dedup") == 0
    assert mixxx_db("audit") == 0
    assert "nothing lost" in capsys.readouterr().out


def test_audit_reports_losses(db, mixxx_db, capsys):
    with closing(sqlite3.connect(db)) as con:
        con.execute("INSERT INTO cues (track_id, type, position, hotcue) VALUES (11, 1, 300, 0)")
        con.commit()
    assert mixxx_db("backup") == 0
    with closing(sqlite3.connect(db)) as con:
        con.executescript('''
          DELETE FROM cues;
          DELETE FROM PlaylistTracks;
          UPDATE library SET timesplayed = 0, rating = 0;
        ''')
        con.commit()
    assert mixxx_db("audit") == 1
    out = capsys.readouterr().out
    for kind in ["playlist entry removed", "cue lost", "plays lost", "rating lost"]:
        assert f"  {kind}: " in out.split("== summary")[1], kind


def test_relocate_matches_retagged_titles(db, mixxx_db, library, tmp_path):
    library(50, "old/1. Crawler (Original Mix).mp3", artist="Brtinzz",
            title="Crawler (Original Mix)", duration=322.5, exists=False, plays=1)
    library(51, "new/01 Brtinzz - Crawler (Original Mix).flac", artist="BRTINZZ",
            title="Brtinzz - Crawler (Original mix)", duration=322.4)
    library(52, "new/06 Brtinzz - Crawler (Luis Miranda Remix).flac", artist="Brtinzz",
            title="Brtinzz - Crawler (Luis Miranda Remix)", duration=322.5)
    library(53, "other/Crawler (Original Mix) edit.flac", artist="Brtinzz",
            title="Crawler (Original Mix)", duration=200.0)
    assert mixxx_db("relocate") == 0
    assert entries_at(db, tmp_path / "new/01 Brtinzz - Crawler (Original Mix).flac") == [(50, 1)]


@pytest.mark.parametrize("old, new", [
    (("1. Aasco x DJ Illaminara", "The Hunt"), ("Aasco, DJ ILLAMINARA", "The Hunt")),
    (("Massa Nera", "Lavender"), ("MASSA NERA", "Lavender (feat. Tony Castrati)")),
    (("Massa Nera", "Lavender ft. Tony"), ("Massa Nera", "Lavender")),
])
def test_relocate_matches_similar_tags(db, mixxx_db, library, tmp_path, old, new):
    library(60, "old/track.wav", artist=old[0], title=old[1], duration=215.29, exists=False,
            plays=1)
    library(61, "new/renamed.flac", artist=new[0], title=new[1], duration=215.3)
    library(62, "new/other.flac", artist="DJ Illaminara", title=old[1], duration=215.3)
    assert mixxx_db("relocate") == 0
    assert entries_at(db, tmp_path / "new/renamed.flac") == [(60, 1)]


def test_audit_follows_retagged_tracks_through_relocate_and_dedup(db, mixxx_db, library, capsys):
    library(70, "old/1. Aasco x DJ Illaminara - The Hunt.wav", artist="1. Aasco x DJ Illaminara",
            title="The Hunt", duration=215.29, exists=False)
    library(71, "new/01 Aasco, DJ ILLAMINARA - The Hunt.flac", artist="Aasco, DJ ILLAMINARA",
            title="The Hunt", duration=215.3)
    with closing(sqlite3.connect(db)) as con:
        con.execute("INSERT INTO cues (track_id, type, position, hotcue) VALUES (70, 1, 300, 0)")
        con.execute("UPDATE library SET timesplayed = 2 WHERE id = 70")
        # the new entry is in playlists, so dedup keeps it and drops the old one
        con.execute("INSERT INTO PlaylistTracks (playlist_id, track_id, position) VALUES (1, 71, 2)")
        con.commit()
    assert mixxx_db("backup") == 0
    assert mixxx_db("relocate") == 0
    assert mixxx_db("dedup") == 0
    assert query(db, "SELECT id FROM library WHERE id IN (70, 71)") == [(71,)]
    assert mixxx_db("audit", "3") == 0
    assert "nothing lost" in capsys.readouterr().out


def test_repath_merges_with_the_entry_at_the_new_location(db, mixxx_db, library, monkeypatch, tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    monkeypatch.setattr(repath, "TRANSFORMS", [(str(old), str(new))])
    library(80, "old/song.flac", exists=False, plays=2)   # moved away
    library(81, "new/song.flac")                          # Mixxx's new entry
    with closing(sqlite3.connect(db)) as con:
        con.execute("INSERT INTO cues (track_id, type, position, hotcue) VALUES (80, 1, 300, 0)")
        con.commit()
    assert mixxx_db("repath") == 0
    assert entries_at(db, new / "song.flac") == [(80, 2)]
    assert query(db, "SELECT track_id, hotcue FROM cues") == [(80, 0)]

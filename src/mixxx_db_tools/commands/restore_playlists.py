"""Bring back library entries that playlists reference but that are missing.

The entries, with their locations, analysis and cues, are copied from an
older backup of the database.
"""

import logging
import sqlite3

from mixxx_db_tools import backups

logger = logging.getLogger(__name__)


def configure(parser):
    parser.add_argument(
        "backup",
        help="backup to copy entries from: a number from `mixxx-db backups` or a path",
    )


def run(ctx, args):
    # Resolve before `modify()` takes a new backup, which renumbers them.
    source = backups.resolve(ctx.db_path, ctx.backup_dir, args.backup)
    logger.info("restoring entries from: %s", source)

    with ctx.modify() as db:
        db.row_factory = sqlite3.Row
        db.execute('''
          ATTACH DATABASE ? AS backup
        ''', (source.as_uri() + "?mode=ro",))

        playlists = db.execute('''
          SELECT id, name
          FROM Playlists
          WHERE hidden = 0
        ''').fetchall()

        for pid, name in playlists:
            restore_playlist(db, pid, name)


def restore_file(db, tid):
    row = db.execute('''
      SELECT *
      FROM library
      WHERE id=?
    ''', (tid,)).fetchone()
    if row is not None:
        return  # track is there

    row = db.execute('''
      SELECT *
      FROM backup.library
      WHERE id=?
    ''', (tid,)).fetchone()
    if row is None:
        logger.warning("track %s is not in the backup either", tid)
        return

    logger.info("restoring: %s", tid)

    # copy and fetch from library, assume new version has at least all
    # the attrs that the old version has
    db.execute('''
      INSERT INTO library(''' + ", ".join(row.keys()) + ''')
      SELECT ''' + ", ".join(row.keys()) + ''' FROM backup.library
      WHERE id=?
    ''', (tid,))
    location, = db.execute('''
      SELECT location
      FROM library
      WHERE id=?
    ''', (tid,)).fetchone()

    # copy and fetch location
    db.execute('''
      INSERT INTO track_locations
      SELECT * FROM backup.track_locations
      WHERE id=?
    ''', (location,))
    path_str, = db.execute('''
      SELECT location
      FROM track_locations
      WHERE id=?
    ''', (location,)).fetchone()

    # copy a bunch of other things
    db.execute('''
      REPLACE INTO track_analysis
      SELECT * FROM backup.track_analysis
      WHERE track_id=?
    ''', (tid,))
    db.execute('''
      REPLACE INTO cues
      SELECT * FROM backup.cues
      WHERE track_id=?
    ''', (tid,))

    logger.info("restored: %s", path_str)


def restore_playlist(db, pid, name):
    tracks = db.execute('''
      SELECT track_id, position
      FROM PlaylistTracks
      WHERE playlist_id=?
      ORDER BY position
    ''', (pid,)).fetchall()
    logger.info("restoring playlist: %s", name)

    for row in tracks:
        restore_file(db, row["track_id"])

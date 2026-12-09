"""Replace missing files in playlists with similar library entries.

For every playlist track whose file is gone, look for another entry with the
same artist and title, preferring the one that shares the most attributes.
It is not necessarily the same file.
"""

import logging
import pathlib

logger = logging.getLogger(__name__)


def configure(parser):
    pass


def run(ctx, args):
    with ctx.modify() as db:
        playlists = db.execute('''
          SELECT id, name
          FROM Playlists
          WHERE hidden = 0
        ''').fetchall()

        for pid, name in playlists:
            relocate_playlist(db, pid, name)


def relocate_file(db, tid):
    all_attrs = db.execute('''
      SELECT *
      FROM library
      WHERE id=?
    ''', (tid,)).fetchone()
    if all_attrs is None:
        logger.error("Pretty bad, no track found for ID: %s", tid)
        return

    location, artist, title, bpm = db.execute('''
      SELECT location, artist, title, bpm
      FROM library
      WHERE id=?
    ''', (tid,)).fetchone()
    path_str, = db.execute('''
      SELECT location
      FROM track_locations
      WHERE id=?
    ''', (location,)).fetchone()

    src_file = pathlib.Path(path_str)
    if src_file.exists():
        return

    logger.info("relocating file: %s", path_str)
    matches = db.execute('''
      SELECT *
      FROM library
      WHERE id<>? AND artist LIKE ? AND title LIKE ?
    ''', (tid, artist, title))
    best_match = None
    best_match_rank = 0
    for match in matches:
        logger.debug("considering: %s", match)
        rank = [a == b for a, b in zip(match, all_attrs)].count(True)
        if rank > best_match_rank:
            best_match_rank = rank
            best_match = match

    if not best_match:
        logger.warning("no alternative found for: %s", path_str)
        return

    new_location, = db.execute('''
      SELECT location
      FROM library
      WHERE id=?
    ''', (best_match[0],)).fetchone()
    new_path_str, = db.execute('''
      SELECT location
      FROM track_locations
      WHERE id=?
    ''', (new_location,)).fetchone()

    logger.debug("best match: %s", best_match)
    logger.info("new path: %s", new_path_str)
    db.execute('''
      UPDATE library SET location=? WHERE id=?
    ''', (new_location, tid))


def relocate_playlist(db, pid, name):
    tracks = db.execute('''
      SELECT track_id, position
      FROM PlaylistTracks
      WHERE playlist_id=?
      ORDER BY position
    ''', (pid,)).fetchall()
    logger.info("relocating playlist: %s", name)

    for tid, _ in tracks:
        relocate_file(db, tid)

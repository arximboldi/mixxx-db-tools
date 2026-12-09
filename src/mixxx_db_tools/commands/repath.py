"""Point entries under old folders to the same files in their new folders.

After moving files, Mixxx does not always realize that the old and the new
location are the same file.  For every location under an old prefix whose
counterpart under the new prefix is also in the library, the library entry is
moved to the new location and the old location is dropped.  Run `dedup`
afterwards to merge the resulting duplicates.
"""

import logging
import pathlib

logger = logging.getLogger(__name__)

TRANSFORMS = [
    # Old symlinks
    (
        '/home/raskolnikov/media/mpd/music/alexandria',
        '/media/raskolnikov/alexandria/musica',
    ),
    (
        '/home/raskolnikov/media/mpd/music/hd-alexandria',
        '/media/raskolnikov/alexandria/musica',
    ),
    (
        '/var/lib/mpd/music/hd-raskolnikov',
        '/media/raskolnikov/alexandria/musica',
    ),
    # Moving stuff to new locations...
    (
        '/media/raskolnikov/alexandria/musica',
        '/run/media/raskolnikov/aleph/musica',
    ),
    (
        '/run/media/raskolnikov/alexandria/musica',
        '/run/media/raskolnikov/aleph/musica',
    ),
    (
        '/home/raskolnikov/sync/music/unsorted',
        '/home/raskolnikov/sync/aleph/musica/unsorted/2017',
    ),
    (
        '/home/raskolnikov/sync/music/unsorted',
        '/home/raskolnikov/sync/aleph/musica/unsorted/2018',
    ),
    (
        '/home/raskolnikov/sync/music/unsorted',
        '/home/raskolnikov/sync/aleph/musica/unsorted/2019',
    ),
    (
        '/home/raskolnikov/sync/music/unsorted',
        '/home/raskolnikov/sync/aleph/musica/unsorted/2020',
    ),
    (
        '/home/raskolnikov/sync/music/unsorted',
        '/home/raskolnikov/sync/aleph/musica/unsorted/2021',
    ),
    (
        '/home/raskolnikov/sync/music/unsorted',
        '/home/raskolnikov/sync/aleph/musica/unsorted/2022',
    ),
    (
        '/home/raskolnikov/sync/music/unsorted',
        '/home/raskolnikov/sync/aleph/musica/unsorted/2023',
    ),
    (
        '/home/raskolnikov/sync/music/unsorted',
        '/home/raskolnikov/sync/aleph/musica/unsorted/2024',
    ),
    (
        '/home/raskolnikov/sync/music/unsorted',
        '/home/raskolnikov/sync/aleph/musica/unsorted/2025',
    ),
    (
        '/home/raskolnikov/sync/music/unsorted',
        '/home/raskolnikov/sync/aleph/musica/unsorted/2026',
    ),
]


def configure(parser):
    pass


def run(ctx, args):
    with ctx.modify() as db:
        for old_prefix, new_prefix in TRANSFORMS:
            logger.info("moving %s to %s", old_prefix, new_prefix)
            repath(db, old_prefix, new_prefix)


def repath(db, old_prefix, new_prefix):
    # Fetch everything first: the loop deletes from the table being scanned.
    matches = db.execute('''
      SELECT id, location FROM track_locations WHERE location LIKE ?
    ''', (old_prefix + '%',)).fetchall()

    for id, location in matches:
        new_location = new_prefix + location[len(old_prefix):]
        new_id = db.execute('''
            SELECT id FROM track_locations WHERE location = ?
        ''', (new_location,)).fetchone()
        if new_id:
            new_id, = new_id
            logger.info("moving from %s to %s", location, new_location)
            db.execute('''
              UPDATE library SET location=? WHERE location=?
            ''', (new_id, id))
            db.execute('''
              DELETE FROM track_analysis WHERE track_id=?
            ''', (id,))
            db.execute('''
              DELETE FROM track_locations WHERE id=?
            ''', (id,))
        elif not pathlib.Path(location).exists():
            logger.info("no replacement for: %s", location)

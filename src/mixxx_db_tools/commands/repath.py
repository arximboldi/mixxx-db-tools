"""Point entries under old folders to the same files in their new folders.

After moving files, Mixxx does not always realize that the old and the new
location are the same file.  For every location under an old prefix whose
counterpart under the new prefix is also in the library, the library entry is
moved to the new location and the old location is dropped, and the entry is
merged with the one Mixxx created for the new location, as `dedup` does.

The new locations must already be in the library: rescan it in Mixxx after
moving files and before running this.  Missing files that no rule could move
are listed once at the end.
"""

import logging
import pathlib

from mixxx_db_tools.commands.dedup import merge_at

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
    (
        '/home/raskolnikov/sync/music/',
        '/home/raskolnikov/sync/aleph/musica/',
    ),
    (
        '/home/raskolnikov/sync/music/',
        '/home/raskolnikov/sync/aleph/musica/otros/',
    ),
]


def configure(parser):
    pass


def run(ctx, args):
    with ctx.modify() as db:
        missing = set()
        moved_to = []
        for old_prefix, new_prefix in TRANSFORMS:
            logger.info("moving %s to %s", old_prefix, new_prefix)
            missing |= repath(db, old_prefix, new_prefix, moved_to)

        # Several rules can share an old prefix, so a file one rule misses
        # may be moved by a later one; moved locations are gone from
        # track_locations.
        unresolved = sorted(
            location for location in missing
            if db.execute('''
              SELECT 1 FROM track_locations WHERE location = ?
            ''', (location,)).fetchone()
        )
        for location in unresolved:
            logger.info("no replacement for: %s", location)
        if unresolved:
            logger.warning("%d missing files have no replacement", len(unresolved))
        logger.info("moved %d locations, merged %d duplicates",
                    len(moved_to), merge_at(db, moved_to))


def repath(db, old_prefix, new_prefix, moved_to):
    """Move entries from `old_prefix` to `new_prefix`, adding the new
    location ids to `moved_to`, and return the old locations that are
    missing on disk and have no counterpart."""
    missing = set()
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
            moved_to.append(new_id)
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
            missing.add(location)
    return missing

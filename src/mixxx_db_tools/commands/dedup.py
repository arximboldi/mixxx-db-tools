"""Merge library entries that share the same location.

This happens when a folder in the library contains symlinks to another folder
that is later added directly: Mixxx sometimes takes the files found through
the second path as new, creating two entries for the same location.  It can
also happen after `repath`.  The entry referenced by most playlists (then most
played) is kept, and the others are merged into it.
"""

import logging

from tqdm import tqdm

logger = logging.getLogger(__name__)


def configure(parser):
    pass


def run(ctx, args):
    with ctx.modify() as db:
        logger.info("finding duplicates")
        duplicates = db.execute('''
          SELECT location, COUNT(*) c
          FROM library
          GROUP BY location
          HAVING c > 1
        ''').fetchall()

        logger.info("fixing duplicates")
        for location, _ in tqdm(duplicates):
            merge(db, location)


def merge(db, location):
    res = db.execute('''
      SELECT id, cuepoint, bpm, timesplayed, rating
      FROM library
      WHERE location=?
    ''', (location,)).fetchall()
    get_id          = lambda x: x[0]
    get_cuepoint    = lambda x: x[1]
    get_bpm         = lambda x: x[2]
    get_timesplayed = lambda x: x[3]
    get_rating      = lambda x: x[4]
    get_bpm_error   = lambda x: abs(get_bpm(x) * 2 -
                                    round(get_bpm(x) * 2)) \
                                if get_bpm(x) else 2
    get_in_playlist = lambda x: db.execute('''
      SELECT COUNT(*) FROM PlaylistTracks
      WHERE track_id=?
    ''', (get_id(x),)).fetchone()[0]
    get_rank        = lambda x: (get_in_playlist(x) * 10 +
                                 get_timesplayed(x))

    # point everything at the best entry and remove the others
    best_id = get_id(max(res, key=get_rank))
    logger.info("replacing other ids with: %s", best_id)
    for item in res:
        id = get_id(item)
        if id == best_id:
            continue
        db.execute('''
          UPDATE cues SET track_id=? WHERE track_id=?
        ''', (best_id, id))
        db.execute('''
          UPDATE PlaylistTracks SET track_id=? WHERE track_id=?
        ''', (best_id, id))
        db.execute('''
          UPDATE crate_tracks SET track_id=? WHERE track_id=?
        ''', (best_id, id))
        db.execute('''
          DELETE FROM library WHERE id=?
        ''', (id,))

    # merge the duplicates into the best entry
    db.execute('''
      UPDATE library
      SET cuepoint=?, bpm=?, timesplayed=?, rating=?
      WHERE id=?
    ''', (
        get_cuepoint(max(res, key=get_cuepoint)),
        get_bpm(min(res, key=get_bpm_error)),
        sum(map(get_timesplayed, res)),
        get_rating(max(res, key=get_rating)),
        best_id
    ))

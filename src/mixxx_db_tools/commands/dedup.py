"""Merge library entries that share the same location.

This happens when a folder in the library contains symlinks to another folder
that is later added directly: Mixxx sometimes takes the files found through
the second path as new, creating two entries for the same location.  It can
also happen after `repath`.  The entry referenced by most playlists (then most
played) is kept, and the others are merged into it.

Cues of the merged entries are moved to the kept one, except a hotcue number
or a main, intro, outro or audible-range cue that it already has.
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


def merge_at(db, locations):
    """Merge the entries at each of `locations` (track_locations ids) that has
    more than one, and return how many entries were merged away."""
    merged = 0
    for location in set(locations):
        n, = db.execute('SELECT COUNT(*) FROM library WHERE location=?', (location,)).fetchone()
        if n > 1:
            merge(db, location)
            merged += n - 1
    return merged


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

    # point everything at the best entry and remove the others, going from
    # best to worst so better entries fill missing cues first
    ranked = sorted(res, key=get_rank, reverse=True)
    best_id = get_id(ranked[0])
    logger.info("replacing other ids with: %s", best_id)
    taken = {cue_slot(type, hotcue) for type, hotcue in db.execute('''
      SELECT type, hotcue FROM cues WHERE track_id=?
    ''', (best_id,))}
    for item in ranked[1:]:
        id = get_id(item)
        move_cues(db, id, best_id, taken)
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


# Mixxx cue types that a track has at most one of (src/track/cueinfo.h):
# main cue, intro, outro and the audible range.
SINGLE_CUE_TYPES = {2, 6, 7, 8}


def cue_slot(type, hotcue):
    """What a cue occupies on its track: each hotcue number and each single
    cue type at most once.  None for cues a track can have any number of."""
    if hotcue is not None and hotcue >= 0:
        return ("hotcue", hotcue)
    if type in SINGLE_CUE_TYPES:
        return ("type", type)
    return None


def move_cues(db, src_id, dst_id, taken):
    """Move the cues of `src_id` to `dst_id`, dropping those whose slot is in
    `taken` (the cues `dst_id` already has)."""
    cues = db.execute('''
      SELECT id, type, hotcue FROM cues WHERE track_id=?
    ''', (src_id,)).fetchall()
    for cue_id, type, hotcue in cues:
        slot = cue_slot(type, hotcue)
        if slot is not None and slot in taken:
            db.execute('DELETE FROM cues WHERE id=?', (cue_id,))
        else:
            taken.add(slot)
            db.execute('UPDATE cues SET track_id=? WHERE id=?', (dst_id, cue_id))

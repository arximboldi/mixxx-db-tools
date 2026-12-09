"""Remove files marked as deleted that no playlist or crate references."""


def configure(parser):
    pass


def run(ctx, args):
    with ctx.modify() as db:
        db.execute('''
          DELETE FROM track_locations
          WHERE fs_deleted=1
            AND id NOT IN (SELECT location
                           FROM library
                           WHERE id IN (SELECT track_id FROM PlaylistTracks)
                              OR id IN (SELECT track_id FROM crate_tracks))
        ''')

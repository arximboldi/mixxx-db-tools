"""Import a playlist exported from Rekordbox as a new Mixxx playlist.

The tracks must have been exported with `export` first: each one is found by
the track id at the end of its file name.
"""

import logging
import re
from pathlib import Path

import m3u8

from mixxx_db_tools.errors import ToolError

logger = logging.getLogger(__name__)

ID_REGEX = re.compile(r'.*__(\d*)')


def configure(parser):
    parser.add_argument("playlist", type=Path, help="M3U8 playlist file")


def run(ctx, args):
    if not args.playlist.is_file():
        raise ToolError(f"playlist not found: {args.playlist}")
    playlist = m3u8.load(str(args.playlist))
    playlist_name = args.playlist.stem

    with ctx.modify() as db:
        playlist_id, = db.execute('''
          INSERT INTO Playlists (name, position, date_created, date_modified)
          VALUES (?, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
          RETURNING id
        ''', (playlist_name,)).fetchone()

        logger.info("creating new playlist: %s, with id: %s",
                    playlist_name, playlist_id)

        position = 0
        for item in playlist.segments:
            position += 1
            path = Path(item.uri)
            matches = ID_REGEX.match(path.stem)
            if matches is None:
                logger.warning("could not parse item: %s", path.name)
                continue
            track_id = matches[1]
            data = db.execute('''
              SELECT artist, title
              FROM library
              WHERE id=?
            ''', (track_id,)).fetchone()
            if data is None:
                logger.warning("could not find item: %s", path.name)
                continue
            logger.info("found '%s' - '%s' for: %s", data[0], data[1], path.name)
            db.execute('''
              INSERT INTO PlaylistTracks (playlist_id, track_id, position, pl_datetime_added)
              VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ''', (playlist_id, track_id, position))

"""Replace the database with a backup.

The current database is backed up first, so a restore can be undone with
another restore.
"""

from mixxx_db_tools import backups


def configure(parser):
    parser.add_argument(
        "backup", nargs="?",
        help="a number from `mixxx-db backups` or a path (default: the newest backup)",
    )


def run(ctx, args):
    # Resolve before `restore()` takes a new backup, which renumbers them.
    ctx.restore(backups.resolve(ctx.db_path, ctx.backup_dir, args.backup))

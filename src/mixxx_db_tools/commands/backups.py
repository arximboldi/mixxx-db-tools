"""List backups of the database, newest first."""

from mixxx_db_tools import backups


def configure(parser):
    pass


def run(ctx, args):
    found = backups.list_all(ctx.db_path, ctx.backup_dir)
    if not found:
        print(f"no backups of {ctx.db_path} in {ctx.backup_dir}")
    for i, path in enumerate(found, start=1):
        print(f"{i:4}  {path}")

"""Back up the database now (every command that changes it does this too)."""

import argparse
import re

from mixxx_db_tools import backups


def label(value):
    if not re.fullmatch(r"[\w-]+", value):
        raise argparse.ArgumentTypeError("use only letters, digits, - and _")
    return value


def configure(parser):
    parser.add_argument(
        "--label", type=label, default="manual",
        help="word added to the backup file name (default: manual)",
    )


def run(ctx, args):
    ctx.ensure_exists()
    print(backups.create(ctx.db_path, ctx.backup_dir, args.label))

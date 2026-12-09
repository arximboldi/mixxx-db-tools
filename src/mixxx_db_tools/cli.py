"""The `mixxx-db` command line."""

import argparse
import logging
import sys
from pathlib import Path

from mixxx_db_tools import backups, database
from mixxx_db_tools.commands import COMMANDS
from mixxx_db_tools.errors import ToolError

logger = logging.getLogger(__name__)


def parser():
    p = argparse.ArgumentParser(
        prog="mixxx-db",
        description=(
            "Fix and export the Mixxx library database.  Commands work on the "
            "database in place; every command that changes it first saves a "
            "new backup, which `mixxx-db restore` brings back."
        ),
    )
    p.add_argument(
        "--db", type=Path, default=database.DEFAULT_PATH,
        help=f"Mixxx database (default: {database.DEFAULT_PATH})",
    )
    p.add_argument(
        "--backup-dir", type=Path, default=backups.default_dir(),
        help=f"where backups are kept (default: {backups.default_dir()})",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="log debug output")

    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")
    for name, module in COMMANDS.items():
        doc = module.__doc__.strip()
        cmd = sub.add_parser(
            name,
            help=doc.splitlines()[0],
            description=doc,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        module.configure(cmd)
        cmd.set_defaults(run=module.run)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )
    ctx = database.Context(
        db_path=args.db.expanduser().absolute(),
        backup_dir=args.backup_dir.expanduser().absolute(),
        command=args.command,
    )
    try:
        args.run(ctx, args)
    except ToolError as e:
        logger.error("%s", e)
        return 1
    return 0

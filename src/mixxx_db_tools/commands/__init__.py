"""The subcommands of `mixxx-db`.

Each module has a docstring (its help text), `configure(parser)` to declare
its arguments and `run(ctx, args)` to do the work with a
`mixxx_db_tools.database.Context`.
"""

from mixxx_db_tools.commands import (
    audit,
    backup,
    backups,
    dedup,
    export,
    forget,
    reimport,
    relocate,
    repath,
    restore,
    restore_playlists,
)

COMMANDS = {
    "backup": backup,
    "backups": backups,
    "restore": restore,
    "audit": audit,
    "dedup": dedup,
    "forget": forget,
    "repath": repath,
    "relocate": relocate,
    "restore-playlists": restore_playlists,
    "reimport": reimport,
    "export": export,
}

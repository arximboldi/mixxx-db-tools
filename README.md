Mixxx DB tools
--------------

Personal tools for manipulating the [Mixxx](http://www.mixxx.org/)
library data-base.

## Usage

All tools are subcommands of `mixxx-db`.  Run it from this repo's dev
shell (`nix develop`, or direnv), where it runs the code in the working
tree, or install it with `nix profile install .` / run it with
`nix run . -- <command>`.

```sh
mixxx-db --help            # list commands
mixxx-db dedup             # fix ~/.mixxx/mixxxdb.sqlite in place
mixxx-db backups           # list backups, newest first
mixxx-db restore           # bring back the newest backup
mixxx-db restore 3         # ... or the third newest
mixxx-db audit 5           # check nothing was lost since backup 5
```

Commands work directly on `~/.mixxx/mixxxdb.sqlite`; pass `--db PATH`
to use another database.  Close Mixxx first: commands that change the
database refuse to run while it is open.

Every command that changes the database first saves a copy of it to
`~/.local/state/mixxx-db-tools/backups/<database path>` (change with
`--backup-dir`), named after the time (UTC) and the command, e.g.
`2026-12-09T14-03-22Z.dedup.sqlite`.  Backups are never deleted.  A
command that fails leaves the database untouched, and its backup is
renamed to `….dedup.failed.sqlite`.  `restore` also
backs up the database it replaces, so a restore can be undone with
another `restore`.

---

> MIT License
>
> Copyright (c) 2018-present, Juan Pedro Bolivar Puente
>
> Permission is hereby granted, free of charge, to any person
> obtaining a copy of this software and associated documentation files
> (the "Software"), to deal in the Software without restriction,
> including without limitation the rights to use, copy, modify, merge,
> publish, distribute, sublicense, and/or sell copies of the Software,
> and to permit persons to whom the Software is furnished to do so,
> subject to the following conditions:
>
> The above copyright notice and this permission notice shall be
> included in all copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
> EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
> MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
> NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS
> BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN
> ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
> CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

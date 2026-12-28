"""
src/opensak/mcp_server/databases.py — how the MCP tools reach a database.

An MCP client keeps `opensak mcp` running for its whole session, often while
OpenSAK itself is open on the same database and holds its lock
(opensak.db.lock). So the server holds no lock and no open connection
between calls:

* reading() opens the database file read-only (SQLite's mode=ro) for one
  call and closes it again. The databases run in WAL mode, so this reader
  neither blocks OpenSAK nor sees a half-written import, and it cannot
  write — not even through a saved filter's Where clause. It takes no lock,
  so it works while the database is open in OpenSAK. The companion database
  (custom fields) is not attached; a saved filter on a custom field fails
  with an error the model sees.
* writing() takes the database's lock for one call, opens it as the
  headless commands do (opensak.cli.common) and makes it the active
  database of this process for that call. While OpenSAK has the database
  open the lock is refused, and the tool says so.

A database whose schema is older than this OpenSAK must be updated before
it can be read; reading() never does that itself (it would write) and asks
for the database to be opened in OpenSAK once.

Only databases in OpenSAK's database list, or the one given with --db, can
be used: a tool can't point the server at another file.
"""

from __future__ import annotations

import contextlib
import io
import logging
import sqlite3
from pathlib import Path
from typing import Any, Iterator, Optional

from opensak.mcp_server.protocol import ToolError

logger = logging.getLogger(__name__)


class Databases:
    """The databases the tools may use. *default* is --db (a name in the
    database list or a .db path), else the active database."""

    def __init__(self, default: Optional[str] = None, wait: float = 0.0):
        self.wait = wait
        self._default_spec = default
        self._default: Any = None

    # ── Which database ──────────────────────────────────────────────────────

    def default(self) -> Any:
        """The DatabaseInfo used when a tool gets no database."""
        from opensak.cli.common import Fail, resolve_database
        from opensak.db.manager import get_db_manager

        if self._default is None:
            if self._default_spec:
                try:
                    self._default = resolve_database(self._default_spec)
                except Fail as exc:
                    raise ToolError(str(exc)) from None
            else:
                active = get_db_manager().active
                if active is None:
                    raise ToolError("there is no active database — start the server "
                                    "with --db NAME, or give a database")
                self._default = active
        return self._default

    def listed(self) -> list[Any]:
        """The databases a tool may name: the database list, plus --db when
        it is a file outside the list."""
        from opensak.db.manager import get_db_manager

        databases = list(get_db_manager().databases)
        if self._default_spec:
            try:
                extra = self.default()
            except ToolError:
                extra = None
            if extra is not None and not any(_same(d.path, extra.path) for d in databases):
                databases.append(extra)
        return databases

    def resolve(self, name: Optional[str]) -> Any:
        """The DatabaseInfo for a tool's *database* argument (None or empty:
        the default). Matches names in the database list, ignoring case."""
        if name is None or not str(name).strip():
            db = self.default()
        else:
            wanted = str(name).strip().casefold()
            databases = self.listed()
            db = next((d for d in databases if d.name.casefold() == wanted), None)
            if db is None:
                names = ", ".join(repr(d.name) for d in databases) or "none"
                raise ToolError(f"no database {name!r} — databases: {names}")
        if not db.exists:
            raise ToolError(f"the file of database {db.name!r} is missing: {db.path}")
        return db

    # ── Access ──────────────────────────────────────────────────────────────

    @contextlib.contextmanager
    def reading(self, name: Optional[str]) -> Iterator[tuple[Any, Any]]:
        """(DatabaseInfo, read-only Session) for one call."""
        from sqlalchemy import create_engine
        from sqlalchemy.exc import DBAPIError
        from sqlalchemy.orm import Session
        from sqlalchemy.pool import NullPool

        from opensak.db.database import needs_migration

        db = self.resolve(name)
        if needs_migration(db.path):
            raise ToolError(f"database {db.name!r} was made by an older OpenSAK and must "
                            "be updated first — open it once in OpenSAK")
        uri = Path(db.path).resolve().as_uri() + "?mode=ro"

        def connect() -> sqlite3.Connection:
            return sqlite3.connect(uri, uri=True, timeout=30, check_same_thread=False)

        # The global Engine "connect" listeners (opensak.db.database) set the
        # pragmas and register OpenSAK's SQL functions (g_Distance, …).
        engine = create_engine("sqlite://", creator=connect, poolclass=NullPool)
        try:
            with Session(engine) as session:
                try:
                    yield db, session
                except (sqlite3.Error, DBAPIError) as exc:
                    raise ToolError(f"reading database {db.name!r} failed: {exc}") from None
                finally:
                    session.rollback()
        finally:
            engine.dispose()

    @contextlib.contextmanager
    def writing(self, name: Optional[str]) -> Iterator[Any]:
        """Hold *name*'s lock with it open as this process's active database
        for one call; yields its DatabaseInfo."""
        from opensak.cli.common import Fail, lock_database, open_database
        from opensak.db.database import dispose_engine
        from opensak.db.manager import get_db_manager

        db = self.resolve(name)
        try:
            lock = lock_database(db, self.wait)
        except Fail as exc:
            raise ToolError(str(exc).replace("use --wait SECONDS",
                                             "start the server with --wait SECONDS")) from None
        manager = get_db_manager()
        try:
            try:
                # open_database() reports a migration on the stream it gets;
                # stdout is the protocol, so it goes to the log only.
                open_database(db, io.StringIO(), quiet=True)
            except Fail as exc:
                raise ToolError(str(exc)) from None
            manager.activate_for_run(db)
            try:
                yield db
            finally:
                manager.end_run()
                dispose_engine(db.path)
        finally:
            lock.release()


def _same(a: Path, b: Path) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return Path(a) == Path(b)

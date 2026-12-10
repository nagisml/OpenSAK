"""
src/opensak/cli/mcp_cmd.py — `opensak mcp …`: OpenSAK as an MCP server.

Started by an MCP client (Claude Desktop, Claude Code, VS Code, …), which
talks to it over stdin/stdout until it closes stdin (opensak.mcp_server).
For example, in the client's configuration:

    {"command": "opensak", "args": ["mcp", "--db", "My Caches"]}

On Windows this must be the console program (opensak-cli.exe, which the
Microsoft Store version puts on the PATH as `opensak`): the windowed
opensak.exe has no stdin/stdout a client could use.

stdout carries the protocol only. Anything else that prints goes to stderr
(run_headless), which MCP clients show in their server log, and the calls
go to OpenSAK's log file.
"""

from __future__ import annotations

import argparse
import sys
from typing import TextIO

from opensak.cli.common import Fail, resolve_database, run_headless
from opensak.utils.run_macro import EXIT_OK, EXIT_USAGE

INSTRUCTIONS = (
    "OpenSAK is a local geocache database manager. Use list_databases and "
    "list_saved_filters to see what is there, search_caches to find caches "
    "(by saved filter, text, type, difficulty/terrain, found status, distance "
    "from a point, …) and get_cache for one cache's listing, hint, waypoints "
    "and logs. Coordinates are WGS84 decimal degrees. {writes}"
)
_WRITES_ON = ("set_corrected_coordinates, set_user_note and set_user_flag change "
              "the database; they fail while the database is open in OpenSAK.")
_WRITES_OFF = ("The server is read-only: it was started without --allow-write.")


def run_mcp(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """`opensak mcp …`; returns the exit code once the client disconnects."""
    return run_headless(args, out, err, "mcp", lambda: _serve(args, out, err))


def _serve(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    from opensak import __version__
    from opensak.mcp_server.databases import Databases
    from opensak.mcp_server.protocol import McpServer
    from opensak.mcp_server.tools import OpenSakTools

    reader = getattr(sys.stdin, "buffer", None)
    writer = getattr(out, "buffer", None)
    if reader is None or writer is None:
        raise Fail(EXIT_USAGE, "opensak mcp needs stdin and stdout — on Windows, "
                               "start opensak-cli.exe, not opensak.exe")
    if args.db:
        resolve_database(args.db)   # a wrong --db fails at once, with exit code 5

    databases = Databases(args.db, wait=args.wait)
    tools = OpenSakTools(databases, allow_write=args.allow_write)
    server = McpServer(
        "opensak", __version__, tools.tools(), title="OpenSAK",
        instructions=INSTRUCTIONS.format(
            writes=_WRITES_ON if args.allow_write else _WRITES_OFF),
    )
    err.write(f"opensak: MCP server ready ({'read/write' if args.allow_write else 'read-only'})\n")
    err.flush()
    server.serve(reader, writer)
    return EXIT_OK

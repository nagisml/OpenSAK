"""
src/opensak/mcp_server — `opensak mcp`: OpenSAK as an MCP server.

The Model Context Protocol (https://modelcontextprotocol.io) lets AI
assistants and agents (Claude Desktop, Claude Code, VS Code, …) call tools
of a local program. `opensak mcp` is started by such a client and talks to
it over stdin/stdout; it offers tools to list databases and saved filters,
search caches, read a cache's details and statistics and — only when started
with --allow-write — to set corrected coordinates, user notes and user flags.

* protocol.py  — the MCP / JSON-RPC 2.0 message loop over stdio. Written
                 against the specification directly instead of using the
                 `mcp` package: that package brings pydantic-core, starlette,
                 uvicorn and httpx, compiled and unsigned binaries the
                 Windows build would have to ship (see #904 for what Smart
                 App Control does to those), for a protocol that is a few
                 JSON messages over a pipe.
* databases.py — how a tool reaches a database: reads through a read-only
                 connection that takes no lock, so they also work while the
                 database is open in OpenSAK; writes take the database's
                 lock for the call only.
* tools.py     — the tools: their schemas, descriptions and code.

Like the other headless commands it never imports QtWidgets or opensak.gui.
"""

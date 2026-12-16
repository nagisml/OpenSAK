# Using OpenSAK from AI assistants (MCP)

`opensak mcp` makes your OpenSAK databases available to AI assistants and
agents that support the [Model Context Protocol](https://modelcontextprotocol.io)
(MCP), such as Claude Desktop, Claude Code, VS Code or Cursor. You can then ask
the assistant things like "which unsolved mysteries with difficulty ≤ 3 are
within 10 km of Zurich?" or "summarise the last logs of GC12345", and it looks
the answer up in your database.

OpenSAK does not run the assistant and sends nothing anywhere itself. The
assistant starts `opensak mcp` on your computer and talks to it over a pipe.
But whatever the tools return (cache listings, your notes, your finds)
becomes part of your conversation, and so goes to the assistant's AI
provider. See the [Privacy Policy](../PRIVACY_POLICY.md), section 5.7.

## Setting it up

Add OpenSAK as an MCP server in your assistant's configuration. The command
is the same `opensak` you use for [scheduled imports](../README.md):

```json
{
  "mcpServers": {
    "opensak": {
      "command": "opensak",
      "args": ["mcp", "--db", "My Caches"]
    }
  }
}
```

- **Claude Desktop:** Settings → Developer → Edit Config
  (`claude_desktop_config.json`), then restart Claude Desktop.
- **Claude Code:** `claude mcp add opensak -- opensak mcp --db "My Caches"`
- **VS Code:** the same entry under `"servers"` in `.vscode/mcp.json`, or
  *MCP: Add Server…* in the command palette.

Which `opensak` to use:

- **Windows, Microsoft Store version:** `opensak` (or `opensak-beta`) is on
  the PATH.
- **Windows, direct download:** the full path of `opensak-cli.exe` in the
  OpenSAK folder (in JSON, write each `\` as `\\`). Not `opensak.exe`: the
  windowed program has no stdin/stdout for the assistant.
- **macOS:** `/Applications/OpenSAK.app/Contents/MacOS/opensak`
- **Linux:** the `opensak` command, or the path of the AppImage.
- **From source:** `python` with the args `["run.py", "mcp", …]` and the
  repository as the working folder.

## Options

| Option | Meaning |
|---|---|
| `--db NAME\|PATH` | The database used when the assistant doesn't name one. Default: the database that is active in OpenSAK. The assistant can use the other databases in OpenSAK's list by name. |
| `--allow-write` | Also offer the tools that change a database. Without it the server is read-only. |
| `--wait SECONDS` | How long a write waits for the database when it's in use (default: fail at once). |

## Tools

Always available (read-only):

| Tool | What it does |
|---|---|
| `list_databases` | OpenSAK's databases, and which one is the default |
| `list_saved_filters` | The filters saved in OpenSAK |
| `search_caches` | Search by saved filter, text, GC codes, type, container, difficulty, terrain, found, available, solved, user flag, country, state, owner, or distance from a point; sorted (by default by distance from the database's centre) and paged. The number of matches is counted only on request (`include_total`), which takes longer on large databases |
| `get_cache` | One cache's listing, decoded hint, attributes, waypoints, corrected coordinates, user note, trackables and recent logs |
| `get_stats` | Counts per status, type and container |

With `--allow-write`:

| Tool | What it does |
|---|---|
| `set_corrected_coordinates` | Set or clear a cache's corrected coordinates (e.g. a solved mystery's final) |
| `set_user_note` | Replace or append to a cache's user note |
| `set_user_flag` | Set or clear the user flag on caches |

## While OpenSAK is open

Reading works while the database is open in OpenSAK: the server opens the
database file read-only for each call, so it never blocks OpenSAK and never
changes the file. It shows what OpenSAK has saved. Custom fields are not
available to it, so a saved filter that uses a custom field fails.

Writing needs the database to itself, as `opensak import` does: while the
database is open in OpenSAK, a write tool fails and says so. Switch OpenSAK to
another database, or close it, and ask again. OpenSAK shows the changes the
next time it loads the database.

A database made by an older OpenSAK has to be opened once in OpenSAK (which
updates it) before the server can read it.

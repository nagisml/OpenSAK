"""
tests/unit-tests/test_mcp_server.py — `opensak mcp`, OpenSAK as an MCP server:
the JSON-RPC / MCP message loop (opensak.mcp_server.protocol), the tools on a
real database (opensak.mcp_server.tools), reading while the database is open
in OpenSAK, and a whole session over stdio. No QApplication and no display.
"""

from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from opensak import cli
from opensak.db.lock import DatabaseLock
from opensak.db.manager import get_db_manager
from opensak.filters.engine import CacheTypeFilter, FilterProfile, FilterSet
from opensak.mcp_server.databases import Databases
from opensak.mcp_server.protocol import (
    INVALID_PARAMS, METHOD_NOT_FOUND, PARSE_ERROR, PROTOCOL_VERSIONS,
    McpServer, Tool, ToolError,
)
from opensak.mcp_server.tools import OpenSakTools
from opensak.utils import flags
from opensak.utils.run_macro import EXIT_OK
from tests.data import SAMPLE_GPX, SAMPLE_WPTS_GPX, write_gpx

# ── Protocol ─────────────────────────────────────────────────────────────────


def _echo(args: dict[str, Any]) -> Any:
    if args.get("fail"):
        raise ToolError("asked to fail")
    if args.get("crash"):
        raise RuntimeError("boom")
    return {"echo": args.get("text", "")}


def _server() -> McpServer:
    tool = Tool("echo", "Echo", "Echo the text.",
                {"type": "object", "properties": {"text": {"type": "string"}}}, _echo)
    return McpServer("test", "1.0", [tool], instructions="Be nice.")


def _request(server: McpServer, method: str, params: Any = None, request_id: Any = 1) -> dict:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    reply = server.handle_line(json.dumps(message))
    assert reply is not None
    return json.loads(reply)


def test_initialize_echoes_a_supported_protocol_version():
    server = _server()
    reply = _request(server, "initialize", {"protocolVersion": "2025-03-26",
                                            "capabilities": {}, "clientInfo": {"name": "t"}})
    result = reply["result"]
    assert result["protocolVersion"] == "2025-03-26"
    assert result["capabilities"] == {"tools": {"listChanged": False}}
    assert result["serverInfo"]["name"] == "test"
    assert result["instructions"] == "Be nice."


def test_initialize_answers_an_unknown_version_with_the_newest():
    reply = _request(_server(), "initialize", {"protocolVersion": "1999-01-01"})
    assert reply["result"]["protocolVersion"] == PROTOCOL_VERSIONS[0]


def test_ping_and_tools_list():
    server = _server()
    assert _request(server, "ping")["result"] == {}
    tools = _request(server, "tools/list")["result"]["tools"]
    assert [t["name"] for t in tools] == ["echo"]
    assert tools[0]["inputSchema"]["type"] == "object"
    assert tools[0]["annotations"]["readOnlyHint"] is True


def test_tool_call_returns_text_and_structured_content():
    server = _server()
    _request(server, "initialize", {"protocolVersion": "2025-06-18"})
    result = _request(server, "tools/call",
                      {"name": "echo", "arguments": {"text": "æøå"}})["result"]
    assert result["isError"] is False
    assert json.loads(result["content"][0]["text"]) == {"echo": "æøå"}
    assert result["structuredContent"] == {"echo": "æøå"}


def test_no_structured_content_for_older_protocol_versions():
    server = _server()
    _request(server, "initialize", {"protocolVersion": "2024-11-05"})
    result = _request(server, "tools/call", {"name": "echo", "arguments": {}})["result"]
    assert "structuredContent" not in result


@pytest.mark.parametrize("arguments, message", [
    ({"fail": True}, "asked to fail"),
    ({"crash": True}, "echo failed: boom"),
])
def test_tool_failures_are_tool_results_the_model_sees(arguments, message):
    result = _request(_server(), "tools/call",
                      {"name": "echo", "arguments": arguments})["result"]
    assert result["isError"] is True
    assert message in result["content"][0]["text"]


def test_protocol_errors():
    server = _server()
    assert _request(server, "nope")["error"]["code"] == METHOD_NOT_FOUND
    assert _request(server, "tools/call", {"name": "nope"})["error"]["code"] == INVALID_PARAMS
    reply = server.handle_line("{not json")
    assert reply is not None and json.loads(reply)["error"]["code"] == PARSE_ERROR


def test_notifications_get_no_reply():
    server = _server()
    assert server.handle_line(json.dumps(
        {"jsonrpc": "2.0", "method": "notifications/initialized"})) is None


def test_batch_is_answered_with_an_array():
    server = _server()
    reply = server.handle_line(json.dumps([
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
    ]))
    assert reply is not None
    assert [r["id"] for r in json.loads(reply)] == [1, 2]


def test_serve_reads_lines_until_eof_and_writes_one_line_per_reply():
    lines = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "echo", "arguments": {"text": "Zürich\nline"}}},
    ]
    # A client on Windows may end lines with CRLF; blank lines are skipped.
    reader = io.BytesIO(b"\r\n".join(json.dumps(m).encode("utf-8") for m in lines) + b"\r\n\n")
    writer = io.BytesIO()
    _server().serve(reader, writer)
    out = writer.getvalue()
    assert out.endswith(b"\n") and b"\r" not in out
    replies = [json.loads(line) for line in out.decode("utf-8").splitlines()]
    assert [r["id"] for r in replies] == [1, 2]
    assert replies[1]["result"]["structuredContent"] == {"echo": "Zürich\nline"}


# ── Tools on a database ─────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _no_geocoding(monkeypatch):
    monkeypatch.setattr(flags, "reverse_geocoding", False)


@pytest.fixture
def filled(tmp_path, capsys):
    """A database "MCP Caches" with the sample caches, and a saved filter."""
    manager = get_db_manager()
    manager.ensure_active_initialised()
    db = next((d for d in manager.databases if d.name == "MCP Caches"), None)
    if db is None:
        db = manager.new_database("MCP Caches")
    folder = tmp_path / "pq"
    folder.mkdir()
    write_gpx(folder, "pq.gpx", SAMPLE_GPX)
    write_gpx(folder, "pq-wpts.gpx", SAMPLE_WPTS_GPX)
    assert cli.main(["import", "gpx", str(folder), "--db", db.name, "--quiet"]) == EXIT_OK
    capsys.readouterr()
    FilterProfile("Mysteries", FilterSet().add(CacheTypeFilter(["Unknown Cache"]))).save()
    return db


def _tools(db, allow_write: bool = False) -> OpenSakTools:
    return OpenSakTools(Databases(db.name), allow_write=allow_write)


def _codes(result: dict) -> list[str]:
    return [row["gc_code"] for row in result["caches"]]


def test_list_databases_and_saved_filters(filled):
    tools = _tools(filled)
    databases = tools.list_databases({})["databases"]
    row = next(d for d in databases if d["name"] == "MCP Caches")
    assert row["default"] is True and row["exists"] is True
    assert tools.list_saved_filters({})["saved_filters"] == ["Mysteries"]


def test_search_by_type_text_and_saved_filter(filled):
    tools = _tools(filled)
    assert _codes(tools.search_caches({"cache_types": ["Traditional Cache"]})) == ["GC12345"]
    assert _codes(tools.search_caches({"text": "mystery"})) == ["GC99999"]
    assert _codes(tools.search_caches({"saved_filter": "mysteries"})) == ["GC99999"]
    assert _codes(tools.search_caches({"gc_codes": ["gc12345", "GC99999"],
                                       "sort": "gc_code"})) == ["GC12345", "GC99999"]
    assert tools.search_caches({"difficulty_min": 3})["total"] == 1


def test_search_near_a_point_sorts_by_distance_and_pages(filled):
    tools = _tools(filled)
    result = tools.search_caches({"near": {"latitude": 55.68, "longitude": 12.57,
                                           "radius_km": 500}})
    assert _codes(result) == ["GC12345", "GC99999"]
    assert result["caches"][0]["distance_km"] < 1
    small = tools.search_caches({"near": {"latitude": 55.68, "longitude": 12.57,
                                          "radius_km": 5}})
    assert _codes(small) == ["GC12345"]
    page = tools.search_caches({"sort": "gc_code", "limit": 1, "offset": 1})
    assert page["total"] == 2 and _codes(page) == ["GC99999"] and page["has_more"] is False


def test_a_page_with_more_matches_leaves_the_total_open_unless_asked(filled):
    tools = _tools(filled)
    first = tools.search_caches({"limit": 1})
    assert first["returned"] == 1 and first["has_more"] is True
    assert first["total"] is None
    counted = tools.search_caches({"limit": 1, "include_total": True})
    assert counted["total"] == 2 and counted["has_more"] is True


@pytest.mark.parametrize("arguments, message", [
    ({"saved_filter": "nope"}, "no saved filter"),
    ({"sort": "nope"}, "unknown sort field"),
    ({"limit": 0}, "limit must be between"),
    ({"difficulty_min": "3"}, "must be a number"),
    ({"near": {"latitude": 1}}, "near needs"),
    ({"database": "nope"}, "no database"),
])
def test_search_argument_errors_are_tool_errors(filled, arguments, message):
    with pytest.raises(ToolError, match=message):
        _tools(filled).search_caches(arguments)


def test_get_cache_has_hint_waypoints_and_logs(filled):
    cache = _tools(filled).get_cache({"gc_code": "gc12345", "logs": 1})
    assert cache["name"] == "Test Traditional"
    assert cache["type"] == "Traditional Cache"
    assert cache["hint"] == "Under a rock."
    assert cache["coordinates"].startswith("N55")
    assert any(w["prefix"] == "PK" for w in cache["waypoints"])
    assert len(cache["logs"]) == 1
    assert cache["corrected_coordinates"] is None
    with pytest.raises(ToolError, match="GC00000 is not in database"):
        _tools(filled).get_cache({"gc_code": "GC00000"})


def test_get_stats(filled):
    stats = _tools(filled).get_stats({})
    assert stats["caches"] == 2
    assert stats["by_type"] == {"Traditional Cache": 1, "Unknown Cache": 1}
    assert stats["found"] + stats["not_found"] == 2


def test_reading_works_while_the_database_is_open_in_opensak(filled):
    # OpenSAK holds the lock of its active database (DatabaseManager.hold_active_lock).
    lock = DatabaseLock(filled.path)
    assert lock.acquire(0)
    try:
        tools = _tools(filled, allow_write=True)
        assert tools.search_caches({})["total"] == 2
        assert tools.get_cache({"gc_code": "GC99999"})["name"] == "Mystery Cache"
        with pytest.raises(ToolError, match="is in use"):
            tools.set_user_flag({"gc_codes": ["GC99999"], "flagged": True})
    finally:
        lock.release()


def test_reading_never_writes(filled):
    tools = _tools(filled)
    with tools.databases.reading(None) as (_db, session):
        from sqlalchemy import text
        with pytest.raises(Exception, match="readonly"):
            session.execute(text("UPDATE caches SET name = 'x'"))


def test_write_tools_only_with_allow_write(filled):
    read_only = {t.name for t in _tools(filled).tools()}
    writable = {t.name for t in _tools(filled, allow_write=True).tools()}
    assert "set_user_note" not in read_only
    assert {"set_corrected_coordinates", "set_user_note", "set_user_flag"} <= writable


def test_set_corrected_coordinates_note_and_flag(filled):
    tools = _tools(filled, allow_write=True)
    result = tools.set_corrected_coordinates(
        {"gc_code": "GC99999", "coordinates": "N 56° 07.500 E 010° 34.000"})
    assert result["corrected"] is True
    assert result["latitude"] == pytest.approx(56.125)
    tools.set_user_note({"gc_code": "GC99999", "note": "solved"})
    assert tools.set_user_note({"gc_code": "GC99999", "note": "by MCP",
                                "append": True})["note"] == "solved\nby MCP"
    assert tools.set_user_flag({"gc_codes": ["gc99999", "GC12345"], "flagged": True})["changed"] == 2

    cache = tools.get_cache({"gc_code": "GC99999"})
    assert cache["corrected_coordinates"]["source"] == "mcp"
    assert cache["user_note"] == "solved\nby MCP"
    assert cache["user_flag"] is True
    assert _codes(tools.search_caches({"corrected": True})) == ["GC99999"]
    row = tools.search_caches({"gc_codes": ["GC99999"]})["caches"][0]
    assert row["latitude"] == pytest.approx(56.125)

    tools.set_corrected_coordinates({"gc_code": "GC99999", "clear": True})
    assert tools.get_cache({"gc_code": "GC99999"})["corrected_coordinates"] is None
    # The lock is released after each call.
    lock = DatabaseLock(filled.path)
    assert lock.acquire(0)
    lock.release()


@pytest.mark.parametrize("arguments, message", [
    ({"gc_code": "GC99999"}, "give coordinates"),
    ({"gc_code": "GC99999", "coordinates": "nowhere"}, "cannot read the coordinates"),
    ({"gc_code": "GC99999", "latitude": 91, "longitude": 0}, "between -90 and 90"),
    ({"gc_code": "GC00000", "latitude": 1, "longitude": 2}, "not in database"),
])
def test_set_corrected_coordinates_errors(filled, arguments, message):
    with pytest.raises(ToolError, match=message):
        _tools(filled, allow_write=True).set_corrected_coordinates(arguments)


# ── Command line ────────────────────────────────────────────────────────────

def test_parse_mcp_args():
    args = cli.parse_args(["mcp", "--db", "Nightly", "--allow-write", "--wait", "3"])
    assert (args.command, args.db, args.allow_write, args.wait) == ("mcp", "Nightly", True, 3)
    assert cli.is_cli_command(["mcp"]) is True


def test_a_whole_session_over_stdio_without_the_gui(tmp_path, filled):
    """`opensak mcp` in its own process, as an MCP client starts it."""
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "get_cache", "arguments": {"gc_code": "GC12345"}}},
    ]
    code = (
        "import sys\n"
        f"sys.argv = ['opensak', 'mcp', '--db', {str(filled.path)!r}]\n"
        "from opensak import cli\n"
        "try:\n    cli.entry()\nexcept SystemExit as exc:\n    code = exc.code\n"
        "bad = [m for m in sys.modules if m.startswith('PySide6.QtWidgets')"
        " or m in ('opensak.app', 'opensak.gui.mainwindow')]\n"
        "sys.stderr.write(f'EXIT {code} BAD {bad}\\n')\n"
    )
    src = Path(cli.__file__).parents[2]
    home = str(tmp_path / "data")
    env = {**os.environ, "PYTHONPATH": str(src), "APPDATA": home, "LOCALAPPDATA": home,
           "HOME": home, "USERPROFILE": home, "XDG_CONFIG_HOME": home, "XDG_DATA_HOME": home}
    stdin = b"".join(json.dumps(m).encode("utf-8") + b"\n" for m in messages)
    result = subprocess.run([sys.executable, "-c", code], input=stdin, capture_output=True,
                            cwd=tmp_path, env=env, timeout=120)
    err = result.stderr.decode("utf-8", "replace")
    assert "EXIT 0 BAD []" in err, err
    replies = [json.loads(line) for line in result.stdout.decode("utf-8").splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3], result.stdout
    assert replies[0]["result"]["serverInfo"]["name"] == "opensak"
    names = {t["name"] for t in replies[1]["result"]["tools"]}
    assert "get_cache" in names and "set_user_note" not in names
    cache = replies[2]["result"]["structuredContent"]
    assert cache["name"] == "Test Traditional"
    # The database was not changed: still the two imported caches.
    conn = sqlite3.connect(filled.path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM caches").fetchone()[0] == 2
    finally:
        conn.close()

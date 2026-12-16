"""
src/opensak/mcp_server/protocol.py — the MCP message loop over stdio.

The stdio transport of the Model Context Protocol: the client starts the
server and writes JSON-RPC 2.0 messages to its stdin, one per line (UTF-8,
no embedded newlines); the server answers on stdout the same way. stdout
carries nothing else — logging goes to OpenSAK's log file and stderr.

Only what a tools-only server needs is implemented: initialize (with
protocol version negotiation), ping, tools/list and tools/call. Notifications
(initialized, cancelled, …) are accepted and ignored; any other request gets
"method not found". A JSON-RPC batch (an array, allowed by protocol version
2025-03-26) is answered with an array.

A tool reports a failure the model can act on (bad arguments, unknown GC
code, database in use) by raising ToolError: the result then has
isError = true and the message as text, as the specification asks, so the
model sees it. Only protocol errors (unknown tool, malformed request) are
JSON-RPC errors.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Callable, Optional

logger = logging.getLogger(__name__)

# Newest first. A client asking for one of these gets it; any other request
# is answered with the newest, and the client decides whether it can go on.
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

# structuredContent in tool results exists from this version on.
_STRUCTURED_SINCE = "2025-06-18"

# JSON-RPC 2.0 error codes.
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603


class ToolError(Exception):
    """A tool failed in a way the model should see (isError result)."""


@dataclass
class Tool:
    """One tool: what tools/list shows and the code tools/call runs."""

    name: str
    title: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], Any]
    read_only: bool = True
    destructive: bool = False
    idempotent: bool = True
    annotations: dict[str, Any] = field(default_factory=dict)

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {
                "title": self.title,
                "readOnlyHint": self.read_only,
                "destructiveHint": self.destructive,
                "idempotentHint": self.idempotent,
                # Only the local databases and files: nothing on the web.
                "openWorldHint": False,
                **self.annotations,
            },
        }


class _RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


class McpServer:
    """Answers MCP messages with *tools*."""

    def __init__(self, name: str, version: str, tools: list[Tool],
                 instructions: str = "", title: str = ""):
        self.name = name
        self.title = title or name
        self.version = version
        self.instructions = instructions
        self.tools = {tool.name: tool for tool in tools}
        self.protocol_version = PROTOCOL_VERSIONS[0]

    # ── Transport ───────────────────────────────────────────────────────────

    def serve(self, reader: BinaryIO, writer: BinaryIO) -> None:
        """Answer the messages read from *reader* on *writer* until the
        client closes *reader* (EOF), which ends the session."""
        for raw in reader:
            line = raw.strip()
            if not line:
                continue
            reply = self.handle_line(line)
            if reply is not None:
                writer.write(reply.encode("utf-8") + b"\n")
                writer.flush()

    def handle_line(self, line: bytes | str) -> Optional[str]:
        """The serialized answer to one line, or None (notifications)."""
        try:
            message = json.loads(line)
        except (ValueError, UnicodeDecodeError) as exc:
            return _dump(_error(None, PARSE_ERROR, f"invalid JSON: {exc}"))
        if isinstance(message, list):
            if not message:
                return _dump(_error(None, INVALID_REQUEST, "empty batch"))
            replies = [r for r in (self.handle(m) for m in message) if r is not None]
            return _dump(replies) if replies else None
        reply = self.handle(message)
        return None if reply is None else _dump(reply)

    # ── Messages ────────────────────────────────────────────────────────────

    def handle(self, message: Any) -> Optional[dict[str, Any]]:
        """The answer to one JSON-RPC message, or None for a notification
        (or a response from the client, which this server never asks for)."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(_id_of(message), INVALID_REQUEST, "not a JSON-RPC 2.0 message")
        method = message.get("method")
        is_request = "id" in message
        if not isinstance(method, str):
            if is_request and ("result" in message or "error" in message):
                return None     # a response to a request we never sent
            return _error(_id_of(message), INVALID_REQUEST, "no method")
        if not is_request:
            logger.debug("mcp: notification %s", method)
            return None
        request_id = message["id"]
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return _error(request_id, INVALID_PARAMS, "params must be an object")
        try:
            result = self._dispatch(method, params)
        except _RpcError as exc:
            return _error(request_id, exc.code, str(exc))
        except Exception as exc:     # never let one request end the session
            logger.exception("mcp: %s failed", method)
            return _error(request_id, INTERNAL_ERROR, f"{method} failed: {exc}")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _dispatch(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            return self._initialize(params)
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [tool.describe() for tool in self.tools.values()]}
        if method == "tools/call":
            return self._call_tool(params)
        raise _RpcError(METHOD_NOT_FOUND, f"method not found: {method}")

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        wanted = params.get("protocolVersion")
        self.protocol_version = wanted if wanted in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        client = params.get("clientInfo") or {}
        logger.info("mcp: initialize by %s %s, protocol %s",
                    client.get("name", "?"), client.get("version", ""), self.protocol_version)
        result: dict[str, Any] = {
            "protocolVersion": self.protocol_version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": self.name, "title": self.title, "version": self.version},
        }
        if self.instructions:
            result["instructions"] = self.instructions
        return result

    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        tool = self.tools.get(name) if isinstance(name, str) else None
        if tool is None:
            raise _RpcError(INVALID_PARAMS, f"unknown tool: {name}")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise _RpcError(INVALID_PARAMS, "arguments must be an object")
        logger.info("mcp: call %s %s", tool.name, arguments)
        try:
            value = tool.handler(arguments)
        except ToolError as exc:
            logger.info("mcp: %s: %s", tool.name, exc)
            return _tool_error(str(exc))
        except Exception as exc:
            logger.exception("mcp: %s failed", tool.name)
            return _tool_error(f"{tool.name} failed: {exc} (details are in OpenSAK's log file)")
        result: dict[str, Any] = {
            "content": [{"type": "text",
                         "text": json.dumps(value, ensure_ascii=False, default=str)}],
            "isError": False,
        }
        # structuredContent must be an object; ISO-8601 dates etc. as text.
        if isinstance(value, dict) and self.protocol_version >= _STRUCTURED_SINCE:
            result["structuredContent"] = json.loads(result["content"][0]["text"])
        return result


def _tool_error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _id_of(message: Any) -> Any:
    return message.get("id") if isinstance(message, dict) else None


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _dump(message: Any) -> str:
    # ensure_ascii=False keeps the line UTF-8; json never emits raw newlines.
    return json.dumps(message, ensure_ascii=False, separators=(",", ":"))

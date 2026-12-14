"""Local-only transport policy around the pinned official MCP SDK.

SDK 2.1.1 routes HTTP eras by header before reading the body. Check the modern
body/header pair before that routing so a stale/absent header cannot silently
select a legacy protocol path. This does not implement application authorization.
"""
from __future__ import annotations

import json
from urllib.parse import urlsplit

from mcp.server import MCPServer
from mcp.server.transport_security import DEFAULT_MAX_REQUEST_BODY_SIZE
from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS
from starlette.responses import JSONResponse, Response

PROTOCOL_VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _local_authority(value: str, *, origin: bool = False) -> bool:
    try:
        parsed = urlsplit(value if origin else "http://" + value)
        return (
            parsed.scheme == "http" and parsed.hostname in LOOPBACK_HOSTS
            and parsed.username is None and parsed.password is None
            and not parsed.path and not parsed.query and not parsed.fragment
            and (parsed.port is None or 1 <= parsed.port <= 65535)
            and not any(c.isspace() or ord(c) < 32 for c in value)
            and not value.endswith(":")
        )
    except ValueError:
        return False


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("non-finite JSON number")


def _check_json_depth(body):
    depth = 0
    quoted = escaped = False
    for char in body:
        if quoted:
            if escaped:
                escaped = False
            elif char == 92:
                escaped = True
            elif char == 34:
                quoted = False
        elif char == 34:
            quoted = True
        elif char in (91, 123):
            depth += 1
            if depth > 128:
                raise ValueError("JSON nesting limit exceeded")
        elif char in (93, 125):
            depth -= 1


class LocalHTTPEnvelopeGuard:
    def __init__(self, app, *, max_body_size=DEFAULT_MAX_REQUEST_BODY_SIZE, inspect_envelope=True):
        self.app = app
        self.max_body_size = max_body_size
        self.inspect_envelope = inspect_envelope

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        raw_headers = scope.get("headers", [])
        hosts = [v.decode("latin-1") for k, v in raw_headers if k.lower() == b"host"]
        origins = [v.decode("latin-1") for k, v in raw_headers if k.lower() == b"origin"]
        if len(hosts) != 1 or not _local_authority(hosts[0]):
            return await Response("Invalid Host header", status_code=421)(scope, receive, send)
        if origins and (len(origins) != 1 or not _local_authority(origins[0], origin=True)):
            return await Response("Invalid Origin header", status_code=403)(scope, receive, send)
        if scope["method"] != "POST" or not self.inspect_envelope:
            return await self.app(scope, receive, send)

        # Bound accumulated bytes before parsing, including chunked requests.
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                return await Response("Invalid request body", status_code=400)(scope, receive, send)
            body.extend(message.get("body", b""))
            if len(body) > self.max_body_size:
                return await Response("Request body too large", status_code=413)(scope, receive, send)
            if not message.get("more_body", False):
                break
        try:
            _check_json_depth(body)
            data = json.loads(body, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
        except (ValueError, RecursionError, UnicodeError):
            response = JSONResponse({"jsonrpc": "2.0", "id": None, "error": {
                "code": -32700, "message": "Invalid JSON request body",
            }}, status_code=400)
            return await response(scope, receive, send)
        params = data.get("params") if isinstance(data, dict) else None
        meta = params.get("_meta") if isinstance(params, dict) else None
        version = meta.get(PROTOCOL_VERSION_KEY) if isinstance(meta, dict) else None
        if isinstance(version, str) and version not in HANDSHAKE_PROTOCOL_VERSIONS:
            versions = [v.decode("latin-1") for k, v in raw_headers if k.lower() == b"mcp-protocol-version"]
            if versions != [version]:
                request_id = data.get("id")
                if type(request_id) not in (str, int):
                    request_id = None
                response = JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": {
                    "code": -32020, "message": "MCP-Protocol-Version must occur once and match request metadata",
                }}, status_code=400)
                return await response(scope, receive, send)
        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


class LocalMCPServer(MCPServer):
    """Remote serving needs a separately reviewed authentication deployment."""

    @staticmethod
    def _check_host(options):
        if options.get("host", "127.0.0.1") not in LOOPBACK_HOSTS:
            raise ValueError("MCP HTTP is local-only; remote binding requires a reviewed authenticated deployment")

    def streamable_http_app(self, **options):
        self._check_host(options)
        app = super().streamable_http_app(**options)
        app.add_middleware(LocalHTTPEnvelopeGuard,
                           max_body_size=options.get("max_request_body_size", DEFAULT_MAX_REQUEST_BODY_SIZE))
        return app

    def sse_app(self, **options):
        self._check_host(options)
        app = super().sse_app(**options)
        app.add_middleware(LocalHTTPEnvelopeGuard, inspect_envelope=False)
        return app

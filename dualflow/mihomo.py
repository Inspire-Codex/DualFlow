from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable
from urllib.parse import quote

from .constants import DEFAULT_CONTROLLER_PIPE
from .types import ConnectionSnapshot


class MihomoError(RuntimeError):
    """Raised when the local Mihomo controller cannot satisfy a request."""


@dataclass(frozen=True, slots=True)
class MihomoResponse:
    status_code: int
    headers: dict[str, str]
    body: bytes

    @property
    def success(self) -> bool:
        return 200 <= self.status_code < 300

    def json(self) -> Any:
        if not self.body:
            return None
        return json.loads(self.body.decode("utf-8"))


Transport = Callable[[str, str, bytes | None], MihomoResponse]


def _decode_chunked(body: bytes) -> bytes:
    output = bytearray()
    cursor = 0
    while cursor < len(body):
        end = body.find(b"\r\n", cursor)
        if end < 0:
            raise MihomoError("Malformed chunked controller response.")
        token = body[cursor:end].split(b";", 1)[0]
        try:
            size = int(token, 16)
        except ValueError as exc:
            raise MihomoError("Invalid chunk size from controller.") from exc
        cursor = end + 2
        if size == 0:
            return bytes(output)
        output.extend(body[cursor : cursor + size])
        cursor += size + 2
    raise MihomoError("Truncated chunked controller response.")


def parse_http_response(payload: bytes) -> MihomoResponse:
    header_end = payload.find(b"\r\n\r\n")
    if header_end < 0:
        raise MihomoError("Controller response did not contain HTTP headers.")
    header_lines = payload[:header_end].decode("iso-8859-1").split("\r\n")
    match = re.match(r"HTTP/\d(?:\.\d)?\s+(\d{3})", header_lines[0])
    if not match:
        raise MihomoError("Controller returned an invalid HTTP status line.")
    headers: dict[str, str] = {}
    for line in header_lines[1:]:
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        headers[name.strip().lower()] = value.strip()
    body = payload[header_end + 4 :]
    if headers.get("transfer-encoding", "").lower() == "chunked":
        body = _decode_chunked(body)
    elif "content-length" in headers:
        length = int(headers["content-length"])
        if len(body) < length:
            raise MihomoError("Controller response body was truncated.")
        body = body[:length]
    return MihomoResponse(int(match.group(1)), headers, body)


class MihomoAdapter:
    """Deep adapter for the local HTTP-over-named-pipe Mihomo interface."""

    def __init__(
        self,
        pipe_name: str = DEFAULT_CONTROLLER_PIPE,
        *,
        timeout_ms: int = 3_000,
        max_response_bytes: int = 8 * 1024 * 1024,
        transport: Transport | None = None,
    ) -> None:
        self.pipe_name = pipe_name
        self.timeout_ms = timeout_ms
        self.max_response_bytes = max_response_bytes
        self._transport = transport

    @property
    def pipe_path(self) -> str:
        return rf"\\.\pipe\{self.pipe_name}"

    def request(self, method: str, path: str, body: Any = None) -> MihomoResponse:
        method = method.upper()
        if method not in {"GET", "PUT", "PATCH", "DELETE", "POST"}:
            raise ValueError(f"Unsupported controller method: {method}")
        if not path.startswith("/") or "\r" in path or "\n" in path:
            raise ValueError("Controller path must be an absolute HTTP path.")
        body_bytes = None
        if body is not None:
            body_bytes = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if self._transport is not None:
            response = self._transport(method, path, body_bytes)
        else:
            response = self._pipe_request(method, path, body_bytes)
        if not response.success:
            detail = response.body.decode("utf-8", errors="replace")
            raise MihomoError(f"{method} {path} returned HTTP {response.status_code}: {detail}")
        return response

    def _pipe_request(self, method: str, path: str, body: bytes | None) -> MihomoResponse:
        stream = self._open_pipe()
        try:
            headers = [
                f"{method} {path} HTTP/1.1",
                "Host: localhost",
                "Accept: application/json",
                "Connection: close",
            ]
            if body is not None:
                headers.extend(("Content-Type: application/json", f"Content-Length: {len(body)}"))
            request = ("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + (body or b"")
            stream.write(request)
            payload = bytearray()
            while len(payload) <= self.max_response_bytes:
                chunk = stream.read(8192)
                if not chunk:
                    break
                payload.extend(chunk)
                if self._response_complete(bytes(payload)):
                    break
            if len(payload) > self.max_response_bytes:
                raise MihomoError("Controller response exceeded the configured size limit.")
            return parse_http_response(bytes(payload))
        finally:
            stream.close()

    def _open_pipe(self):
        if os.name != "nt":
            raise MihomoError("Mihomo named pipes are supported only on Windows.")
        import ctypes
        import msvcrt

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.WaitNamedPipeW.argtypes = (ctypes.c_wchar_p, ctypes.c_uint32)
        kernel32.WaitNamedPipeW.restype = ctypes.c_int
        kernel32.CreateFileW.argtypes = (
            ctypes.c_wchar_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
            ctypes.c_void_p,
        )
        kernel32.CreateFileW.restype = ctypes.c_void_p
        if not kernel32.WaitNamedPipeW(self.pipe_path, self.timeout_ms):
            raise MihomoError(f"Timed out waiting for {self.pipe_path}.")
        handle = kernel32.CreateFileW(
            self.pipe_path,
            0xC0000000,
            0,
            None,
            3,
            0,
            None,
        )
        invalid = ctypes.c_void_p(-1).value
        if handle in (None, invalid):
            raise MihomoError(f"Unable to open {self.pipe_path} (winerror={ctypes.get_last_error()}).")
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
        return os.fdopen(descriptor, "r+b", buffering=0)

    @staticmethod
    def _response_complete(payload: bytes) -> bool:
        header_end = payload.find(b"\r\n\r\n")
        if header_end < 0:
            return False
        header = payload[:header_end].decode("iso-8859-1", errors="replace").lower()
        body = payload[header_end + 4 :]
        content_match = re.search(r"\r\ncontent-length:\s*(\d+)", "\r\n" + header)
        if content_match:
            return len(body) >= int(content_match.group(1))
        if "transfer-encoding: chunked" in header:
            return b"\r\n0\r\n\r\n" in body or body.endswith(b"0\r\n\r\n")
        return False

    def get_configs(self) -> dict[str, Any]:
        return self.request("GET", "/configs").json() or {}

    def get_rules(self) -> list[dict[str, Any]]:
        value = self.request("GET", "/rules").json() or {}
        return list(value.get("rules", []))

    def get_proxy(self, name: str) -> dict[str, Any]:
        return self.request("GET", f"/proxies/{quote(name, safe='')}").json() or {}

    def select_proxy(self, group: str, target: str) -> None:
        self.request("PUT", f"/proxies/{quote(group, safe='')}", {"name": target})

    def close_connection(self, connection_id: str) -> None:
        self.request("DELETE", f"/connections/{quote(connection_id, safe='')}")

    def get_connections(self, observed_at: datetime | None = None) -> list[ConnectionSnapshot]:
        now = observed_at or datetime.now().astimezone()
        value = self.request("GET", "/connections").json() or {}
        snapshots: list[ConnectionSnapshot] = []
        for item in value.get("connections", []):
            metadata = item.get("metadata") or {}
            start = item.get("start") or now.isoformat()
            try:
                started_at = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
            except ValueError:
                started_at = now
            snapshots.append(
                ConnectionSnapshot(
                    connection_id=str(item.get("id", "")),
                    observed_at=now,
                    started_at=started_at,
                    process_name=str(metadata.get("process", "")),
                    process_path=str(metadata.get("processPath", "")),
                    host=str(metadata.get("host", "")),
                    destination_ip=str(metadata.get("destinationIP", "")),
                    destination_port=int(metadata.get("destinationPort") or 0),
                    network=str(metadata.get("network", "")),
                    rule=str(item.get("rule", "")),
                    rule_payload=str(item.get("rulePayload", "")),
                    chains=tuple(str(value) for value in item.get("chains", [])),
                    upload_bytes=max(0, int(item.get("upload") or 0)),
                    download_bytes=max(0, int(item.get("download") or 0)),
                )
            )
        return snapshots

from __future__ import annotations

import json
from datetime import datetime

import pytest

from dualflow.mihomo import MihomoAdapter, MihomoError, MihomoResponse, parse_http_response


def test_parse_http_response_with_content_length() -> None:
    payload = b"HTTP/1.1 200 OK\r\nContent-Length: 7\r\n\r\n{\"a\":1}"
    response = parse_http_response(payload)
    assert response.status_code == 200
    assert response.json() == {"a": 1}


def test_adapter_maps_connection_metadata() -> None:
    def transport(method: str, path: str, body: bytes | None) -> MihomoResponse:
        assert (method, path, body) == ("GET", "/connections", None)
        value = {
            "connections": [
                {
                    "id": "abc",
                    "start": "2026-08-27T00:00:00+08:00",
                    "upload": 12,
                    "download": 34,
                    "rule": "Match",
                    "rulePayload": "",
                    "chains": ["node", "Biuuu"],
                    "metadata": {
                        "process": "app.exe",
                        "processPath": r"C:\\App\\app.exe",
                        "host": "example.com",
                        "destinationIP": "1.2.3.4",
                        "destinationPort": "443",
                        "network": "tcp",
                    },
                }
            ]
        }
        encoded = json.dumps(value).encode()
        return MihomoResponse(200, {"content-length": str(len(encoded))}, encoded)

    adapter = MihomoAdapter(transport=transport)
    result = adapter.get_connections(datetime.fromisoformat("2026-08-27T00:00:01+08:00"))
    assert len(result) == 1
    assert result[0].connection_id == "abc"
    assert result[0].chains == ("node", "Biuuu")
    assert result[0].download_bytes == 34


def test_adapter_raises_on_non_success() -> None:
    adapter = MihomoAdapter(transport=lambda *_: MihomoResponse(500, {}, b"broken"))
    with pytest.raises(MihomoError, match="HTTP 500"):
        adapter.get_configs()

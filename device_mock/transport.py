from __future__ import annotations

import socket
from contextlib import closing

from device_mock.config import Settings
from device_mock.protocol import decode_ndjson_line, encode_ndjson


def probe_connection(settings: Settings) -> None:
    with closing(
        socket.create_connection(
            (settings.ingestion_host, settings.ingestion_port),
            timeout=settings.connect_timeout_seconds,
        )
    ) as sock:
        sock.settimeout(settings.read_timeout_seconds)


def send_payload_and_read_response(settings: Settings, payload: dict) -> dict:
    request_bytes = encode_ndjson(payload)

    with closing(
        socket.create_connection(
            (settings.ingestion_host, settings.ingestion_port),
            timeout=settings.connect_timeout_seconds,
        )
    ) as sock:
        sock.settimeout(settings.write_timeout_seconds)
        sock.sendall(request_bytes)

        sock.settimeout(settings.read_timeout_seconds)
        response = _recv_line(sock)
        return decode_ndjson_line(response)


def _recv_line(sock: socket.socket) -> bytes:
    chunks: list[bytes] = []
    while True:
        chunk = sock.recv(4096)
        if not chunk:
            break
        newline_index = chunk.find(b"\n")
        if newline_index >= 0:
            chunks.append(chunk[:newline_index])
            break
        chunks.append(chunk)

    line = b"".join(chunks)
    if not line:
        raise ValueError("No response line received from ingestion node")
    return line

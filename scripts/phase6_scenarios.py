from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parent.parent
PYTHON_EXE = ROOT / ".venv" / "Scripts" / "python.exe"


@dataclass
class ScenarioResult:
    name: str
    passed: bool
    details: str


class NdjsonScenarioServer:
    def __init__(
        self,
        host: str,
        port: int,
        max_requests: int,
        responder: Callable[[int, dict[str, Any]], dict[str, Any] | None],
    ) -> None:
        self.host = host
        self.port = port
        self.max_requests = max_requests
        self.responder = responder
        self.requests: list[dict[str, Any]] = []
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def join(self, timeout: float = 10.0) -> None:
        if self.thread is not None:
            self.thread.join(timeout=timeout)

    def _run(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind((self.host, self.port))
            server.listen(5)
            handled = 0

            while handled < self.max_requests:
                conn, _ = server.accept()
                with conn:
                    conn.settimeout(3)
                    line = self._recv_line(conn)
                    if not line:
                        handled += 1
                        continue
                    request = json.loads(line.decode("utf-8"))
                    self.requests.append(request)
                    response = self.responder(handled, request)
                    if response is not None:
                        conn.sendall((json.dumps(response) + "\n").encode("utf-8"))
                    handled += 1

    @staticmethod
    def _recv_line(conn: socket.socket) -> bytes:
        chunks: list[bytes] = []
        while True:
            chunk = conn.recv(4096)
            if not chunk:
                break
            newline_index = chunk.find(b"\n")
            if newline_index >= 0:
                chunks.append(chunk[:newline_index])
                break
            chunks.append(chunk)
        return b"".join(chunks)


def run_client(port: int, max_cycles: int, timeout: int = 20) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.update(
        {
            "DEVICE_SERIAL_NUMBER": "ASSIGN-BME688-0001",
            "INGESTION_HOST": "127.0.0.1",
            "INGESTION_PORT": str(port),
            "REPORT_INTERVAL_SECONDS": "1",
            "CONNECT_TIMEOUT_SECONDS": "1",
            "READ_TIMEOUT_SECONDS": "1",
            "WRITE_TIMEOUT_SECONDS": "1",
            "RECONNECT_BACKOFF_INITIAL_SECONDS": "0.2",
            "RECONNECT_BACKOFF_MAX_SECONDS": "0.5",
            "COMMAND_DEDUP_TTL_SECONDS": "2700",
            "COMMAND_DEDUP_MAX_ENTRIES": "1000",
            "MAX_CYCLES": str(max_cycles),
            "LOG_LEVEL": "INFO",
        }
    )
    return subprocess.run(
        [str(PYTHON_EXE), "main.py"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def scenario_telemetry_no_commands(port: int) -> ScenarioResult:
    server = NdjsonScenarioServer(
        host="127.0.0.1",
        port=port,
        max_requests=1,
        responder=lambda _idx, _req: {"ok": True, "commands": []},
    )
    server.start()
    result = run_client(port=port, max_cycles=1)
    server.join()

    passed = (
        result.returncode == 0
        and len(server.requests) == 1
        and "acks" not in server.requests[0]
        and server.requests[0].get("protocol_version") == "v1"
    )
    details = f"returncode={result.returncode} requests={len(server.requests)}"
    return ScenarioResult("telemetria_sem_comandos", passed, details)


def scenario_ack_success_and_sent(port: int) -> ScenarioResult:
    command_id = "cmd-set-1"

    def responder(idx: int, _req: dict[str, Any]) -> dict[str, Any]:
        if idx == 0:
            return {
                "ok": True,
                "commands": [
                    {
                        "command_id": command_id,
                        "type": "SET_REPORT_INTERVAL",
                        "payload": {"report_interval_seconds": 2},
                    }
                ],
            }
        return {"ok": True, "commands": []}

    server = NdjsonScenarioServer("127.0.0.1", port, 2, responder)
    server.start()
    result = run_client(port=port, max_cycles=2)
    server.join()

    second_acks = server.requests[1].get("acks", []) if len(server.requests) > 1 else []
    ack_ok = any(
        ack.get("command_id") == command_id and ack.get("status") == "acknowledged"
        for ack in second_acks
    )
    passed = result.returncode == 0 and len(server.requests) == 2 and ack_ok
    return ScenarioResult(
        "ack_sucesso_e_marcado_sent",
        passed,
        f"returncode={result.returncode} second_acks={second_acks}",
    )


def scenario_ack_failure_incomplete_payload(port: int) -> ScenarioResult:
    command_id = "cmd-bad-interval"

    def responder(idx: int, _req: dict[str, Any]) -> dict[str, Any]:
        if idx == 0:
            return {
                "ok": True,
                "commands": [
                    {
                        "command_id": command_id,
                        "type": "SET_REPORT_INTERVAL",
                        "payload": {},
                    }
                ],
            }
        return {"ok": True, "commands": []}

    server = NdjsonScenarioServer("127.0.0.1", port, 2, responder)
    server.start()
    result = run_client(port=port, max_cycles=2)
    server.join()

    second_acks = server.requests[1].get("acks", []) if len(server.requests) > 1 else []
    ack_failed = any(
        ack.get("command_id") == command_id
        and ack.get("status") == "failed"
        and ack.get("error") == "missing_report_interval_seconds"
        for ack in second_acks
    )
    passed = result.returncode == 0 and len(server.requests) == 2 and ack_failed
    return ScenarioResult(
        "ack_failed_payload_incompleto",
        passed,
        f"returncode={result.returncode} second_acks={second_acks}",
    )


def scenario_reconnect_after_drop(port: int) -> ScenarioResult:
    def responder(idx: int, _req: dict[str, Any]) -> dict[str, Any] | None:
        if idx == 0:
            return None
        return {"ok": True, "commands": []}

    server = NdjsonScenarioServer("127.0.0.1", port, 2, responder)
    server.start()
    result = run_client(port=port, max_cycles=2)
    server.join()

    passed = (
        result.returncode == 0
        and len(server.requests) == 2
        and "Roundtrip failed" in result.stderr
        and "Cycle done" in result.stderr
    )
    return ScenarioResult(
        "reconexao_apos_queda",
        passed,
        f"returncode={result.returncode} requests={len(server.requests)}",
    )


def scenario_duplicate_command_id_ignored(port: int) -> ScenarioResult:
    duplicate_id = "cmd-dup-1"

    def responder(idx: int, _req: dict[str, Any]) -> dict[str, Any]:
        if idx in (0, 1):
            return {
                "ok": True,
                "commands": [
                    {
                        "command_id": duplicate_id,
                        "type": "CALIBRATE",
                        "payload": {},
                    }
                ],
            }
        return {"ok": True, "commands": []}

    server = NdjsonScenarioServer("127.0.0.1", port, 3, responder)
    server.start()
    result = run_client(port=port, max_cycles=3)
    server.join()

    third_acks = server.requests[2].get("acks", []) if len(server.requests) > 2 else []
    duplicate_ignored = len(third_acks) == 0
    warning_seen = "Ignoring duplicate command" in result.stderr
    passed = result.returncode == 0 and len(server.requests) == 3 and duplicate_ignored and warning_seen
    return ScenarioResult(
        "command_id_duplicado_ignorado",
        passed,
        f"returncode={result.returncode} third_acks={third_acks}",
    )


def scenario_duplicate_message_id_backend_idempotency(port: int) -> ScenarioResult:
    seen_ids: set[str] = set()

    def responder(_idx: int, req: dict[str, Any]) -> dict[str, Any]:
        message_id = str(req.get("message_id"))
        duplicate = message_id in seen_ids
        seen_ids.add(message_id)
        return {"ok": True, "commands": [], "duplicate": duplicate}

    server = NdjsonScenarioServer("127.0.0.1", port, 2, responder)
    server.start()

    fixed_id = "00000000-0000-4000-8000-000000000001"
    payload = {
        "protocol_version": "v1",
        "message_id": fixed_id,
        "serial_number": "ASSIGN-BME688-0001",
        "telemetry": {"readings": []},
        "presence": {"is_online": True, "seen_at": "2026-03-11T12:00:00Z"},
        "acks": [],
    }

    first = _send_ndjson_request(port, payload)
    second = _send_ndjson_request(port, payload)
    server.join()

    passed = first.get("duplicate") is False and second.get("duplicate") is True
    return ScenarioResult(
        "message_id_duplicado_idempotencia_backend",
        passed,
        f"first_duplicate={first.get('duplicate')} second_duplicate={second.get('duplicate')}",
    )


def _send_ndjson_request(port: int, payload: dict[str, Any]) -> dict[str, Any]:
    with socket.create_connection(("127.0.0.1", port), timeout=3) as sock:
        sock.settimeout(3)
        sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
        line = NdjsonScenarioServer._recv_line(sock)
    return json.loads(line.decode("utf-8"))


def main() -> int:
    scenarios = [
        scenario_telemetry_no_commands,
        scenario_ack_success_and_sent,
        scenario_ack_failure_incomplete_payload,
        scenario_reconnect_after_drop,
        scenario_duplicate_command_id_ignored,
        scenario_duplicate_message_id_backend_idempotency,
    ]

    results: list[ScenarioResult] = []
    base_port = 20000
    for index, scenario in enumerate(scenarios):
        port = base_port + index
        try:
            result = scenario(port)
        except (AssertionError, OSError, subprocess.SubprocessError, TimeoutError) as exc:
            result = ScenarioResult(scenario.__name__, False, f"exception={exc}")
        results.append(result)
        status = "PASS" if result.passed else "FAIL"
        print(f"[{status}] {result.name}: {result.details}")
        time.sleep(0.1)

    failures = [item for item in results if not item.passed]
    print(f"\nTotal: {len(results)} | Passed: {len(results) - len(failures)} | Failed: {len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

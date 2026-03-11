from __future__ import annotations

import json
import random
from datetime import UTC, datetime
from typing import Any

def utc_iso8601_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def build_cycle_payload(
    serial_number: str,
    message_id: str,
    pending_acks: list[dict[str, str]],
) -> dict[str, Any]:
    now_utc = utc_iso8601_now()
    temperature = round(random.uniform(22.0, 27.0), 1)
    humidity = round(random.uniform(45.0, 55.0), 1)
    pressure = round(random.uniform(995.0, 1025.0), 1)
    gas_resistance = round(random.uniform(8.0, 35.0), 2)
    iaq_index = round(random.uniform(25.0, 120.0), 1)
    voc_ppb = round(random.uniform(20.0, 350.0), 1)
    co2_equivalent = round(random.uniform(420.0, 1100.0), 1)

    payload = {
        "protocol_version": "v1",
        "message_id": message_id,
        "serial_number": serial_number,
        "telemetry": {
            "readings": [
                {
                    "recorded_at": now_utc,
                    "temperature": temperature,
                    "humidity": humidity,
                    "pressure": pressure,
                    "gas_resistance": gas_resistance,
                    "iaq_index": iaq_index,
                    "voc_ppb": voc_ppb,
                    "co2_equivalent": co2_equivalent,
                    "payload": {
                        "sensor_model": "BME688",
                        "firmware": "mock-1.0.0",
                        "sample_quality": random.choice(["good", "excellent"]),
                        "raw": {
                            "adc": random.randint(1200, 3200),
                            "heater_stable": random.choice([True, True, True, False]),
                        },
                    },
                }
            ]
        },
        "presence": {
            "is_online": True,
            "seen_at": now_utc,
        },
    }

    if pending_acks:
        payload["acks"] = pending_acks

    return payload


def encode_ndjson(payload: dict) -> bytes:
    return (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")


def decode_ndjson_line(line: bytes) -> dict:
    decoded = line.decode("utf-8").strip()
    if not decoded:
        raise ValueError("Empty NDJSON response line")
    parsed = json.loads(decoded)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object in response")
    return parsed


def extract_commands(response: dict[str, Any]) -> list[dict[str, Any]]:
    commands = response.get("commands", [])
    if not isinstance(commands, list):
        return []
    return [item for item in commands if isinstance(item, dict)]


def normalize_command(command: dict[str, Any]) -> dict[str, Any]:
    command_id = command.get("command_id") or command.get("id")
    command_type = command.get("type") or command.get("command_type")
    payload = command.get("payload")

    normalized: dict[str, Any] = {
        "command_id": command_id,
        "type": command_type,
    }
    if payload is not None:
        normalized["payload"] = payload
    return normalized

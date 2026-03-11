# Device Mock <-> Ingestion Node Protocol v1

This document defines the communication contract between the Python device mock and the Laravel ingestion node.

## 1) Transport

- Protocol: TCP socket
- Framing: NDJSON (one JSON object per line, terminated by `\n`)
- Direction:
  - Device mock -> ingestion node: telemetry/report payload
  - Ingestion node -> device mock: response payload (including `commands[]`)

## 2) Request Payload (device -> ingestion)

Every outbound message from device mock MUST include:

- `protocol_version` (string): fixed value `"v1"`
- `message_id` (string, UUID v4)
- `serial_number` (string)
- `telemetry` (object)
- `presence` (object)

`acks` handling rule:

- `acks` is optional in the payload.
- include `acks` only when there is at least one pending ACK item.
- do not send `acks: []`.

### Request schema (logical)

```json
{
  "protocol_version": "v1",
  "message_id": "uuid-v4",
  "serial_number": "ASSIGN-BME688-0001",
  "telemetry": {
    "readings": [
      {
        "recorded_at": "2026-03-11T12:00:00Z",
        "temperature": 24.1,
        "humidity": 50.2,
        "pressure": 1008.4,
        "gas_resistance": 14.8,
        "iaq_index": 63.2,
        "voc_ppb": 87.3,
        "co2_equivalent": 612.0,
        "payload": {
          "sensor_model": "BME688",
          "firmware": "mock-1.0.0",
          "sample_quality": "good",
          "raw": {
            "adc": 2450,
            "heater_stable": true
          }
        }
      }
    ]
  },
  "presence": {
    "is_online": true,
    "seen_at": "2026-03-11T12:00:00Z"
  },
  "acks": [
    {
      "command_id": "uuid-v4",
      "status": "acknowledged"
    }
  ]
}
```

### Timestamp rules

- `recorded_at` and `seen_at` MUST be UTC ISO8601 with `Z` suffix.
- Example valid value: `2026-03-11T12:00:00Z`
- Offsets like `+01:00` are not used in this protocol.

### Reading fields (v1)

- Base metrics: `temperature`, `humidity`
- Added metrics: `pressure`, `gas_resistance`, `iaq_index`, `voc_ppb`, `co2_equivalent`
- `payload` is a free JSON object for extra metadata/raw sensor values

## 3) Response Payload (ingestion -> device)

Response SHOULD include:

- `ok` (boolean)
- `commands` (array, can be empty)
- `error` (string, optional when `ok=false`)

### Response schema (logical)

```json
{
  "ok": true,
  "commands": [
    {
      "command_id": "uuid-v4",
      "type": "SET_REPORT_INTERVAL",
      "payload": {
        "report_interval_seconds": 10
      }
    }
  ]
}
```

Compatibility note:

- command identity/type can arrive as either `command_id`/`type` or `id`/`command_type`.
- device mock normalizes both forms internally before execution and ACK generation.

## 4) Supported commands (v1)

### SET_REPORT_INTERVAL

- `type`: `SET_REPORT_INTERVAL`
- Required payload fields:
  - `report_interval_seconds` (integer)
- Validation:
  - required field must exist
  - type must be integer
  - allowed range: `1..3600`

### REBOOT

- `type`: `REBOOT`
- Payload: optional/ignored for v1
- Behavior:
  - command is executed in runtime simulation
  - runtime state is reset (`runtime_cycle_count`, calibration runtime markers)
  - static identity/config is preserved (`serial_number`, current env-based settings)
  - ACK is sent on the next reporting cycle (not in the same response round)

### CALIBRATE

- `type`: `CALIBRATE`
- Payload: optional for v1
- Behavior:
  - simulate calibration result
  - ACK is sent on the next reporting cycle

## 5) ACK contract (device -> ingestion)

Each processed command generates exactly one ACK entry in a subsequent device payload.

### ACK success

```json
{
  "command_id": "uuid-v4",
  "status": "acknowledged"
}
```

### ACK failure

```json
{
  "command_id": "uuid-v4",
  "status": "failed",
  "error": "descriptive_error_code_or_message"
}
```

Failure examples:

- `missing_report_interval_seconds`
- `invalid_report_interval_type`
- `report_interval_out_of_range`
- `unsupported_command`

## 6) Idempotency and deduplication rules

- `message_id` identifies a report message attempt.
- Backend idempotency for duplicate `message_id` is expected and validated in scenario tests.
- Device-side command deduplication:
  - key: `command_id`
  - TTL: `45 minutes` (within allowed 30-60 min window)
  - memory cap: `max 1000 command_ids` in dedup cache
  - eviction policy: remove expired first, then oldest entries when over cap

## 7) Error handling expectations

- Unknown command type -> ACK `failed` with `error=unsupported_command`
- Valid command envelope but incomplete payload -> ACK `failed` with specific error
  - example: `SET_REPORT_INTERVAL` without `report_interval_seconds` -> `missing_report_interval_seconds`
- Malformed server JSON -> log error, keep client loop running, reconnect/retry according to runtime policy

## 8) Out of scope for v1

- Command prioritization
- Persistent ACK queue on disk
- Authentication/encryption at protocol layer

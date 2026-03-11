# Device Mock Python

## Setup

1. Create or reuse a virtual environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Copy `.env.example` to `.env` and adjust values.

## Run

```bash
python main.py
```

The current phase runs a continuous loop that sends NDJSON payloads, receives `commands[]`, executes handlers (`SET_REPORT_INTERVAL`, `REBOOT`, `CALIBRATE`), queues ACKs for the next cycle, and logs each cycle result.

Robustness in this phase:

- reconnect attempts with exponential backoff + jitter after roundtrip failures
- read/write/connect timeouts from environment configuration
- in-memory deduplication by `command_id` with TTL and max cache entries
- ACK queue retained between cycles

Stop with `Ctrl+C`.

For controlled test runs, you can set `MAX_CYCLES` to stop automatically after N cycles.

## Phase 6 Scenarios

Run the scenario checklist locally:

```bash
python scripts/phase6_scenarios.py
```

For a complete runbook (setup, run, env vars, troubleshooting), see `MVP_RELEASE.md`.

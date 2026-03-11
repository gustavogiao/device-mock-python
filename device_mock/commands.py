from __future__ import annotations

from typing import Any

from device_mock.state import DeviceState


def execute_command(command: dict[str, Any], state: DeviceState) -> dict[str, str]:
    command_id = str(command.get("command_id", ""))
    command_type = str(command.get("type", ""))

    if not command_id:
        return {"command_id": "", "status": "failed", "error": "missing_command_id"}
    if not command_type:
        return {"command_id": command_id, "status": "failed", "error": "missing_command_type"}

    if command_type == "SET_REPORT_INTERVAL":
        payload = command.get("payload") or {}
        if not isinstance(payload, dict):
            return {
                "command_id": command_id,
                "status": "failed",
                "error": "invalid_payload_type",
            }
        interval = payload.get("report_interval_seconds")
        if interval is None:
            return {
                "command_id": command_id,
                "status": "failed",
                "error": "missing_report_interval_seconds",
            }
        if not isinstance(interval, int):
            return {
                "command_id": command_id,
                "status": "failed",
                "error": "invalid_report_interval_type",
            }
        if interval < 1 or interval > 3600:
            return {
                "command_id": command_id,
                "status": "failed",
                "error": "report_interval_out_of_range",
            }
        state.report_interval_seconds = interval
        return {"command_id": command_id, "status": "acknowledged"}

    if command_type == "REBOOT":
        state.simulate_reboot()
        return {"command_id": command_id, "status": "acknowledged"}

    if command_type == "CALIBRATE":
        state.simulate_calibration()
        return {"command_id": command_id, "status": "acknowledged"}

    return {"command_id": command_id, "status": "failed", "error": "unsupported_command"}

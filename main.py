from __future__ import annotations

import logging
import json
import random
import socket
import sys
import time
from uuid import uuid4

from device_mock.commands import execute_command
from device_mock.config import load_settings
from device_mock.logging_config import configure_logging
from device_mock.protocol import build_cycle_payload, extract_commands, normalize_command
from device_mock.state import DeviceState
from device_mock.transport import send_payload_and_read_response


def main() -> int:
    configure_logging("INFO")
    logger = logging.getLogger("device_mock")

    try:
        settings = load_settings()
    except RuntimeError as exc:
        logger.error("Configuration error: %s", exc)
        return 2

    configure_logging(settings.log_level)
    logger.info("Device mock starting with config=%s", settings.as_safe_dict())

    state = DeviceState(
        serial_number=settings.device_serial_number,
        report_interval_seconds=settings.report_interval_seconds,
        command_dedup_ttl_seconds=settings.command_dedup_ttl_seconds,
        command_dedup_max_entries=settings.command_dedup_max_entries,
    )
    logger.info("Entering device loop")

    cycle = 0
    consecutive_failures = 0
    try:
        while True:
            cycle += 1
            state.on_cycle_start()
            message_id = str(uuid4())
            pending_acks = state.snapshot_acks()
            payload = build_cycle_payload(state.serial_number, message_id, pending_acks)
            logger.info(
                "Cycle start cycle=%s message_id=%s pending_acks_count=%s",
                cycle,
                message_id,
                len(pending_acks),
            )

            try:
                response = send_payload_and_read_response(settings, payload)
            except (socket.timeout, OSError, ValueError, json.JSONDecodeError) as exc:
                consecutive_failures += 1
                backoff_seconds = _compute_reconnect_backoff_seconds(
                    consecutive_failures,
                    settings.reconnect_backoff_initial_seconds,
                    settings.reconnect_backoff_max_seconds,
                )
                logger.error(
                    "Roundtrip failed cycle=%s host=%s port=%s failures=%s backoff_seconds=%.2f error=%s",
                    cycle,
                    settings.ingestion_host,
                    settings.ingestion_port,
                    consecutive_failures,
                    backoff_seconds,
                    exc,
                )
                if settings.max_cycles is not None and cycle >= settings.max_cycles:
                    logger.info("Reached max cycles after failure max_cycles=%s", settings.max_cycles)
                    return 1
                time.sleep(backoff_seconds)
                continue

            consecutive_failures = 0
            state.mark_acks_sent(len(pending_acks))
            acks_sent = len(pending_acks)
            commands = extract_commands(response)

            for raw_command in commands:
                command = normalize_command(raw_command)
                command_id = str(command.get("command_id", "") or "")
                if command_id and state.is_duplicate_command(command_id):
                    logger.warning(
                        "Ignoring duplicate command cycle=%s command_id=%s type=%s",
                        cycle,
                        command_id,
                        command.get("type"),
                    )
                    continue

                ack = execute_command(command, state)
                state.queue_ack(ack)
                state.mark_command_processed(command_id)
                logger.info(
                    "Command processed cycle=%s command_id=%s type=%s ack_status=%s",
                    cycle,
                    command_id,
                    command.get("type"),
                    ack.get("status"),
                )

            logger.info(
                "Cycle done cycle=%s message_id=%s ok=%s commands=%s queued_acks=%s acks_sent=%s report_interval=%s boot_count=%s",
                cycle,
                message_id,
                response.get("ok"),
                len(commands),
                len(state.pending_acks),
                acks_sent,
                state.report_interval_seconds,
                state.boot_count,
            )
            logger.debug("Response json=%s", response)

            if settings.max_cycles is not None and cycle >= settings.max_cycles:
                logger.info("Reached max cycles max_cycles=%s", settings.max_cycles)
                return 0

            time.sleep(state.report_interval_seconds)
    except KeyboardInterrupt:
        logger.info("Device mock stopped by user")
        return 0


def _compute_reconnect_backoff_seconds(
    consecutive_failures: int,
    base_seconds: float,
    max_seconds: float,
) -> float:
    exponent = max(consecutive_failures - 1, 0)
    candidate = min(max_seconds, base_seconds * (2**exponent))
    jitter_multiplier = random.uniform(0.85, 1.15)
    return max(0.1, min(max_seconds, candidate * jitter_multiplier))


if __name__ == "__main__":
    sys.exit(main())

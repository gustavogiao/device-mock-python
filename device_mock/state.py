from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import monotonic


Ack = dict[str, str]


@dataclass
class DeviceState:
    serial_number: str
    report_interval_seconds: int
    command_dedup_ttl_seconds: int
    command_dedup_max_entries: int
    pending_acks: deque[Ack] = field(default_factory=deque)
    processed_command_ids: OrderedDict[str, float] = field(default_factory=OrderedDict)
    boot_count: int = 1
    runtime_cycle_count: int = 0
    calibration_runs: int = 0
    last_calibrated_at: str | None = None

    def queue_ack(self, ack: Ack) -> None:
        self.pending_acks.append(ack)

    def snapshot_acks(self) -> list[Ack]:
        return list(self.pending_acks)

    def mark_acks_sent(self, sent_count: int) -> None:
        for _ in range(min(sent_count, len(self.pending_acks))):
            self.pending_acks.popleft()

    def on_cycle_start(self) -> None:
        self.runtime_cycle_count += 1

    def simulate_reboot(self) -> None:
        self.boot_count += 1
        self.runtime_cycle_count = 0
        self.calibration_runs = 0
        self.last_calibrated_at = None

    def simulate_calibration(self) -> None:
        self.calibration_runs += 1
        self.last_calibrated_at = (
            datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        )

    def is_duplicate_command(self, command_id: str, now: float | None = None) -> bool:
        if not command_id:
            return False
        current = monotonic() if now is None else now
        self._prune_processed_commands(current)
        return command_id in self.processed_command_ids

    def mark_command_processed(self, command_id: str, now: float | None = None) -> None:
        if not command_id:
            return
        current = monotonic() if now is None else now
        self._prune_processed_commands(current)
        if command_id in self.processed_command_ids:
            self.processed_command_ids.move_to_end(command_id)
            self.processed_command_ids[command_id] = current
            return
        self.processed_command_ids[command_id] = current
        self._enforce_processed_commands_cap()

    def _prune_processed_commands(self, now: float) -> None:
        cutoff = now - self.command_dedup_ttl_seconds
        expired_keys = [
            command_id
            for command_id, timestamp in self.processed_command_ids.items()
            if timestamp < cutoff
        ]
        for command_id in expired_keys:
            self.processed_command_ids.pop(command_id, None)

    def _enforce_processed_commands_cap(self) -> None:
        while len(self.processed_command_ids) > self.command_dedup_max_entries:
            self.processed_command_ids.popitem(last=False)

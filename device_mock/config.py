from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator


class Settings(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    device_serial_number: str = Field(min_length=1)
    ingestion_host: str = Field(min_length=1)
    ingestion_port: int = Field(ge=1, le=65535)
    report_interval_seconds: int = Field(ge=1, le=3600)
    connect_timeout_seconds: float = Field(default=5.0, gt=0, le=120)
    read_timeout_seconds: float = Field(default=5.0, gt=0, le=120)
    write_timeout_seconds: float = Field(default=5.0, gt=0, le=120)
    reconnect_backoff_initial_seconds: float = Field(default=1.0, gt=0, le=60)
    reconnect_backoff_max_seconds: float = Field(default=30.0, gt=0, le=300)
    command_dedup_ttl_seconds: int = Field(default=2700, ge=1800, le=3600)
    command_dedup_max_entries: int = Field(default=1000, ge=100, le=100000)
    max_cycles: int | None = Field(default=None, ge=1, le=1000000)
    log_level: str = Field(default="INFO")

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        normalized = value.upper()
        if normalized not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of: {', '.join(sorted(allowed))}")
        return normalized

    @model_validator(mode="after")
    def validate_backoff_bounds(self) -> "Settings":
        if self.reconnect_backoff_max_seconds < self.reconnect_backoff_initial_seconds:
            raise ValueError(
                "RECONNECT_BACKOFF_MAX_SECONDS must be >= RECONNECT_BACKOFF_INITIAL_SECONDS"
            )
        return self

    def as_safe_dict(self) -> dict[str, Any]:
        return {
            "device_serial_number": self.device_serial_number,
            "ingestion_host": self.ingestion_host,
            "ingestion_port": self.ingestion_port,
            "report_interval_seconds": self.report_interval_seconds,
            "connect_timeout_seconds": self.connect_timeout_seconds,
            "read_timeout_seconds": self.read_timeout_seconds,
            "write_timeout_seconds": self.write_timeout_seconds,
            "reconnect_backoff_initial_seconds": self.reconnect_backoff_initial_seconds,
            "reconnect_backoff_max_seconds": self.reconnect_backoff_max_seconds,
            "command_dedup_ttl_seconds": self.command_dedup_ttl_seconds,
            "command_dedup_max_entries": self.command_dedup_max_entries,
            "max_cycles": self.max_cycles,
            "log_level": self.log_level,
        }


def load_settings() -> Settings:
    load_dotenv(override=False)
    raw_max_cycles = os.getenv("MAX_CYCLES")
    normalized_max_cycles = raw_max_cycles.strip() if raw_max_cycles is not None else None
    if normalized_max_cycles == "":
        normalized_max_cycles = None

    env_data = {
        "device_serial_number": os.getenv("DEVICE_SERIAL_NUMBER"),
        "ingestion_host": os.getenv("INGESTION_HOST"),
        "ingestion_port": os.getenv("INGESTION_PORT"),
        "report_interval_seconds": os.getenv("REPORT_INTERVAL_SECONDS"),
        "connect_timeout_seconds": os.getenv("CONNECT_TIMEOUT_SECONDS", "5"),
        "read_timeout_seconds": os.getenv("READ_TIMEOUT_SECONDS", "5"),
        "write_timeout_seconds": os.getenv("WRITE_TIMEOUT_SECONDS", "5"),
        "reconnect_backoff_initial_seconds": os.getenv("RECONNECT_BACKOFF_INITIAL_SECONDS", "1"),
        "reconnect_backoff_max_seconds": os.getenv("RECONNECT_BACKOFF_MAX_SECONDS", "30"),
        "command_dedup_ttl_seconds": os.getenv("COMMAND_DEDUP_TTL_SECONDS", "2700"),
        "command_dedup_max_entries": os.getenv("COMMAND_DEDUP_MAX_ENTRIES", "1000"),
        "max_cycles": normalized_max_cycles,
        "log_level": os.getenv("LOG_LEVEL", "INFO"),
    }

    try:
        return Settings.model_validate(env_data)
    except ValidationError as exc:
        raise RuntimeError(f"Invalid environment configuration: {exc}") from exc

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class AppConfig:
    serial_port: str = "/dev/ttyAMA0"
    serial_baudrate: int = 115200
    synth_dir: Path = Path("synth")
    midi_scan_interval: float = 5.0
    shutdown_timeout: float = 5.0
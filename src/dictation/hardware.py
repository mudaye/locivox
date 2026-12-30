"""What this computer has to offer: processor, memory, graphics card, power."""

from __future__ import annotations

import os
import platform
from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class Hardware:
    cores: int
    ram_mb: int
    cuda: bool

    @property
    def threads(self) -> int:
        # More threads than physical cores slows inference down. Leave one core
        # free on bigger machines so the app being dictated into stays usable.
        return max(1, self.cores - 1) if self.cores > 4 else max(1, self.cores)

    @property
    def signature(self) -> str:
        return f"{platform.machine()}-{self.cores}c-{self.ram_mb // 1024}g-{int(self.cuda)}"


def detect() -> Hardware:
    return Hardware(
        cores=psutil.cpu_count(logical=False) or os.cpu_count() or 2,
        ram_mb=psutil.virtual_memory().total // (1024 * 1024),
        cuda=_has_cuda(),
    )


def _has_cuda() -> bool:
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # not installed, or the driver is broken: use the CPU
        return False


def available_ram_mb() -> int:
    return psutil.virtual_memory().available // (1024 * 1024)


def plugged_in() -> bool:
    try:
        battery = psutil.sensors_battery()
    except Exception:
        return True
    return battery is None or bool(battery.power_plugged)


def cpu_busy(threshold: float = 40.0) -> bool:
    return psutil.cpu_percent(interval=0.5) > threshold

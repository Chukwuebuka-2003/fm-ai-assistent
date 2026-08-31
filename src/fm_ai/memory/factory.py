from __future__ import annotations

import sys

from fm_ai.memory.linux import LinuxProcessReader
from fm_ai.memory.reader import ProcessMemoryReader
from fm_ai.memory.windows import WindowsProcessReader


def create_process_reader(pid: int) -> ProcessMemoryReader:
    if sys.platform.startswith("linux"):
        return LinuxProcessReader(pid)
    if sys.platform == "win32":
        return WindowsProcessReader(pid)
    raise OSError(f"Unsupported platform: {sys.platform}")

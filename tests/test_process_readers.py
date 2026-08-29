import ctypes
import os

import pytest

from fm_ai.memory.factory import create_process_reader
from fm_ai.memory.linux import LinuxProcessReader, parse_maps


def test_parse_linux_maps_preserves_permissions_and_path():
    regions = parse_maps("1000-2000 rw-p 00000000 00:00 0 /tmp/example\n")

    assert len(regions) == 1
    assert regions[0].start == 0x1000
    assert regions[0].end == 0x2000
    assert regions[0].readable
    assert regions[0].writable
    assert regions[0].path == "/tmp/example"


@pytest.mark.skipif(os.name != "posix", reason="Linux-only process memory test")
def test_linux_reader_reads_current_process_without_writing():
    payload = ctypes.create_string_buffer(b"FM26-read-only")

    with LinuxProcessReader(os.getpid()) as reader:
        read = reader.read_bytes(ctypes.addressof(payload), len(payload.raw))

    assert read == payload.raw
    assert create_process_reader(os.getpid()).platform == "linux"

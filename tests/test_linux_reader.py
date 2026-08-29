"""Linux process-reader coverage — /proc parsing with a stubbed filesystem."""

from __future__ import annotations

from pathlib import Path

import pytest

from fm_ai.memory.linux import LinuxProcessReader, parse_maps


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_maps_parses_proc_layout(tmp_path: Path) -> None:
    maps = _write(
        tmp_path / "proc" / "123" / "maps",
        "00400000-0040b000 r-xp 00000000 08:01 131161 /usr/bin/sleep\n7f000000-7f001000 rw-p 00000000 00:00 0 \n",
    )
    assert maps.is_file()
    regions = parse_maps(maps.read_text(encoding="utf-8"))
    assert len(regions) == 2
    assert regions[0].start == 0x400000
    assert regions[0].end == 0x40B000
    assert regions[0].readable is True
    assert regions[0].writable is False
    assert regions[0].path == "/usr/bin/sleep"
    assert regions[1].path == ""


def test_maps_skips_malformed_lines(tmp_path: Path) -> None:
    maps = _write(
        tmp_path / "proc" / "5" / "maps",
        "garbage-line\n00400000-0040b000 r-xp 00000000 08:01 1 /bin/ls\nalso-bad\n",
    )
    assert maps.is_file()
    regions = parse_maps(maps.read_text(encoding="utf-8"))
    assert len(regions) == 1
    assert regions[0].path == "/bin/ls"
    assert parse_maps("short line only") == []
    assert parse_maps("") == []


def _redirect_proc(monkeypatch: pytest.MonkeyPatch, proc: Path) -> None:
    import fm_ai.memory.linux as linux

    original_path = linux.Path

    def fake_path(p: str = "/proc") -> Path:
        if p == "/proc":
            return proc
        return original_path(p)

    monkeypatch.setattr(linux, "Path", fake_path)


def test_find_processes_reads_cmdline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proc = tmp_path / "proc"
    _write(proc / "101" / "comm", "fm26")
    _write(proc / "101" / "cmdline", "fm26\0--game\0")
    _write(proc / "102" / "comm", "other")
    _write(proc / "102" / "cmdline", "other\0")
    _redirect_proc(monkeypatch, proc)

    processes = LinuxProcessReader.find_processes("fm26")
    assert [process.pid for process in processes] == [101]
    assert processes[0].cmdline == "fm26 --game"

    everything = LinuxProcessReader.find_processes("")
    assert {process.pid for process in everything} == {101, 102}


def test_find_processes_skips_unreadable_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proc = tmp_path / "proc"
    (proc / "77").mkdir(parents=True)
    _write(proc / "78" / "comm", "fm26")
    _write(proc / "78" / "cmdline", "fm26\0")
    _redirect_proc(monkeypatch, proc)

    processes = LinuxProcessReader.find_processes("fm")
    assert [process.pid for process in processes] == [78]


def test_reader_rejects_non_positive_pid() -> None:
    with pytest.raises(ValueError, match="positive"):
        LinuxProcessReader(0)
    with pytest.raises(ValueError, match="positive"):
        LinuxProcessReader(-1)

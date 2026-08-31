"""Resolve the output directory for created FM26 shortlist files.

Java source: ``com.github.fmaiassistent.shortlist.ShortlistFileService``
``resolveOutputDirectory()`` — Steam installs write under
``~/Documents/Sports Interactive/Football Manager 26/shortlists``; Proton
prefixes fall back to a per-launch directory next to the executable. When
``availablePath`` collides with an existing file, Java appends ``-2``,
``-3`` … until a free slot is found.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterable
from pathlib import Path

_DOCUMENTS = Path("Documents")
_SPORTS_INTERACTIVE = Path("Sports Interactive")
_FM26 = Path("Football Manager 26")
_SHORTLISTS = Path("shortlists")


def _home() -> Path:
    home = os.environ.get("HOME") or os.environ.get("USERPROFILE") or str(Path.home())
    return Path(home)


def _documents_root() -> Path:
    if sys.platform == "win32":
        return _home() / _DOCUMENTS
    return _home() / _DOCUMENTS


def _is_proton() -> bool:
    return any(env in os.environ for env in ("STEAM_COMPAT_DATA_PATH", "STEAM_COMPAT_TOOL_PATHS"))


def _proton_root() -> Path | None:
    """Return the Proton prefix root if the process is running under one."""
    proton_path = os.environ.get("STEAM_COMPAT_DATA_PATH")
    if proton_path:
        return Path(proton_path)
    if _is_proton():
        return _home() / ".steam" / "steam"
    return None


def preferred_paths() -> tuple[Path, ...]:
    """Yield all candidate output directories in preference order."""
    candidates: list[Path] = []
    documents = _documents_root()
    candidates.append(documents / _SPORTS_INTERACTIVE / _FM26 / _SHORTLISTS)
    proton = _proton_root()
    if proton is not None:
        candidates.append(
            proton / "pfx" / "drive_c" / "users" / "steamuser" / "Documents" / _SPORTS_INTERACTIVE / _FM26 / _SHORTLISTS
        )
    candidates.append(Path.cwd() / "shortlists")
    return tuple(candidates)


def _safe_name(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip("-.")
    if not safe:
        raise ValueError("shortlistName must contain at least one filename character")
    return safe[:100]


def available_path(directory: Path, name: str, suffix: str = ".fmf") -> Path:
    """Return ``directory/<name><suffix>`` with ``-N`` suffix on collision."""
    base = directory / f"{_safe_name(name)}{suffix}"
    if not base.exists():
        return base
    counter = 2
    while True:
        candidate = directory / f"{_safe_name(name)}-{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def resolve_output_directory(existing: Iterable[Path] | None = None) -> Path:
    """Return the first writable output directory, creating it if necessary.

    ``existing`` allows callers to inject additional candidate paths (e.g.
    a project-local shortlists directory used by tests).
    """
    candidates: list[Path] = list(existing or []) + list(preferred_paths())
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / f".fm-ai-write-test-{os.getpid()}"
            with probe.open("xb"):
                pass
            probe.unlink()
            return candidate
        except OSError:
            continue
    raise RuntimeError("No writable shortlist output directory could be resolved")


__all__ = [
    "available_path",
    "preferred_paths",
    "resolve_output_directory",
    "_safe_name",
]

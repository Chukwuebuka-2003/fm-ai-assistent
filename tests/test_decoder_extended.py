"""FM26 tactic decoder extended coverage — markdown, styles, validation."""

from __future__ import annotations

import dataclasses

import pytest

from fm_ai.tactic.fixtures import build_tactic_payload
from fm_ai.tactic.fm26_decoder import Fm26TacticDecoder


def _decode(name: str = "4-2-4-press"):
    return Fm26TacticDecoder().decode(build_tactic_payload(name))


def test_decode_minimal_tactic_payload() -> None:
    decoded = _decode()
    assert decoded.name == "4-2-4-press"
    assert decoded.mentality
    assert decoded.tactical_style


def test_decode_rejects_non_tactic_data() -> None:
    with pytest.raises(ValueError, match="not a supported FM26 tactic"):
        Fm26TacticDecoder().decode(b"definitely-not-a-tactic-at-all-which-is-long")


def test_decode_rejects_short_payload() -> None:
    with pytest.raises(ValueError, match="not a supported FM26 tactic"):
        Fm26TacticDecoder().decode(b"short")


def test_decode_rejects_damaged_name_length() -> None:
    payload = bytearray(build_tactic_payload("x"))
    payload[16:20] = (0).to_bytes(4, "little")
    with pytest.raises(ValueError, match="name is damaged"):
        Fm26TacticDecoder().decode(bytes(payload))


def test_markdown_contains_sections() -> None:
    markdown = _decode().markdown()
    assert "Tactical style:" in markdown
    assert "Mentality:" in markdown
    assert "### Core team instructions" in markdown
    assert "### In possession" in markdown
    assert "### Out of possession" in markdown


def test_markdown_is_deterministic() -> None:
    decoded = _decode("press")
    assert decoded.markdown() == decoded.markdown()


def test_role_selections_present_in_both_phases() -> None:
    decoded = _decode()
    assert len(decoded.in_possession) >= 1
    assert len(decoded.out_of_possession) >= 1


def test_decoded_tactic_is_dataclass() -> None:
    assert dataclasses.is_dataclass(_decode())


def test_rejects_truncated_settings() -> None:
    payload = build_tactic_payload("press")
    with pytest.raises(ValueError, match="truncated|damaged|not a supported|incomplete|no player roles"):
        Fm26TacticDecoder().decode(payload[:40])

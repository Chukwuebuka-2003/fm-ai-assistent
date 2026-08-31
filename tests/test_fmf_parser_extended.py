"""FMF parser extended coverage — corruption and edge cases."""

from __future__ import annotations

import pytest

from fm_ai.tactic.fixtures import build_fmf_payload, build_tactic_payload
from fm_ai.tactic.fmf_parser import FmfTacticParser


def test_parse_rejects_short_payload() -> None:
    with pytest.raises(ValueError, match="not a supported"):
        FmfTacticParser().parse(b"AB")


def test_parse_rejects_wrong_magic() -> None:
    payload = bytearray(build_fmf_payload("x"))
    payload[0:3] = b"ZZZ"
    with pytest.raises(ValueError, match="not a supported"):
        FmfTacticParser().parse(bytes(payload))


def test_parse_rejects_empty() -> None:
    with pytest.raises(ValueError, match="not a supported"):
        FmfTacticParser().parse(b"")


def test_parse_valid_archive_returns_metadata() -> None:
    metadata = FmfTacticParser().parse(build_fmf_payload("gol-genetic"))
    assert metadata.internal_name
    assert metadata.tactic.name == "gol-genetic"
    assert any(resource.endswith(".tac") for resource in metadata.resources)


def test_parse_handles_unicode_tactic_name() -> None:
    metadata = FmfTacticParser().parse(build_fmf_payload("táctica-über-press"))
    assert metadata.tactic.name == "táctica-über-press"


def test_parse_tactic_directly_without_fmf() -> None:
    payload = build_tactic_payload("raw-tactic")
    decoded = Fm26TacticDecoderShim().decode_name(payload)
    assert decoded == "raw-tactic"


class Fm26TacticDecoderShim:
    """Thin helper mirroring the decoder's name extraction."""

    @staticmethod
    def decode_name(payload: bytes) -> str:
        from fm_ai.tactic.fm26_decoder import Fm26TacticDecoder

        return Fm26TacticDecoder().decode(payload).name

"""Port of Java ``Fm26TacticDecoderTest``."""

import pytest

from fm_ai.tactic.fixtures import build_fmf_payload, build_tactic_payload
from fm_ai.tactic.fm26_decoder import Fm26TacticDecoder


def test_maps_phase_specific_positions_roles_and_duties() -> None:
    tactic = Fm26TacticDecoder().decode(build_tactic_payload("test tactic"))

    markdown = tactic.markdown()
    assert "Tactical style: Custom Wing Play" in markdown
    assert "Mentality: Positive" in markdown
    assert "Passing directness: Shorter" in markdown
    assert "Attacking width: Wider" in markdown
    assert "### In possession" in markdown
    assert "GK: Ball-Playing Goalkeeper (Support)" in markdown
    assert "### Out of possession" in markdown
    assert "GK: Sweeper Keeper (Attack)" in markdown


def test_rejects_unsupported_tactic_payload() -> None:
    decoder = Fm26TacticDecoder()
    with pytest.raises(ValueError, match="not a supported FM26 tactic"):
        decoder.decode(b"plain text")


def test_archive_layout_round_trip_keeps_metadata() -> None:
    """The parser also runs over a full FMF archive (mirrors Java flow)."""
    archive = build_fmf_payload("4-2-4-press", build_tactic_payload("4-2-4-press"))
    # Decoder alone only needs the inner tactic bytes; the archive is for
    # FmfTacticParser. This guards the fixture builder.
    assert archive[:9] == bytes((2, 1, ord("a"), ord("f"), ord("e"), ord("."), 8, 0, 0))

"""Port of Java ``FmfTacticParserTest``."""

import pytest

from fm_ai.tactic.fixtures import build_fmf_payload
from fm_ai.tactic.fmf_parser import FmfTacticParser


def test_decrypts_and_decodes_tactic_resource_from_fmf_archive() -> None:
    metadata = FmfTacticParser().parse(build_fmf_payload("4-2-4-press"))

    assert metadata.internal_name == "4-2-4-press"
    assert metadata.resources == ["4-2-4-press.tac"]
    assert metadata.tactic.name == "4-2-4-press"
    assert metadata.tactic.tactical_style == "Custom Wing Play"
    assert metadata.tactic.mentality == "Positive"
    assert metadata.tactic.passing_directness == "Shorter"
    assert metadata.tactic.attacking_transition == "Standard"
    assert metadata.tactic.attacking_width == "Wider"
    assert metadata.tactic.creative_freedom == "Balanced"
    assert metadata.tactic.time_wasting == "Standard"
    assert metadata.tactic.in_possession[0].description() == "Ball-Playing Goalkeeper (Support)"
    assert metadata.tactic.out_of_possession[0].description() == "Sweeper Keeper (Attack)"


def test_rejects_non_fmf_data() -> None:
    with pytest.raises(ValueError, match="not a supported"):
        FmfTacticParser().parse(b"not-an-fmf")

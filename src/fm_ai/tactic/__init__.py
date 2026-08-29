"""FM26 tactic decoding — archive parsing + position / role / duty mapping."""

from fm_ai.tactic.context import TacticContext, TacticContextProperties
from fm_ai.tactic.definition import PhaseRole, TacticDefinition, TacticSlot
from fm_ai.tactic.fm26_decoder import Fm26TacticDecoder
from fm_ai.tactic.fmf_parser import FmfMetadata, FmfTacticParser
from fm_ai.tactic.service import TacticContextRepository, TacticContextService

__all__ = [
    "Fm26TacticDecoder",
    "FmfMetadata",
    "FmfTacticParser",
    "PhaseRole",
    "TacticContext",
    "TacticContextProperties",
    "TacticContextRepository",
    "TacticContextService",
    "TacticDefinition",
    "TacticSlot",
]

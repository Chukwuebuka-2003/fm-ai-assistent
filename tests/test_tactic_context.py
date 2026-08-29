"""Port of Java ``TacticContextServiceTest``."""

import pytest

from fm_ai.tactic.context import SavedTactic, TacticContextProperties
from fm_ai.tactic.fixtures import build_fmf_payload
from fm_ai.tactic.fmf_parser import FmfTacticParser
from fm_ai.tactic.service import TacticContextRepository, TacticContextService


def _service(repository: TacticContextRepository | None = None) -> TacticContextService:
    return TacticContextService(
        FmfTacticParser(),
        TacticContextProperties(max_file_size=20 * 1024 * 1024, max_context_characters=16_000),
        repository,
    )


def test_uploaded_fmf_is_decoded_and_enriches_agent_prompt() -> None:
    service = _service()
    context = service.load_uploads({"tactic.fmf": build_fmf_payload("4-2-4-press")})

    assert context.title == "4-2-4-press"
    assert context.imported_files == ["tactic.fmf"]
    assert context.warnings == []
    assert context.definition is not None
    assert len(context.definition.slots) == 1
    assert context.definition.slots[0].in_possession is not None
    assert context.definition.slots[0].in_possession.role == "Ball-Playing Goalkeeper"
    assert context.definition.slots[0].out_of_possession is not None
    assert context.definition.slots[0].out_of_possession.role == "Sweeper Keeper"
    assert "4-2-4-press.tac" in context.markdown
    assert "Ball-Playing Goalkeeper (Support)" in context.markdown
    assert "Sweeper Keeper (Attack)" in context.markdown
    enriched_first = service.enrich("codex:thread-1", "How can I improve it?")
    assert "<fm26_tactic_context>" in enriched_first
    assert "How can I improve it?" in enriched_first
    # Same key/version → no repeat delivery.
    assert service.enrich("codex:thread-1", "And defensively?") == "And defensively?"
    # Different key → delivered again.
    refreshed = service.enrich("antigravity:conversation-1", "Review this")
    assert "<fm26_tactic_context>" in refreshed


def test_rejects_anything_other_than_one_fmf_upload() -> None:
    service = _service()
    with pytest.raises(ValueError, match="Only a Football Manager .fmf tactic file can be uploaded"):
        service.load_uploads({"tactic.xml": b"<tactic/>"})
    with pytest.raises(ValueError, match="Upload exactly one Football Manager .fmf tactic file"):
        service.load_uploads({"one.fmf": b"\x01", "two.fmf": b"\x02"})


def test_uploaded_context_can_be_cleared() -> None:
    service = _service()
    service.load_uploads({"tactic.fmf": build_fmf_payload("press")})

    cleared = service.clear()
    assert not cleared.active
    assert service.enrich("copilot:session", "hello") == "hello"


def test_context_can_be_disabled_and_reenabled_without_clearing_tactic() -> None:
    service = _service()
    service.load_uploads({"tactic.fmf": build_fmf_payload("press")})
    assert "<fm26_tactic_context>" in service.enrich("codex:thread", "first")

    service.set_ai_context_enabled(False)
    assert service.current().active
    assert service.enrich("codex:other", "disabled") == "disabled"

    service.set_ai_context_enabled(True)
    enriched = service.enrich("codex:thread", "enabled again")
    assert "<fm26_tactic_context>" in enriched
    assert "enabled again" in enriched


def test_persists_fingerprint_and_restores_uploaded_tactic() -> None:
    repository = TacticContextRepository()
    first = _service(repository)
    loaded = first.load_uploads({"persistent.fmf": build_fmf_payload("persistent-press")})

    assert loaded.fingerprint is not None
    assert len(loaded.fingerprint) == 64
    assert repository._saved is not None

    restarted = _service(repository)
    restarted.restore_persisted_tactic()

    assert restarted.current().active
    assert restarted.current().title == "persistent-press"
    assert restarted.current().fingerprint == loaded.fingerprint

    restarted.clear()
    assert repository._saved is None


def test_corrupt_persisted_tactic_fails_closed_without_breaking_startup() -> None:
    repository = TacticContextRepository()
    repository.save(SavedTactic("broken.fmf", b"\x01\x02\x03", "old-fingerprint"))

    service = _service(repository)
    service.restore_persisted_tactic()

    assert not service.current().active
    assert len(service.current().warnings) == 1
    assert "upload it again" in service.current().warnings[0]

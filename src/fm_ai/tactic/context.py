from __future__ import annotations

from dataclasses import dataclass, field

from fm_ai.tactic.definition import TacticDefinition


@dataclass(frozen=True, slots=True)
class TacticContext:
    """The active FM26 tactic context exposed to the rest of the app."""

    version: int
    title: str
    source: str | None
    markdown: str | None
    imported_files: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    definition: TacticDefinition | None = None
    fingerprint: str | None = None

    @property
    def active(self) -> bool:
        return self.markdown is not None and bool(self.markdown.strip())

    @staticmethod
    def empty(version: int) -> TacticContext:
        return TacticContext(
            version=version,
            title="No tactic loaded",
            source=None,
            markdown=None,
            imported_files=[],
            warnings=[],
            definition=None,
            fingerprint=None,
        )


@dataclass(frozen=True, slots=True)
class TacticContextProperties:
    """Limits applied to user-supplied tactic data."""

    max_file_size: int = 20 * 1024 * 1024
    max_context_characters: int = 16_000

    def __post_init__(self) -> None:
        if self.max_file_size <= 0:
            object.__setattr__(self, "max_file_size", 20 * 1024 * 1024)
        if self.max_context_characters <= 0:
            object.__setattr__(self, "max_context_characters", 16_000)


@dataclass(frozen=True, slots=True)
class SavedTactic:
    """Persistence record for the most recently uploaded FMF tactic."""

    file_name: str
    fmf_data: bytes
    fingerprint: str

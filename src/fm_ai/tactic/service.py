from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path
from threading import RLock

from fm_ai.tactic.context import SavedTactic, TacticContext, TacticContextProperties
from fm_ai.tactic.definition import TacticDefinition
from fm_ai.tactic.fmf_parser import FmfMetadata, FmfTacticParser


class TacticContextRepository:
    """Minimal in-memory persistence for the most recent FMF tactic.

    Mirrors the Java ``TacticContextRepository`` interface — keep it small
    enough that real DB persistence can be swapped in later by providing a
    subclass.
    """

    def __init__(self) -> None:
        self._saved: SavedTactic | None = None

    def find_by_id(self, key: int) -> SavedTactic | None:
        if key != 1 or self._saved is None:
            return None
        return self._saved

    def save(self, saved: SavedTactic) -> SavedTactic:
        self._saved = saved
        return saved

    def delete_by_id(self, key: int) -> None:
        if key == 1:
            self._saved = None


class TacticContextService:
    """Single-tenant in-memory cache of the most recently loaded FMF tactic.

    Keeps parity with the Java service: versioned snapshots, AI-context
    delivery, truncation warnings, and optional persistence with a
    ``fail-closed`` restore behaviour.
    """

    def __init__(
        self,
        parser: FmfTacticParser,
        properties: TacticContextProperties | None = None,
        repository: TacticContextRepository | None = None,
    ) -> None:
        self._parser = parser
        self._properties = properties or TacticContextProperties()
        self._repository = repository
        self._version = 0
        self._current: TacticContext = TacticContext.empty(0)
        self._delivered_versions: dict[str, int] = {}
        self._ai_context_enabled = True
        self._lock = RLock()

    # ----------------------------------------------------------------- API

    def current(self) -> TacticContext:
        with self._lock:
            return self._current

    def ai_context_enabled(self) -> bool:
        return self._ai_context_enabled

    def set_ai_context_enabled(self, enabled: bool) -> None:
        with self._lock:
            if self._ai_context_enabled != enabled:
                self._ai_context_enabled = enabled
                self._delivered_versions.clear()

    def load_uploads(self, uploads: Mapping[str, bytes]) -> TacticContext:
        if not uploads:
            raise ValueError("Choose a Football Manager .fmf tactic file")
        if len(uploads) != 1:
            raise ValueError("Upload exactly one Football Manager .fmf tactic file")
        ((file_name, data),) = uploads.items()
        safe_name = self._safe_file_name(file_name)
        if not safe_name.lower().endswith(".fmf"):
            raise ValueError("Only a Football Manager .fmf tactic file can be uploaded")
        if not data:
            raise ValueError(f"Tactic file is empty: {safe_name}")
        if len(data) > self._properties.max_file_size:
            raise ValueError(f"Tactic file is too large: {safe_name}")
        return self._build(safe_name, bytes(data), persist=True)

    def clear(self) -> TacticContext:
        with self._lock:
            if self._repository is not None:
                self._repository.delete_by_id(1)
            empty = TacticContext.empty(self._next_version())
            self._current = empty
            return empty

    def enrich(self, conversation_key: str, user_message: str) -> str:
        context = self.context_for(conversation_key)
        if not context:
            return user_message
        return f"{context}\n\nUser message:\n{user_message}"

    def context_for(self, conversation_key: str) -> str:
        with self._lock:
            if not self._ai_context_enabled:
                return ""
            context = self._current
            if not context.active:
                return ""
            previous = self._delivered_versions.get(conversation_key)
            self._delivered_versions[conversation_key] = context.version
            if previous is not None and previous == context.version:
                return ""
            markdown = context.markdown or ""
            return f"<fm26_tactic_context>\n{markdown}\n</fm26_tactic_context>"

    def restore_persisted_tactic(self) -> None:
        """Re-load the persisted tactic on startup.

        Mirrors the Java ``@PostConstruct`` behaviour: fail closed by leaving
        the context inactive with a warning when the saved FMF can't be
        decoded.
        """
        if self._repository is None:
            return
        saved = self._repository.find_by_id(1)
        if saved is None:
            return
        try:
            self._build(saved.file_name, saved.fmf_data, persist=False)
        except (ValueError, RuntimeError) as exc:
            warning = f"Saved tactic could not be restored; upload it again: {self._safe_message(exc)}"
            with self._lock:
                self._current = TacticContext(
                    version=self._next_version(),
                    title="Saved tactic unavailable",
                    source="local database",
                    markdown=None,
                    imported_files=[saved.file_name],
                    warnings=[warning],
                    definition=None,
                    fingerprint=saved.fingerprint,
                )

    # ----------------------------------------------------------------- helpers

    def _build(self, file_name: str, data: bytes, persist: bool) -> TacticContext:
        metadata: FmfMetadata = self._parser.parse(data)
        decoded = metadata.tactic
        title = decoded.name or file_name
        resources = "No named resources found" if not metadata.resources else ", ".join(metadata.resources)
        markdown = (
            f"# {title}\n\n"
            f"Source: uploaded {file_name}\n\n"
            f"## FMF archive metadata\n"
            f"Internal name: {metadata.internal_name}\n"
            f"Contained resources: {resources}\n\n"
            f"## Decoded FM26 tactic\n"
            f"{decoded.markdown()}\n"
        )
        warnings: list[str] = []
        if len(markdown) > self._properties.max_context_characters:
            markdown = markdown[: self._properties.max_context_characters] + "\n[Context truncated]\n"
            warnings = [f"Tactic context was truncated to {self._properties.max_context_characters} characters"]
        fingerprint = self._sha256(data)
        context = TacticContext(
            version=self._next_version(),
            title=title,
            source="browser upload",
            markdown=markdown,
            imported_files=[file_name],
            warnings=warnings,
            definition=TacticDefinition.from_decoded(metadata.tactic),
            fingerprint=fingerprint,
        )
        if persist and self._repository is not None:
            self._repository.save(SavedTactic(file_name, data, fingerprint))
        with self._lock:
            self._current = context
        return context

    def _next_version(self) -> int:
        with self._lock:
            self._version += 1
            return self._version

    @staticmethod
    def _sha256(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def _safe_message(exc: BaseException) -> str:
        message = str(exc)
        return message if message else exc.__class__.__name__

    @staticmethod
    def _safe_file_name(name: str) -> str:
        if not name or not name.strip():
            return "uploaded-tactic"
        try:
            return Path(name).name
        except (OSError, ValueError) as exc:
            raise ValueError("Invalid tactic file name") from exc

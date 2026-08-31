from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FM_AI_", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8080
    database_url: str = Field(
        default_factory=lambda: f"sqlite+aiosqlite:///{Path.home() / '.fm-ai-assistent' / 'fm-ai-assistent.sqlite'}"
    )
    data_directory: Path = Field(default_factory=lambda: Path.home() / ".fm-ai-assistent")

    def validate_binding(self, allow_external: bool = False) -> None:
        if self.host not in {"127.0.0.1", "::1", "localhost"} and not allow_external:
            raise ValueError("External binding requires --allow-external")

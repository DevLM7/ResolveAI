import os
import re
from dataclasses import dataclass, field

EMPLOYEE_ID_PATTERN = r"E[0-9]{3,8}"


class ServiceUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    employee_id: str = field(default_factory=lambda: os.getenv("DEMO_EMPLOYEE_ID", "E102").upper())
    embedding_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""), repr=False)
    chat_key: str = field(default_factory=lambda: os.getenv("CHAT_API_KEY", ""), repr=False)
    chat_url: str = field(default_factory=lambda: os.getenv("CHAT_BASE_URL", "https://api.openai.com/v1"))
    chat_model: str = field(default_factory=lambda: os.getenv("CHAT_MODEL", "gpt-4.1-mini"))
    embedding_model: str = field(
        default_factory=lambda: os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
    )
    voice_model_dir: str = field(default_factory=lambda: os.getenv("VOICE_MODEL_DIR", ""))
    handbook_only: bool = field(default_factory=lambda: os.getenv("HANDBOOK_ONLY") == "1")
    require_auth: bool = True

    def __post_init__(self) -> None:
        if not re.fullmatch(EMPLOYEE_ID_PATTERN, self.employee_id):
            raise ValueError("DEMO_EMPLOYEE_ID must be a valid employee ID.")


def database_params(role: str) -> dict[str, str | int]:
    return {
        "host": os.getenv("DB_HOST", "127.0.0.1"),
        "port": os.getenv("DB_PORT", "5432"),
        "dbname": os.getenv("DB_NAME", "resolveai"),
        "user": f"resolveai_{role}",
        "password": os.getenv(f"{role.upper()}_DB_PASSWORD", ""),
        "connect_timeout": 4,
        "options": "-c statement_timeout=5000",
    }

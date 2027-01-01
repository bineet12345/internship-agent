"""All configuration comes from environment variables (or backend/.env). No secrets in code."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore", env_ignore_empty=True)

    data_dir: Path = BACKEND_DIR / "data"
    database_url: str = ""  # empty = SQLite file inside data_dir
    encryption_key: str = ""  # empty = generated once and kept in data_dir/secret.key
    allowed_hosts: str = "localhost,127.0.0.1"
    enable_scheduler: bool = True

    # AI (all optional; the app falls back to rules when nothing is set)
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-6"
    openai_compat_api_key: str = ""
    openai_compat_base_url: str = "https://api.groq.com/openai/v1"
    openai_compat_model: str = "openai/gpt-oss-120b"

    # Discovery
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    himalayas_api_key: str = ""

    # Optional email notifications
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    notify_email: str = ""

    # Browser
    browser_channel: str = ""  # "chrome" uses your installed Chrome; empty uses Playwright's Chromium
    allow_private_urls: bool = False  # tests only: lets the agent open localhost pages

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'internships.db').as_posix()}"


@lru_cache
def get_config() -> Config:
    cfg = Config()
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    return cfg

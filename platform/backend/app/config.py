"""Settings, read once from environment variables (and an optional .env file next to the backend).

Every secret comes from the environment; nothing secret has a default that works in production.
See platform/README.md for the full list.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE lines). Real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        value = value.strip()
        if value[:1] in ('"', "'") and value[0] in value[1:]:
            value = value[1:value.index(value[0], 1)]       # quoted: keep everything inside the quotes
        else:
            value = value.split(' #', 1)[0].split('\t#', 1)[0].strip()  # drop an inline comment
        os.environ.setdefault(key.strip(), value)


_load_dotenv(BACKEND_DIR / '.env')


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {'1', 'true', 'yes', 'on'}


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: os.environ.get('APP_ENV', 'development'))
    database_url: str = field(default_factory=lambda: os.environ.get(
        'DATABASE_URL', f"sqlite:///{(BACKEND_DIR / 'data' / 'app.db').as_posix()}"))
    secret_key: str = field(default_factory=lambda: os.environ.get('SECRET_KEY', ''))
    token_hours: int = field(default_factory=lambda: _int('TOKEN_HOURS', 24 * 7))
    cookie_secure: bool = field(default_factory=lambda: _bool(
        'COOKIE_SECURE', os.environ.get('APP_ENV', 'development') == 'production'))
    cors_origins: tuple[str, ...] = field(default_factory=lambda: tuple(
        o.strip() for o in os.environ.get('CORS_ORIGINS', 'http://localhost:5173').split(',') if o.strip()))

    anthropic_api_key: str = field(default_factory=lambda: os.environ.get('ANTHROPIC_API_KEY', ''))
    anthropic_model: str = field(default_factory=lambda: os.environ.get('ANTHROPIC_MODEL', 'claude-opus-5-5'))
    ai_effort: str = field(default_factory=lambda: os.environ.get('AI_EFFORT', 'medium'))
    ai_enabled_override: str = field(default_factory=lambda: os.environ.get('AI_ENABLED', ''))

    upload_dir: Path = field(default_factory=lambda: Path(os.environ.get('UPLOAD_DIR', BACKEND_DIR / 'data' / 'uploads')))
    max_upload_mb: int = field(default_factory=lambda: _int('MAX_UPLOAD_MB', 5))

    discovery_enabled: bool = field(default_factory=lambda: _bool('DISCOVERY_ENABLED', True))
    discovery_interval_hours: int = field(default_factory=lambda: _int('DISCOVERY_INTERVAL_HOURS', 6))
    notify_min_score: int = field(default_factory=lambda: _int('NOTIFY_MIN_SCORE', 70))

    smtp_host: str = field(default_factory=lambda: os.environ.get('SMTP_HOST', ''))
    smtp_port: int = field(default_factory=lambda: _int('SMTP_PORT', 587))
    smtp_user: str = field(default_factory=lambda: os.environ.get('SMTP_USER', ''))
    smtp_password: str = field(default_factory=lambda: os.environ.get('SMTP_PASSWORD', ''))
    smtp_from: str = field(default_factory=lambda: os.environ.get('SMTP_FROM', ''))

    frontend_dist: Path = field(default_factory=lambda: Path(os.environ.get(
        'FRONTEND_DIST', BACKEND_DIR.parent / 'frontend' / 'dist')))

    @property
    def is_production(self) -> bool:
        return self.env == 'production'

    @property
    def ai_enabled(self) -> bool:
        if self.ai_enabled_override:
            return self.ai_enabled_override.lower() in {'1', 'true', 'yes', 'on'}
        # An `ant auth login` profile also works with the SDK, so a key isn't strictly required;
        # AI_ENABLED=true turns AI on without one.
        return bool(self.anthropic_api_key)

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)


def _build() -> Settings:
    s = Settings()
    if s.is_production and len(s.secret_key) < 32:
        raise RuntimeError('SECRET_KEY must be set to at least 32 characters when APP_ENV=production')
    if not s.secret_key:
        # Development only: a random key kept in data/ so sign-ins survive a restart.
        key_file = BACKEND_DIR / 'data' / '.dev_secret_key'
        try:
            key = key_file.read_text().strip() if key_file.exists() else ''
            if len(key) < 32:
                key = secrets.token_urlsafe(48)
                key_file.parent.mkdir(parents=True, exist_ok=True)
                key_file.write_text(key)
        except OSError:
            key = secrets.token_urlsafe(48)
        object.__setattr__(s, 'secret_key', key)
    return s


settings = _build()

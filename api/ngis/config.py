"""Runtime settings, read once from the environment.

Every value has a safe local default so `uvicorn ngis.main:app` works with
zero setup (SQLite + local media folder). Production sets the env vars.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

API_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = API_DIR.parent


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


def _jwt_secret() -> str:
    """A fixed secret from the env in prod; locally a random one persisted to
    a gitignored file so logins survive restarts."""
    env = os.environ.get("NGIS_JWT_SECRET")
    if env:
        return env
    path = API_DIR / "data" / ".jwt-secret"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_urlsafe(48))
        path.chmod(0o600)
    return path.read_text().strip()


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: os.environ.get(
        "NGIS_DATABASE_URL", f"sqlite:///{API_DIR / 'data' / 'ngis_api.db'}"))
    media_dir: Path = field(default_factory=lambda: Path(os.environ.get(
        "NGIS_MEDIA_DIR", str(API_DIR / "data" / "media"))))
    # "local" = files in media_dir. "db" = inside the database, for hosts whose
    # disk is wiped on restart (a photo is ~150 KB; move to object storage later).
    media_store: str = os.environ.get("NGIS_MEDIA_STORE", "local")
    # Postgres only. Log in with the URL's user, then work as this plain role,
    # in a schema of the same name. Needed on hosts like Supabase whose
    # standard user bypasses row-level security.
    db_role: str = os.environ.get("NGIS_DB_ROLE", "")
    db_pool: int = int(os.environ.get("NGIS_DB_POOL", "10"))
    jwt_secret: str = field(default_factory=_jwt_secret)
    session_hours: int = int(os.environ.get("NGIS_SESSION_HOURS", "12"))
    pairing_minutes: int = int(os.environ.get("NGIS_PAIRING_MINUTES", "15"))
    gemini_api_key: str = os.environ.get("GEMINI_API_KEY", "")
    gemini_model: str = os.environ.get("NGIS_GEMINI_MODEL", "gemini-3.5-flash-lite")
    # Set both to process letters in India through Vertex AI instead of an API key.
    vertex_project: str = os.environ.get("NGIS_VERTEX_PROJECT", "")
    vertex_location: str = os.environ.get("NGIS_VERTEX_LOCATION", "asia-south1")
    # If set, photos the normal model finds hard to read get a second try with this one.
    gemini_strong_model: str = os.environ.get("NGIS_GEMINI_STRONG_MODEL", "gemini-3.5-flash")
    # Optional: send mail to officers from the office's own mailbox.
    smtp_host: str = os.environ.get("NGIS_SMTP_HOST", "")
    smtp_port: int = int(os.environ.get("NGIS_SMTP_PORT", "587"))
    smtp_user: str = os.environ.get("NGIS_SMTP_USER", "")
    smtp_password: str = os.environ.get("NGIS_SMTP_PASSWORD", "")
    smtp_from: str = os.environ.get("NGIS_SMTP_FROM", "")
    # Short text jobs (drafts, advice, rules answers) can use a cheaper model.
    gemini_text_model: str = os.environ.get("NGIS_GEMINI_TEXT_MODEL", os.environ.get("NGIS_GEMINI_MODEL", "gemini-3.5-flash-lite"))
    # A model on your own machine, e.g. http://localhost:11434. Used instead of Gemini for text jobs.
    ollama_url: str = os.environ.get("NGIS_OLLAMA_URL", "")
    ollama_model: str = os.environ.get("NGIS_OLLAMA_MODEL", "qwen2.5:7b")
    gemini_embed_model: str = os.environ.get("NGIS_GEMINI_EMBED_MODEL", "gemini-embedding-001")
    ollama_embed_model: str = os.environ.get("NGIS_OLLAMA_EMBED_MODEL", "bge-m3")
    ai_daily_searches: int = int(os.environ.get("NGIS_AI_DAILY_SEARCHES", "500"))
    # Paid AI calls allowed per office per day. 0 switches that kind off.
    ai_daily_reads: int = int(os.environ.get("NGIS_AI_DAILY_READS", "300"))
    ai_daily_translations: int = int(os.environ.get("NGIS_AI_DAILY_TRANSLATIONS", "100"))
    ai_daily_drafts: int = int(os.environ.get("NGIS_AI_DAILY_DRAFTS", "100"))
    ai_daily_assists: int = int(os.environ.get("NGIS_AI_DAILY_ASSISTS", "200"))
    # Run the OCR worker inside the API process (handy locally). In prod run
    # `python -m ngis.worker` as its own process(es) and set this to 0.
    inline_worker: bool = _bool("NGIS_INLINE_WORKER", True)
    # Cookies must be Secure behind HTTPS; local http dev needs it off.
    secure_cookies: bool = _bool("NGIS_SECURE_COOKIES", False)
    # Believe X-Forwarded-For only behind our own proxy; otherwise anyone can
    # forge it and dodge the login limit.
    trust_proxy: bool = _bool("NGIS_TRUST_PROXY", False)
    # Header in which our host's edge puts the visitor's address, if any.
    client_ip_header: str = os.environ.get("NGIS_CLIENT_IP_HEADER", "")
    # Shows a "sample letters only" banner on every page.
    test_site: bool = _bool("NGIS_TEST_SITE", False)
    # If set and the database has no users yet, create the pilot offices,
    # logins (all with this password) and practice letters on first start.
    first_password: str = os.environ.get("NGIS_FIRST_PASSWORD", "")
    max_upload_mb: int = int(os.environ.get("NGIS_MAX_UPLOAD_MB", "8"))
    # Days after a case is resolved before personal data is erased (DPDP:
    # keep no longer than the purpose needs). Category/date stats are kept.
    retention_days: int = int(os.environ.get("NGIS_RETENTION_DAYS", "365"))
    # Built website (web/dist) served by the API in production.
    web_dist: Path = field(default_factory=lambda: Path(os.environ.get(
        "NGIS_WEB_DIST", str(REPO_DIR / "web" / "dist"))))


settings = Settings()

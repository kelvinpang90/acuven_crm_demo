import logging
from urllib.parse import urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)


def _is_origin_url(url: str) -> bool:
    """True when url is http(s)://host[:port] with nothing else."""
    if any(ch in url for ch in "?#@ \t\r\n"):
        return False
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises ValueError on a malformed port
    except ValueError:
        return False
    return (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and parts.path == ""
        and parts.query == ""
        and parts.fragment == ""
        and parts.username is None
        and parts.password is None
    )


class Settings(BaseSettings):
    # Database
    db_host: str = "localhost"
    db_port: int = 3306
    db_user: str = "root"
    db_password: str = "123456"
    db_name: str = "crm_os"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # JWT
    secret_key: str = "your-secret-key-minimum-32-characters-long-here"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    # App
    app_env: str = "development"
    cors_origins: str = "http://localhost:5173"
    # Commit the image was built from (baked in by CI); reported by /api/health
    git_sha: str = "unknown"

    # IMAP
    imap_host: str = ""
    imap_port: int = 993
    imap_user: str = ""
    imap_password: str = ""
    imap_poll_interval_seconds: int = 60

    # SMTP
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    # AutoCount Cloud Accounting integration
    autocount_api_base_url: str = "https://accounting-api.autocountcloud.com"
    autocount_account_book_id: str = ""
    autocount_key_id: str = ""
    autocount_api_key: str = ""
    autocount_poll_interval_seconds: int = 60

    # ai_chatbot_demo -> CRM conversation events (docs/chatbot-events.md section 4).
    # Same value as CRM_EVENTS_SECRET on the chatbot side; _previous holds the old
    # key while rotating. Both empty: POST /internal/chatbot/events answers 503.
    chatbot_events_secret: str = ""
    chatbot_events_secret_previous: str = ""

    # CRM -> ai_chatbot_demo, used only to tell the chatbot that a contact's
    # owner changed. CHATBOT_SEND_SECRET has the same value as CRM_SEND_SECRET
    # on the chatbot side and must differ from CHATBOT_EVENTS_SECRET. The URL is
    # an internal base URL including a port, without an endpoint path; the owner
    # notification appends /internal/crm/owner.
    chatbot_send_url: str = ""
    chatbot_send_secret: str = ""

    # Billing Hub AI module. All four values are required before an AI request
    # may leave the CRM process.
    ai_api_base_url: str = ""
    ai_client_id: str = ""
    ai_client_token: str = ""
    ai_model: str = ""
    # Automatic inbox intent and urgency labels (docs/inbox-ai-triage.md, Q1).
    # Off by default; with it on, customer conversations are sent to the AI
    # module without a staff click. Missing AI settings also count as off.
    ai_triage_enabled: bool = False

    # Entering the Chatbot workbench (docs/chatbot-workbench.md section 5.3).
    # WORKBENCH_URL is the browser-facing address, scheme, host and optional
    # port only; a malformed value is treated as not configured. Any of the
    # three empty: the workbench link is not offered.
    workbench_url: str = ""
    workbench_tenant: str = ""
    chatbot_login_secret: str = ""

    # Chinese and Latin font embedded in quotation PDFs (docs/quotation.md section 5).
    # The default is where the Debian package fonts-wqy-microhei puts it; the image
    # and CI install that package. Elsewhere, point PDF_FONT_PATH at any CJK font.
    pdf_font_path: str = "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"

    @field_validator("workbench_url")
    @classmethod
    def _check_workbench_url(cls, value: str) -> str:
        url = value.rstrip("/")
        if url == "":
            return ""
        if not _is_origin_url(url):
            # The value itself is not logged: it may carry user info.
            logger.error(
                "WORKBENCH_URL is not an http(s) origin (scheme, host, optional port); "
                "treating the workbench as not configured"
            )
            return ""
        return url

    @property
    def database_url(self) -> str:
        return (
            f"mysql+aiomysql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}?charset=utf8mb4"
        )

    # extra="ignore": a .env copied from backend/.env.example still carries the
    # removed WhatsApp keys (docs/chatbot-replies.md section 14, item 9).
    model_config = {"env_file": ".env", "case_sensitive": False, "extra": "ignore"}


settings = Settings()

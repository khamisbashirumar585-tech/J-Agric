from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[3]

INSECURE_SECRETS = {"", "change-me-for-production", "replace-with-a-long-random-secret"}


def normalize_database_url(url: str) -> str:
    """Accept the URL styles hosting providers hand out and force the psycopg 3 driver.

    Render, Neon, Supabase and Heroku-style hosts give ``postgres://`` or
    ``postgresql://`` URLs. SQLAlchemy needs ``postgresql+psycopg://`` to use the
    psycopg 3 driver that this project installs.
    """
    url = url.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url.removeprefix("postgres://")
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


class Settings(BaseSettings):
    app_name: str = "J-AGRIC AI"
    app_env: str = "development"
    secret_key: str = "change-me-for-production"
    access_token_expire_minutes: int = 60
    database_url: str = "postgresql+psycopg://jagric:change-this-password@localhost:5432/jagric_ai"
    allowed_origins: str = "http://localhost:5173"
    rate_limit_per_minute: int = 60
    auth_rate_limit_per_minute: int = 10
    track_rate_limit_per_minute: int = 30
    ai_rate_limit_per_minute: int = 20
    # Set true when the API runs behind a reverse proxy (Render, Railway, Fly, ...)
    # so the real client IP is read from X-Forwarded-For for rate limiting and audit logs.
    trust_proxy: bool = False

    # AI assistant
    ai_provider: str = "stub"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    # AI_PROVIDER=gemini uses GEMINI_API_KEY (the same key can also make pictures, see IMAGE_PROVIDER below).
    gemini_model: str = "gemini-3.8-flash"
    gemini_fallback_model: str = "gemini-3.6-flash,gemini-3.5-flash-lite"  # tried in order if the main model is missing, overloaded or too slow (comma separated)
    ai_daily_message_limit: int = 50
    ai_daily_tool_limit: int = 20  # crop doctor, storage designer and advice, per user per day
    ai_daily_image_limit: int = 5  # AI-generated storage pictures, per user per day
    ingest_rate_limit_per_minute: int = 120
    outbreak_min_farmers: int = 3  # distinct farmers reporting the same problem in one LGA within 14 days
    outbreak_window_days: int = 14
    weather_cache_minutes: int = 180

    # AI-generated pictures (storage designs). "none" turns the feature off with an honest message.
    # Providers: "openai" (OPENAI_API_KEY) or "gemini" (GEMINI_API_KEY). Never put keys in the website code.
    image_provider: str = "none"
    openai_api_key: str = ""
    gemini_api_key: str = ""
    # AI voice (reads answers aloud, including Hausa). "auto" = on when GEMINI_API_KEY is set; "none" turns it off.
    tts_provider: str = "auto"
    tts_model: str = "gemini-3.8-flash-tts"
    tts_fallback_model: str = "gemini-3.8-flash-lite-tts,gemini-3.1-flash-tts-preview"  # tried in order (comma separated)
    tts_voice: str = "Kore"
    tts_daily_limit: int = 40  # spoken clips per person per day (repeat plays of the same text cost nothing)
    image_model: str = ""  # empty = the provider's default (gpt-image-1 / gemini-3.1-flash-image)
    image_quality: str = "medium"  # OpenAI only: low | medium | high

    # Email notices. Render's free plan blocks normal mail ports, so mail goes out through a web service:
    # "brevo" (BREVO / EMAIL_API_KEY, needs one verified sender address) or "resend" (needs a verified domain).
    email_provider: str = "none"
    email_api_key: str = ""
    email_from: str = ""  # the sender address you verified with the email service
    email_from_name: str = "J-AGRIC AI"
    email_daily_limit: int = 250  # stay under the provider's free daily allowance (Brevo free: 300 a day)
    require_farmer_email: bool = False  # true = new farmers must give an email address
    public_app_url: str = ""  # the live website address used in email links; Render's own address is used when empty
    render_external_url: str = ""  # set by Render itself

    # Community chat (room per LGA, plus a general room). Files are kept in the database.
    chat_photo_max_bytes: int = 8 * 1024 * 1024  # a phone photo before it is shrunk
    chat_voice_max_bytes: int = 2 * 1024 * 1024
    chat_video_max_bytes: int = 12 * 1024 * 1024
    chat_media_retention_days: int = 30  # pictures, voice notes and videos are removed after this long (0 = keep)
    chat_messages_per_minute: int = 15  # per person
    chat_media_per_day: int = 25  # per person

    # Farmer identity (NIN + face-checked photo)
    require_farmer_identity: bool = True  # new farmers must give a NIN and a clear face photo
    require_farmer_location: bool = True  # farmers must share their phone's location to register and to use the app
    # Privacy notice: new farmers must agree to it. Change privacy_version when the notice changes materially,
    # and every farmer is asked to read and accept it again.
    require_privacy_consent: bool = True
    privacy_version: str = "2026-12-29"
    privacy_operator: str = ""  # who runs the service, shown on the notice (for example an office or company name)
    privacy_contact: str = ""  # where people can ask about their data (email, phone or office)
    location_retention_days: int = 90  # a farmer's saved location is cleared if not refreshed for this long (0 = keep)
    nin_verifier: str = "manual"  # "manual" = staff review; see app/core/identity.py to plug in a provider
    # Key that locks stored NINs. Leave empty to derive one from SECRET_KEY (then keep SECRET_KEY stable).
    data_encryption_key: str = ""

    # Complaint attachments
    max_attachment_bytes: int = 5 * 1024 * 1024
    max_attachments_per_complaint: int = 5

    # Folder holding the built website. When set, this one service serves both the website
    # and the API (the API lives under /api). Leave empty to run the API on its own.
    frontend_dir: str = ""

    # First-run super administrator. Created only when no super administrator exists.
    bootstrap_admin_phone: str = ""
    bootstrap_admin_password: str = ""
    bootstrap_admin_name: str = "Platform Administrator"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("ai_provider", mode="before")
    @classmethod
    def _blank_ai_provider_is_stub(cls, value: object) -> object:
        # A variable left empty in the hosting dashboard means "not set": demo answers, not a failed start-up.
        return "stub" if value is None or not str(value).strip() else value

    @field_validator("image_provider", mode="before")
    @classmethod
    def _blank_image_provider_is_none(cls, value: object) -> object:
        return "none" if value is None or not str(value).strip() else value

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("email_provider", mode="before")
    @classmethod
    def _blank_email_provider_is_none(cls, value: object) -> object:
        return "none" if value is None or not str(value).strip() else str(value).strip().lower()

    @property
    def app_url(self) -> str:
        return (self.public_app_url or self.render_external_url or "http://localhost:5173").strip().rstrip("/")

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def allowed_origin_list(self) -> list[str]:
        return [origin.strip().rstrip("/") for origin in self.allowed_origins.split(",") if origin.strip()]


settings = Settings()

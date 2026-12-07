from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration read from environment variables (locally from the .env
    file).

    If a required variable is missing the app does not start: better to stop
    right away than to find out at a user's first request.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["development", "production"] = "development"

    # SecretStr keeps the string, password included, out of logs and error
    # messages if someone prints the configuration.
    database_url: SecretStr

    # Key used to encrypt the secrets we store in the database (the 2FA secret,
    # the Fatture in Cloud tokens). If the database were copied without this
    # key, those secrets would stay unreadable.
    encryption_key: SecretStr

    # Host names we accept requests for. In production only the backend domain:
    # a request with a different Host is refused.
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]

    # Frontend origins. Requests that change data must come from here,
    # otherwise they are refused (CSRF protection, ADR-0003).
    allowed_origins: list[str] = ["http://localhost:3000"]

    # Fatture in Cloud (ADR-0006). Optional: while they are missing the app
    # works and the Integrations page says FIC is not configured. You get them
    # by creating an app in the Fatture in Cloud developer console.
    fic_client_id: str | None = None
    fic_client_secret: SecretStr | None = None
    # Where FIC sends the browser back after authorisation. It must be
    # identical to the URL registered in the FIC app.
    fic_redirect_uri: str = "http://localhost:3000/api/integrations/fic/callback"

    # YouSign, contract e-signature (ADR-0010). Optional like FIC.
    yousign_api_key: SecretStr | None = None
    # Secret YouSign signs webhooks with: without it, webhooks are refused.
    yousign_webhook_secret: SecretStr | None = None
    # YouSign's test environment by default: no real document goes out until
    # YOUSIGN_SANDBOX=false is set explicitly.
    yousign_sandbox: bool = True

    # Push notifications (ADR-0012). The VAPID private key signs every
    # notification: whoever had it could send notifications on behalf of the
    # app. Generate it with "python -m app.cli generate-push-key". The
    # "subject" is a contact for the push services (mailto:... or the site
    # URL), which they require.
    vapid_private_key: SecretStr | None = None
    vapid_subject: str = ""
    # How many days before a spot ends the alert arrives.
    spot_notice_days: int = Field(default=14, ge=1, le=90)

    # Two-factor authentication at login (ADR-0003). It can be switched off for
    # a demo: then email and password are enough. To turn it back on:
    # TWO_FACTOR_REQUIRED=true in the .env and a restart.
    two_factor_required: bool = False
    # Require users to change the temporary password given by the admin before
    # using the app (ADR-0003). It can be switched off for a demo too. To turn
    # it back on: PASSWORD_CHANGE_REQUIRED=true.
    password_change_required: bool = False

    # Payment reminder emails with Resend (ADR-0011). The key is created in the
    # Resend dashboard; the sender must belong to the domain verified there,
    # for example "EyesOn <billing@example.com>". Operators' replies go to the
    # "reply to" address, if set.
    resend_api_key: SecretStr | None = None
    dunning_sender: str = ""
    dunning_reply_to: str = ""

    @property
    def dunning_configured(self) -> bool:
        return bool(self.resend_api_key and self.dunning_sender)

    @property
    def yousign_configured(self) -> bool:
        return bool(self.yousign_api_key and self.yousign_webhook_secret)

    @property
    def push_configured(self) -> bool:
        return bool(self.vapid_private_key and self.vapid_subject)

    @property
    def fic_configured(self) -> bool:
        return bool(self.fic_client_id and self.fic_client_secret)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def database_dsn(self) -> str:
        # Validate the format here, so a mistyped URL gets a clear error and
        # not a generic connection error.
        return str(PostgresDsn(self.database_url.get_secret_value()))


@lru_cache
def get_settings() -> Settings:
    return Settings()

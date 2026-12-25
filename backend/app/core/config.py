from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Public values that make local setup work without a .env file. Production refuses them.
DEV_JWT_SECRET = "development-only-jwt-secret-change-me-please"  # noqa: S105
DEMO_SECRET = "demo_gateway_secret"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "Chai & Co"
    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://postgres:postgres@127.0.0.1:5439/payments"
    frontend_url: str = "http://localhost:5174"

    # demo: the local gateway in scripts/demo_gateway.py. real: Razorpay and Stripe,
    # with test keys or live keys.
    payment_backend: Literal["demo", "real"] = "demo"
    # The demo gateway has one address for the browser and one for the API container.
    demo_gateway_browser_url: str = "http://localhost:8190"
    demo_gateway_server_url: str = "http://127.0.0.1:8190"

    razorpay_key_id: str = ""  # public, the browser needs it
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""

    currency: str = "INR"
    order_minutes: int = 30  # how long stock stays reserved for an unpaid order
    max_open_orders: int = 5
    max_units: int = 20  # of one product, over all open orders of one buyer

    # demo: pick a demo user. authkit: ask the auth-system project who owns the token.
    auth_mode: Literal["demo", "authkit"] = "demo"
    jwt_secret: str = DEV_JWT_SECRET
    authkit_url: str = "http://127.0.0.1:8000"
    authkit_admin_permission: str = "payments:manage"

    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1026
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    mail_from: str = "Chai & Co <no-reply@chai.example>"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def fill_demo_keys(self) -> Self:
        if self.payment_backend == "demo":
            self.razorpay_key_id = "rzp_test_demo"
            self.stripe_secret_key = "sk_test_demo"  # noqa: S105
            self.razorpay_key_secret = DEMO_SECRET
            self.razorpay_webhook_secret = DEMO_SECRET
            self.stripe_webhook_secret = DEMO_SECRET
        return self

    @model_validator(mode="after")
    def refuse_half_configured(self) -> Self:
        """Without its webhook secret a provider would take money and we might never hear of it."""
        razorpay = (self.razorpay_key_id, self.razorpay_key_secret, self.razorpay_webhook_secret)
        stripe = (self.stripe_secret_key, self.stripe_webhook_secret)
        for name, values in (("RAZORPAY", razorpay), ("STRIPE", stripe)):
            if any(values) and not all(values):
                raise ValueError(f"set all {name}_* values, or none of them")
        if not any(razorpay) and not any(stripe):
            raise ValueError("set the keys of at least one payment provider")
        return self

    @model_validator(mode="after")
    def refuse_unsafe_mix(self) -> Self:
        """Checked everywhere, because forgetting APP_ENV=production is the likeliest mistake."""
        live = "_live_" in self.razorpay_key_id or "_live_" in self.stripe_secret_key
        if live and not self.is_production:
            raise ValueError("live keys need APP_ENV=production")
        local = urlsplit(self.frontend_url).hostname in ("localhost", "127.0.0.1")
        if self.auth_mode == "demo" and not local:
            raise ValueError("AUTH_MODE=demo lets anyone be admin, so it works only on localhost")
        return self

    @model_validator(mode="after")
    def refuse_unsafe_production(self) -> Self:
        if not self.is_production:
            return self
        problems = []
        if self.payment_backend == "demo":
            problems.append("PAYMENT_BACKEND must be real")
        if self.auth_mode == "demo":
            problems.append("AUTH_MODE must not be demo")
        if "_test_" in self.razorpay_key_id or "_test_" in self.stripe_secret_key:
            problems.append("test keys cannot take real payments")
        if not self.frontend_url.startswith("https://"):
            problems.append("FRONTEND_URL must use https")
        auth = urlsplit(self.authkit_url)  # "auth" or "127.0.0.1" stays inside our network
        if auth.scheme != "https" and "." in (auth.hostname or "").replace("127.0.0.1", ""):
            problems.append("AUTHKIT_URL must use https")
        webhook_secrets = (self.razorpay_webhook_secret, self.stripe_webhook_secret)
        if any(0 < len(secret) < 16 or secret == DEMO_SECRET for secret in webhook_secrets):
            problems.append("webhook secrets must be random and at least 16 characters")
        if ":postgres@" in self.database_url:
            problems.append("DATABASE_URL must not use the default password")
        if self.smtp_user and not self.smtp_starttls:
            problems.append("SMTP_STARTTLS must be on when SMTP_USER is set")
        if problems:
            raise ValueError("; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

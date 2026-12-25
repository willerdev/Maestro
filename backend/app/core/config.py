from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = "development"
    database_url: str = "postgresql+psycopg://tradeguard:tradeguard@localhost:5432/tradeguard"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = "change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    master_key: str = ""
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://127.0.0.1:17333,http://localhost:17333,https://localhost,http://localhost,capacitor://localhost,ionic://localhost"
    cookie_secure: bool = False
    stale_quote_seconds: int = 30
    heartbeat_timeout_seconds: int = 90
    webhook_skew_seconds: int = 300
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "Maestro <alerts@tradeguard.local>"
    smtp_tls: bool = True
    resend_api_key: str = ""
    resend_from: str = "Maestro <noreply@maestroinvestments.com>"
    telegram_bot_token: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""
    reawap_api_key: str = ""
    flash_yield_admin_phone: str = "+256767532251"
    # Extra WhatsApp recipients for Flash Yield only (comma-separated international numbers).
    flash_yield_whatsapp_phones: str = "+821077137754"
    metaapi_region: str = "new-york"
    metaapi_token: str = ""
    public_base_url: str = "http://127.0.0.1:8000"
    seed_admin_email: str = ""
    seed_admin_password: str = ""
    seed_admin_name: str = "Maestro Admin"
    seed_sample_data: bool = False
    metrics_token: str = ""
    local_dev_master_key: str = "dHJhZGVndWFyZC1sb2NhbC1tYXN0ZXIta2V5LTMyYiE="
    nowpayments_api_key: str = ""
    nowpayments_api_url: str = "https://api.nowpayments.io/v1"
    nowpayments_ipn_secret: str = ""
    nowpayments_payout_email: str = ""
    nowpayments_payout_password: str = ""
    nowpayments_public_key: str = ""
    deposit_trc20_address: str = "TQQT6kXxuvdbkW9thqQiTQobDno7sUFy7J"
    chain_coin_name: str = "Project Coin"
    chain_symbol: str = "PCOIN"
    chain_max_supply: int = 21_000_000
    chain_initial_reward: int = 50
    chain_halving_interval: int = 210_000
    chain_difficulty: int = 16
    chain_fee: str = "0.001"
    chain_cpu_percent: int = 20
    chain_cpu_max: int = 50
    lightweight: bool = False
    require_license: bool = True
    qamar_signup_url: str = ""
    qamar_onboarding_verified: bool = False
    qamar_settlement_verified: bool = False
    deepseek_api_key: str = ""
    firebase_service_account_json: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = BASE_DIR / "storage"
REPORTS_DIR = STORAGE_DIR / "reports"
ML_ARTIFACTS_DIR = Path(__file__).resolve().parent / "ml" / "artifacts"

REPORTS_DIR.mkdir(parents=True, exist_ok=True)
ML_ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BASE_DIR.parent / ".env"), str(BASE_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "KisanJal AI"
    app_env: str = "development"
    secret_key: str = "kisanjal-dev-secret-change-in-production-9f8e7d6c5b4a"
    access_token_expire_minutes: int = 1440

    database_url: str = f"sqlite:///{(BASE_DIR / 'kisanjal.db').as_posix()}"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"

    open_meteo_url: str = "https://api.open-meteo.com/v1/forecast"
    open_meteo_geocode_url: str = "https://geocoding-api.open-meteo.com/v1/search"
    soilgrids_url: str = "https://rest.isric.org/soilgrids/v2.0/properties/query"
    cache_ttl_seconds: int = 1800

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    whatsapp_api_version: str = "v21.0"
    whatsapp_phone_number_id: str = ""
    whatsapp_access_token: str = ""
    whatsapp_template_name: str = "kisanjal_farm_report"

    telephony_provider: str = "demo"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    exotel_sid: str = ""
    exotel_api_key: str = ""
    exotel_api_token: str = ""
    exotel_virtual_number: str = ""
    public_base_url: str = "http://localhost:8000"

    allow_demo_login: bool = True

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def whatsapp_configured(self) -> bool:
        return bool(self.whatsapp_phone_number_id and self.whatsapp_access_token)

    @property
    def llm_configured(self) -> bool:
        return bool(self.gemini_api_key or self.openai_api_key)

    @property
    def telephony_configured(self) -> bool:
        if self.telephony_provider.lower() == "twilio":
            return bool(self.twilio_account_sid and self.twilio_auth_token)
        if self.telephony_provider.lower() == "exotel":
            return bool(self.exotel_sid and self.exotel_api_key and self.exotel_api_token)
        return False


@lru_cache
def get_settings() -> Settings:
    return Settings()

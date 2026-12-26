"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DATASET_DIR = ROOT_DIR / "Dataset" / "extracted" / "twiggy_genie_v1"

CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

CITY_ALIASES: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "hyderabad": "Hyderabad",
    "chennai": "Chennai",
    "madras": "Chennai",
    "pune": "Pune",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = f"sqlite+aiosqlite:///{(ROOT_DIR / 'twiggy.db').as_posix()}"
    jwt_secret: str = "twiggy-dev-secret-change-in-production"
    jwt_expire_hours: int = 168

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_use_vertexai: bool | None = None
    openrouter_api_key: str = ""
    openrouter_model: str = "openrouter/free"

    confirmation_ttl_seconds: int = 600
    high_value_threshold_inr: int = 2000
    order_stage_seconds: int = 15

    cors_origins: str = "*"
    public_base_url: str = ""
    dataset_dir: str = str(DEFAULT_DATASET_DIR)

    @property
    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def normalize_city(city: str | None) -> str:
    if not city:
        return "Bengaluru"
    key = city.strip().lower()
    return CITY_ALIASES.get(key, city.strip().title())


def get_city_center(city: str | None) -> tuple[float, float]:
    canonical = normalize_city(city)
    return CITY_CENTERS.get(canonical, CITY_CENTERS["Bengaluru"])

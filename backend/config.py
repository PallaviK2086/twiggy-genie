from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Twiggy + Genie"
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'twiggy.db').as_posix()}"

    JWT_SECRET_KEY: str = "dev-twiggy-genie-secret-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    CONFIRMATION_TTL_SECONDS: int = 300
    HIGH_VALUE_ORDER_THRESHOLD: int = 2000
    DEFAULT_DELIVERY_FEE: int = 25
    FREE_DELIVERY_MIN_SUBTOTAL: int = 350

    ORDER_SIMULATOR_INTERVAL_SECONDS: int = 15
    ENABLE_ORDER_SIMULATOR: bool = True

    LLM_PROVIDER: str = "auto"  # auto | openai | anthropic | gemini | deterministic
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-haiku-latest"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"
    DATA_DIR: str = str(BASE_DIR / "data" / "twiggy_genie_v1")


settings = Settings()

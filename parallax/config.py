from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Database
    database_url: str = "sqlite+aiosqlite:///./parallax.db"

    # API Keys (all optional for MVP)
    fred_api_key: str = ""
    bls_api_key: str = ""
    github_token: str = ""
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    newsapi_key: str = ""
    producthunt_token: str = ""
    producthunt_api_key: str = ""
    producthunt_api_secret: str = ""

    # Scoring weights
    weight_trend_velocity: float = 0.25
    weight_acceleration: float = 0.20
    weight_volume_significance: float = 0.15
    weight_anomaly_score: float = 0.15
    weight_sentiment_score: float = 0.15
    weight_competition_inverse: float = 0.10

    # Scheduler
    enable_scheduler: bool = True

    # Dashboard
    streamlit_port: int = 8501
    api_port: int = 8000

    # Logging
    log_level: str = "INFO"

    model_config = SettingsConfigDict(env_file=".env", env_prefix="PARALLAX_")

    @property
    def scoring_weights(self) -> dict[str, float]:
        return {
            "trend_velocity": self.weight_trend_velocity,
            "acceleration": self.weight_acceleration,
            "volume_significance": self.weight_volume_significance,
            "anomaly_score": self.weight_anomaly_score,
            "sentiment_score": self.weight_sentiment_score,
            "competition_inverse": self.weight_competition_inverse,
        }


settings = Settings()

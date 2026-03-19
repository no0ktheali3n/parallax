from parallax.config import Settings


def test_default_settings():
    s = Settings()
    assert s.database_url == "sqlite+aiosqlite:///./parallax.db"
    assert s.api_port == 8000
    assert s.streamlit_port == 8501
    assert s.enable_scheduler is True
    assert s.log_level == "INFO"


def test_scoring_weights_sum_to_one():
    s = Settings()
    weights = s.scoring_weights
    total = sum(weights.values())
    assert abs(total - 1.0) < 1e-9, f"Weights sum to {total}, expected 1.0"


def test_scoring_weights_all_present():
    s = Settings()
    weights = s.scoring_weights
    expected_keys = {
        "trend_velocity",
        "acceleration",
        "volume_significance",
        "anomaly_score",
        "sentiment_score",
        "competition_inverse",
    }
    assert set(weights.keys()) == expected_keys


def test_env_prefix_override(monkeypatch):
    monkeypatch.setenv("PARALLAX_API_PORT", "9000")
    s = Settings()
    assert s.api_port == 9000

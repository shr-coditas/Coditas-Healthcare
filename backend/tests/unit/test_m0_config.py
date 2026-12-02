"""Config: secrets never appear in reprs; defaults point at loopback."""

from pydantic import SecretStr

from app.core.config import Settings


def test_m0_secret_is_hidden_in_repr() -> None:
    settings = Settings(groq_api_key=SecretStr("gsk_canary_secret_value"))
    assert "gsk_canary_secret_value" not in repr(settings)
    assert "gsk_canary_secret_value" not in str(settings.model_dump())


def test_m0_database_defaults_are_loopback_only() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert "@127.0.0.1:" in settings.database_url and "@127.0.0.1:" in settings.test_database_url
    assert settings.test_database_url.endswith("/healthcare_test")

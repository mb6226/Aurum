from aurum.config import Settings


def test_default_settings() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_name == "Aurum"
    assert settings.environment == "development"

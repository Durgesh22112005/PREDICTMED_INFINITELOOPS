import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_accept_valid_configuration() -> None:
    settings = Settings(app_name="Test API", api_version="9.9.9", environment="test", log_level="debug", database_url="sqlite+pysqlite:///:memory:", cors_origins=["http://localhost:5173"])
    assert settings.log_level == "DEBUG"
    assert settings.api_version == "9.9.9"
    assert Settings(cors_origins="http://one.test, http://two.test").cors_origins == ["http://one.test", "http://two.test"]


def test_settings_reject_invalid_log_level() -> None:
    with pytest.raises(ValidationError):
        Settings(log_level="TRACE")

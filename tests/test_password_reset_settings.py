import runpy
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

SETTINGS = Path(__file__).resolve().parents[1] / "web/config/settings.py"


@pytest.fixture
def production_env(monkeypatch):
    monkeypatch.setenv("DJANGO_DEBUG", "0")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "test-only-production-settings-key")
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "planner.example.com")
    for key in ["PASSWORD_RESET_ORIGIN", "DEFAULT_FROM_EMAIL", "SMTP_HOST", "SMTP_PORT"]:
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


def test_production_reset_requires_sender_host_and_canonical_origin(production_env):
    assert not runpy.run_path(SETTINGS)["PASSWORD_RESET_ENABLED"]
    production_env.setenv("SMTP_HOST", "smtp.example.com")
    production_env.setenv("DEFAULT_FROM_EMAIL", "Planner <sender@example.com>")
    assert not runpy.run_path(SETTINGS)["PASSWORD_RESET_ENABLED"]
    production_env.setenv("PASSWORD_RESET_ORIGIN", "https://planner.example.com/")
    config = runpy.run_path(SETTINGS)
    assert config["PASSWORD_RESET_ENABLED"]
    assert config["PASSWORD_RESET_ORIGIN"] == "https://planner.example.com"
    assert config["PASSWORD_RESET_TIMEOUT"] == 900
    assert config["MAILERS"]["default"]["OPTIONS"]["use_tls"] is True
    assert config["MAILERS"]["default"]["OPTIONS"]["timeout"] == 10


@pytest.mark.parametrize(
    "origin",
    [
        "http://planner.example.com",
        "https://user@planner.example.com",
        "https://planner.example.com/path",
        "https://planner.example.com/?query=1",
    ],
)
def test_production_rejects_unsafe_reset_origin(production_env, origin):
    production_env.setenv("PASSWORD_RESET_ORIGIN", origin)
    with pytest.raises(ImproperlyConfigured):
        runpy.run_path(SETTINGS)


@pytest.mark.parametrize("port", ["not-a-port", "0", "65536"])
def test_smtp_port_is_validated(production_env, port):
    production_env.setenv("SMTP_PORT", port)
    with pytest.raises(ImproperlyConfigured):
        runpy.run_path(SETTINGS)

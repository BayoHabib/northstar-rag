from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from api.middleware import ALL_SCOPES, SCOPE_EVALUATION, SCOPE_INGESTION, SCOPE_QA
from api.security_bootstrap import build_security_components


class _Secret:
    def __init__(self, value: str) -> None:
        self._value = value

    def get_secret_value(self) -> str:
        return self._value


def _settings(**overrides):
    base = {
        "api_key_auth_enabled": True,
        "rate_limiter_backend": "inmemory",
        "redis_url": "redis://localhost:6379/0",
        "rate_limit_window_seconds": 60,
        "qa_rate_limit_per_minute": 30,
        "ingestion_rate_limit_per_minute": 10,
        "evaluation_rate_limit_per_minute": 5,
        "api_support_key": None,
        "api_ops_key": None,
        "api_admin_key": None,
        "api_qa_key": None,
        "api_ingestion_key": None,
        "api_evaluation_key": None,
    }
    base.update(overrides)
    s = SimpleNamespace(**base)
    s.get_api_key = lambda: "master-key"
    return s


def test_security_components_disabled_auth_returns_empty_and_no_limiter():
    settings = _settings(api_key_auth_enabled=False)
    logger = MagicMock()

    key_scopes, key_roles, rate_limiter = build_security_components(settings, logger)

    assert key_scopes == {}
    assert key_roles == {}
    assert rate_limiter is None


def test_blank_master_key_is_ignored():
    settings = _settings()
    settings.get_api_key = lambda: "   "
    logger = MagicMock()

    key_scopes, key_roles, rate_limiter = build_security_components(settings, logger)

    assert key_scopes == {}
    assert key_roles == {}
    assert rate_limiter is not None


def test_role_and_scoped_keys_are_registered():
    settings = _settings(
        api_support_key=_Secret("support-key"),
        api_ops_key=_Secret("ops-key"),
        api_admin_key=_Secret("admin-key"),
        api_qa_key=_Secret("qa-key"),
        api_ingestion_key=_Secret("ing-key"),
        api_evaluation_key=_Secret("eval-key"),
    )
    logger = MagicMock()

    key_scopes, key_roles, _ = build_security_components(settings, logger)

    assert key_scopes["master-key"] == set(ALL_SCOPES)
    assert key_scopes["support-key"] == {SCOPE_QA}
    assert key_scopes["ops-key"] == {SCOPE_QA, SCOPE_INGESTION, SCOPE_EVALUATION}
    assert key_scopes["admin-key"] == set(ALL_SCOPES)
    assert key_scopes["qa-key"] == {SCOPE_QA}
    assert key_scopes["ing-key"] == {SCOPE_INGESTION}
    assert key_scopes["eval-key"] == {SCOPE_EVALUATION}

    assert key_roles["support-key"] == "support"
    assert key_roles["ops-key"] == "ops"
    assert key_roles["admin-key"] == "admin"


def test_redis_backend_uses_redis_rate_limiter_and_logs():
    settings = _settings(
        rate_limiter_backend="redis",
        redis_url="redis://redis-host:6379/2",
        rate_limit_window_seconds=90,
        qa_rate_limit_per_minute=11,
        ingestion_rate_limit_per_minute=7,
        evaluation_rate_limit_per_minute=3,
    )
    logger = MagicMock()
    fake_limiter = object()

    with patch("api.middleware.rate_limiter_redis.RedisRateLimiter", return_value=fake_limiter) as limiter_cls:
        _, _, rate_limiter = build_security_components(settings, logger)

    assert rate_limiter is fake_limiter
    limiter_cls.assert_called_once_with(
        redis_url="redis://redis-host:6379/2",
        window_seconds=90,
        scope_limits={
            SCOPE_QA: 11,
            SCOPE_INGESTION: 7,
            SCOPE_EVALUATION: 3,
        },
    )
    logger.info.assert_called_once_with("Rate limiter: Redis", redis_url="redis://redis-host:6379/2")

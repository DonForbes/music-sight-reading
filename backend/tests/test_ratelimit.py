from sight_reading.config import Config
from sight_reading.ratelimit import RateLimiter


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_limits_attempts_per_key_within_the_window() -> None:
    clock = Clock()
    limiter = RateLimiter(attempts=3, window_seconds=60, clock=clock)
    assert [limiter.hit("a") for _ in range(3)] == [None, None, None]
    clock.now = 10
    assert limiter.hit("a") == 50
    assert limiter.hit("b") is None

    clock.now = 60
    assert limiter.hit("a") is None


def test_zero_attempts_disables_the_limit() -> None:
    limiter = RateLimiter(attempts=0, window_seconds=60)
    assert all(limiter.hit("a") is None for _ in range(100))


def test_config_reads_the_environment() -> None:
    config = Config.from_env(
        {
            "LOGIN_RATE_LIMIT_ATTEMPTS": "5",
            "LOGIN_RATE_LIMIT_WINDOW_SECONDS": "30",
            "SESSION_HTTPS_ONLY": "true",
            "GOOGLE_ALLOWED_EMAILS": " Ada@Example.com , bob@example.com",
            "PUBLIC_BASE_URL": "https://example.com/",
        }
    )
    assert (config.login_rate_limit_attempts, config.login_rate_limit_window_seconds) == (5, 30)
    assert config.session_https_only
    assert config.google_allowed_emails == {"ada@example.com", "bob@example.com"}
    assert config.public_base_url == "https://example.com"
    assert not config.google_enabled
    assert Config.from_env({}) == Config()

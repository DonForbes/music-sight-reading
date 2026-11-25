"""Sign-in settings, read from the environment.

Locally they come from .env through compose.yaml (see .env.example); on Kubernetes from the
backend-config ConfigMap and the sight-reading-auth Secret (see k8s/).
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass


def _bool(value: str) -> bool:
    return value.strip().casefold() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    # Signs the session cookie. Must be the same on every replica, or sessions only work on one.
    session_secret: str = ""
    # How long a sign-in lasts. The cookie's issue time is signed, and the server rejects it once
    # this has passed, whatever expiry the browser was told or the cookie has been edited to say.
    session_max_age_hours: int = 24
    # Only send the cookie over HTTPS; turn on wherever the app is served over HTTPS.
    session_https_only: bool = False
    # Base URL Google redirects back to, e.g. https://sight-reading.example.com. Empty: taken
    # from the request.
    public_base_url: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    # Keys the hash of the email that names each Google account's workflow, so addresses never
    # appear in Temporal. Changing it cuts every Google user off from their account.
    google_id_secret: str = ""
    # Empty: any Google account with a verified email may sign in.
    google_allowed_emails: frozenset[str] = frozenset()
    # Password sign-in attempts allowed per client IP within the window; 0 disables the limit.
    login_rate_limit_attempts: int = 10
    login_rate_limit_window_seconds: int = 60

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret and self.google_id_secret)

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Config":
        defaults = cls()

        def get(name: str) -> str:
            return env.get(name, "").strip()

        return cls(
            session_secret=get("SESSION_SECRET"),
            session_max_age_hours=int(get("SESSION_MAX_AGE_HOURS") or defaults.session_max_age_hours),
            session_https_only=_bool(get("SESSION_HTTPS_ONLY")),
            public_base_url=get("PUBLIC_BASE_URL").rstrip("/"),
            google_client_id=get("GOOGLE_CLIENT_ID"),
            google_client_secret=get("GOOGLE_CLIENT_SECRET"),
            google_id_secret=get("GOOGLE_ID_SECRET"),
            google_allowed_emails=frozenset(
                email.strip().casefold() for email in get("GOOGLE_ALLOWED_EMAILS").split(",") if email.strip()
            ),
            login_rate_limit_attempts=int(get("LOGIN_RATE_LIMIT_ATTEMPTS") or defaults.login_rate_limit_attempts),
            login_rate_limit_window_seconds=int(
                get("LOGIN_RATE_LIMIT_WINDOW_SECONDS") or defaults.login_rate_limit_window_seconds
            ),
        )

from __future__ import annotations

import os
from urllib.parse import urlsplit


INSECURE_SECRETS = {"", "dev-only-change-me", "change-me"}
LOCAL_DATABASE_URL = "postgresql://techblog:techblog@localhost:5432/techblog"


def _bool(name: str, default: str) -> bool:
    return os.getenv(name, default).lower() == "true"


def _int(name: str, default: str) -> int:
    return int(os.getenv(name, default))


def load_config(overrides: dict | None = None) -> dict:
    """환경변수에서 설정을 읽고, 테스트용 값이 있으면 덮어쓴 뒤 검증한다."""
    config = {
        "TESTING": False,
        "APP_ENV": os.getenv("APP_ENV", "development").lower(),
        "SECRET_KEY": os.getenv("SECRET_KEY", "dev-only-change-me"),
        # 기본값은 BE/compose.yaml의 로컬 PostgreSQL이다. 운영에서는 Neon 접속 주소를 넣는다.
        "DATABASE_URL": os.getenv("DATABASE_URL", LOCAL_DATABASE_URL),
        "ADMIN_API_KEY": os.getenv("ADMIN_API_KEY", ""),
        "AUTH_TOKEN_TTL_SECONDS": _int("AUTH_TOKEN_TTL_SECONDS", "604800"),
        "AUTH_LOGIN_MAX_ATTEMPTS": _int("AUTH_LOGIN_MAX_ATTEMPTS", "5"),
        "AUTH_LOGIN_WINDOW_SECONDS": _int("AUTH_LOGIN_WINDOW_SECONDS", "300"),
        "MAX_CONTENT_LENGTH": _int("MAX_CONTENT_LENGTH", "1048576"),
        "LOG_LEVEL": os.getenv("LOG_LEVEL", "INFO").upper(),
        "REQUIRE_EMAIL_VERIFICATION": _bool("REQUIRE_EMAIL_VERIFICATION", "false"),
        "EMAIL_VERIFICATION_TTL_SECONDS": _int("EMAIL_VERIFICATION_TTL_SECONDS", "86400"),
        "PASSWORD_RESET_TTL_SECONDS": _int("PASSWORD_RESET_TTL_SECONDS", "1800"),
        "PUBLIC_BASE_URL": os.getenv("PUBLIC_BASE_URL", "http://localhost:3000").rstrip("/"),
        "MAIL_FROM": os.getenv("MAIL_FROM", ""),
        "SMTP_HOST": os.getenv("SMTP_HOST", ""),
        "SMTP_PORT": _int("SMTP_PORT", "587"),
        "SMTP_USERNAME": os.getenv("SMTP_USERNAME", ""),
        "SMTP_PASSWORD": os.getenv("SMTP_PASSWORD", ""),
        "SMTP_USE_TLS": _bool("SMTP_USE_TLS", "true"),
        "SMTP_USE_SSL": _bool("SMTP_USE_SSL", "false"),
        "CORS_ORIGINS": os.getenv("CORS_ORIGINS", "http://localhost:3000"),
    }
    if overrides:
        config.update(overrides)
    config["CORS_ORIGINS"] = ",".join(cors_origins(config))
    _validate(config)
    return config


def _validate(config: dict) -> None:
    if config["APP_ENV"] != "production":
        return
    if config["SECRET_KEY"] in INSECURE_SECRETS:
        raise RuntimeError("Production requires a secure SECRET_KEY.")
    if config["DATABASE_URL"] == LOCAL_DATABASE_URL:
        raise RuntimeError("Production requires DATABASE_URL.")
    if not config["ADMIN_API_KEY"]:
        raise RuntimeError("Production requires ADMIN_API_KEY.")
    if not config["CORS_ORIGINS"]:
        raise RuntimeError("Production requires CORS_ORIGINS.")
    if config["REQUIRE_EMAIL_VERIFICATION"] and (
        not config["SMTP_HOST"] or not config["MAIL_FROM"]
    ):
        raise RuntimeError("Email verification requires SMTP_HOST and MAIL_FROM.")


def cors_origins(config: dict) -> list[str]:
    origins = []
    for value in config["CORS_ORIGINS"].split(","):
        origin = value.strip().rstrip("/")
        if not origin:
            continue
        if origin != "*":
            try:
                parsed = urlsplit(origin)
                valid = (
                    parsed.scheme in {"http", "https"}
                    and parsed.hostname
                    and parsed.username is None and parsed.password is None
                    and not parsed.path and not parsed.query and not parsed.fragment
                    and "?" not in origin and "#" not in origin
                    and not any(char.isspace() or ord(char) < 32 for char in origin)
                )
                parsed.port  # Validate the optional port.
            except ValueError:
                valid = False
            if not valid:
                # Never include the input: it may contain credentials or tokens.
                raise RuntimeError("CORS_ORIGINS requires http(s) origins without credentials, paths, queries or fragments.")
        if origin not in origins:
            origins.append(origin)
    return origins

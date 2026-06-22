import hashlib
import hmac
import secrets

from app.core.config import get_settings


def generate_hash_ingestion_key(value: str) -> str:
    settings = get_settings()

    return hmac.new(
        settings.threadline_ingestion_key_secret.encode("utf-8"),
        value.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_raw_ingestion_key():
    token = secrets.token_urlsafe(32)
    return f"tl_live_{token}"

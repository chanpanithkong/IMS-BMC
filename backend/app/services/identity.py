"""SRS 19: identifiers are encrypted, matched through a keyed hash, and shown as the last four characters."""
import base64
import hashlib
import hmac
import re

from cryptography.fernet import Fernet

from app.core.config import get_settings


def _key(purpose: str) -> bytes:
    s = get_settings()
    return hashlib.sha256(f"identity:{purpose}:{s.IDENTITY_SECRET_KEY or s.JWT_SECRET_KEY}".encode()).digest()


def normalise(value: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", value.upper())


def matching_hash(value: str) -> str:
    return hmac.new(_key("match"), normalise(value).encode(), hashlib.sha256).hexdigest()


def encrypt(value: str) -> str:
    return Fernet(base64.urlsafe_b64encode(_key("store"))).encrypt(value.strip().encode()).decode()


def decrypt(value: str) -> str:
    return Fernet(base64.urlsafe_b64encode(_key("store"))).decrypt(value.encode()).decode()


def device_hash(value: str) -> str:
    return hashlib.sha256(f"device:{value}".encode()).hexdigest()

"""Field-level encryption, blind indexes, password and token hashing."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import get_settings


class FieldCipher:
    """AES-256-GCM. Stored form: "<key id>:<base64(nonce|ciphertext)>". The column
    name is bound in as associated data, so a value cannot be moved to another column."""

    def __init__(self, keys_spec: str) -> None:
        self.keys: dict[str, AESGCM] = {}
        self.primary = ""
        for part in keys_spec.split(","):
            kid, _, b64 = part.strip().partition(":")
            raw = base64.b64decode(b64)
            if len(raw) != 32:
                raise ValueError(f"data key {kid} must be 32 bytes")
            self.keys[kid] = AESGCM(raw)
            self.primary = self.primary or kid

    def encrypt(self, plaintext: str, context: str) -> str:
        nonce = os.urandom(12)
        ct = self.keys[self.primary].encrypt(nonce, plaintext.encode(), context.encode())
        return f"{self.primary}:{base64.b64encode(nonce + ct).decode()}"

    def decrypt(self, stored: str, context: str) -> str:
        kid, _, b64 = stored.partition(":")
        raw = base64.b64decode(b64)
        return self.keys[kid].decrypt(raw[:12], raw[12:], context.encode()).decode()


@lru_cache
def cipher() -> FieldCipher:
    return FieldCipher(get_settings().data_keys)


def normalize_phone(phone: str) -> str:
    """Nigerian numbers in any format -> E.164 (+234...)."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    if digits.startswith("234"):
        digits = digits[3:]
    digits = digits.lstrip("0")
    if not 7 <= len(digits) <= 12:
        raise ValueError("invalid phone number")
    return "+234" + digits


def blind_index(value: str, purpose: str = "phone") -> str:
    key = base64.b64decode(get_settings().blind_index_key)
    return hmac.new(key, f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()


def phone_index(phone: str) -> str:
    return blind_index(normalize_phone(phone), "phone")


# --- passwords (Argon2id) -----------------------------------------------------

_ph = PasswordHasher()  # argon2id, library defaults (RFC 9106 low-memory profile)
_DUMMY_HASH = _ph.hash("dummy-password-for-timing")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    """Always does the same amount of work, even for unknown users."""
    try:
        return _ph.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(stored_hash: str) -> bool:
    return _ph.check_needs_rehash(stored_hash)


# --- opaque tokens --------------------------------------------------------------

def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def new_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def mask_phone(phone: str | None) -> str:
    return f"{phone[:7]}***{phone[-3:]}" if phone and len(phone) > 10 else "***"

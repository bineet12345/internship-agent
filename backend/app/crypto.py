"""Encryption at rest for personal data, plus password and session hashing."""
import hashlib
import json
import os
import secrets
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from cryptography.fernet import Fernet
from sqlalchemy.types import Text, TypeDecorator

from .config import get_config

_hasher = PasswordHasher()


@lru_cache
def fernet() -> Fernet:
    cfg = get_config()
    if cfg.encryption_key:
        return Fernet(cfg.encryption_key.encode())
    path = cfg.data_dir / "secret.key"
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(Fernet.generate_key())
    return Fernet(path.read_bytes())


def encrypt(data: bytes) -> bytes:
    return fernet().encrypt(data)


def decrypt(data: bytes) -> bytes:
    return fernet().decrypt(data)


class EncryptedJSON(TypeDecorator):
    """A JSON value stored encrypted in a text column."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else encrypt(json.dumps(value, ensure_ascii=False).encode()).decode()

    def process_result_value(self, value, dialect):
        return None if value is None else json.loads(decrypt(value.encode()))


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


def check_password(hashed: str, pw: str) -> bool:
    try:
        return _hasher.verify(hashed, pw)
    except (Argon2Error, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

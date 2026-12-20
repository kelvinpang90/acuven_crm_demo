import hashlib
import hmac
from datetime import datetime, timedelta
from typing import Any, Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def password_fingerprint(password_hash: str) -> str:
    # Token contents are readable by anyone, so the `pwd` claim carries a keyed
    # digest of the hash, never the hash itself. A new hash invalidates every
    # token signed before it. See docs/change-password.md 3.1.
    digest = hmac.new(
        settings.secret_key.encode("utf-8"), password_hash.encode("utf-8"), hashlib.sha256
    )
    return digest.hexdigest()[:32]


def fingerprint_matches(claim: Any, password_hash: str) -> bool:
    # `hmac.compare_digest` raises on non-ASCII str, so anything that is not an
    # ASCII string counts as a mismatch rather than a 500.
    if not isinstance(claim, str) or not claim.isascii():
        return False
    return hmac.compare_digest(claim, password_fingerprint(password_hash))


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    to_encode.update({"exp": expire, "type": "access"})
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)


def create_refresh_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (
        expires_delta or timedelta(days=settings.refresh_token_expire_days)
    )
    to_encode.update({"exp": expire, "type": "refresh"})
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)


def decode_token(token: str) -> Optional[dict]:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        return payload
    except JWTError:
        return None

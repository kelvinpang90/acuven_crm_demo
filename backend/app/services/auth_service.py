from typing import Optional

import redis.asyncio as aioredis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.demo_accounts import is_demo_account
from app.models.user import User
from app.utils.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    fingerprint_matches,
    hash_password,
    password_fingerprint,
    verify_password,
)

# Redis connection (lazy init)
_redis: Optional[aioredis.Redis] = None

LOGIN_ATTEMPT_PREFIX = "login_attempts:"
LOGIN_LOCK_PREFIX = "login_lock:"
TOKEN_BLACKLIST_PREFIX = "token_blacklist:"
MAX_LOGIN_ATTEMPTS = 5
LOCK_DURATION_SECONDS = 600  # 10 minutes
MIN_NEW_PASSWORD_CHARS = 8
MAX_NEW_PASSWORD_BYTES = 72  # bcrypt only reads the first 72 bytes
MAX_PASSWORD_CHARS = 4096  # passlib's limit


async def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _redis


class PasswordChangeError(Exception):
    """A change-password rule failed; the router maps `code` to a status.

    `remaining` is set only for WRONG_PASSWORD. Never carries a password.
    """

    def __init__(self, code: str, remaining: Optional[int] = None) -> None:
        super().__init__(code)
        self.code = code
        self.remaining = remaining


# Login and change-password share one count per email, keyed on the lowercased
# address so a different spelling of the same email gets no extra tries.
def _attempts_key(email: str) -> str:
    return f"{LOGIN_ATTEMPT_PREFIX}{email.lower()}"


def _lock_key(email: str) -> str:
    return f"{LOGIN_LOCK_PREFIX}{email.lower()}"


async def is_account_locked(email: str) -> bool:
    r = await get_redis()
    return await r.exists(_lock_key(email)) > 0


async def increment_login_attempts(email: str) -> int:
    r = await get_redis()
    key = _attempts_key(email)
    attempts = await r.incr(key)
    await r.expire(key, LOCK_DURATION_SECONDS)
    if attempts >= MAX_LOGIN_ATTEMPTS:
        await r.setex(_lock_key(email), LOCK_DURATION_SECONDS, "1")
        await r.delete(key)
    return attempts


async def reset_login_attempts(email: str) -> None:
    r = await get_redis()
    await r.delete(_attempts_key(email))


async def add_token_to_blacklist(token: str, expire_seconds: int = 604800) -> None:
    r = await get_redis()
    await r.setex(f"{TOKEN_BLACKLIST_PREFIX}{token}", expire_seconds, "1")


async def is_token_blacklisted(token: str) -> bool:
    r = await get_redis()
    return await r.exists(f"{TOKEN_BLACKLIST_PREFIX}{token}") > 0


async def authenticate_user(
    email: str, password: str, db: AsyncSession
) -> tuple[Optional[User], Optional[str]]:
    """
    Returns (user, error_message).
    user is None on failure, error_message explains why.
    """
    # Check lock
    if await is_account_locked(email):
        return None, "Account locked, please retry in 10 minutes"

    # Find user
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None:
        return None, "Account not found"

    if not user.is_active:
        return None, "Account is disabled"

    if not verify_password(password, user.password_hash):
        attempts = await increment_login_attempts(email)
        remaining = MAX_LOGIN_ATTEMPTS - attempts
        if remaining <= 0:
            return None, "Too many failed attempts, account locked for 10 minutes"
        return None, f"Incorrect password, {remaining} attempt(s) remaining"

    # Success
    await reset_login_attempts(email)
    return user, None


def generate_tokens(user: User, password_hash: Optional[str] = None) -> dict:
    # `password_hash` overrides the in-memory one: change_password signs with the
    # hash it just wrote, without relying on the user object having been updated.
    if password_hash is None:
        password_hash = user.password_hash
    payload = {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "pwd": password_fingerprint(password_hash),
    }
    access_token = create_access_token(payload)
    refresh_token = create_refresh_token(payload)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


async def refresh_access_token(
    refresh_token: str, db: AsyncSession
) -> tuple[Optional[dict], Optional[str]]:
    """
    Returns (new_tokens, error_message).
    """
    if await is_token_blacklisted(refresh_token):
        return None, "Token expired, please log in again"

    payload = decode_token(refresh_token)
    if payload is None:
        return None, "Invalid token"

    if payload.get("type") != "refresh":
        return None, "Invalid token type"

    user_id = payload.get("sub")
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None:
        return None, "User not found or inactive"

    # Fingerprint before the active check: a password change outranks a disable.
    if not fingerprint_matches(payload.get("pwd"), user.password_hash):
        return None, "Invalid token"

    if not user.is_active:
        return None, "User not found or inactive"

    tokens = generate_tokens(user)
    return tokens, None


async def logout(refresh_token: str) -> None:
    await add_token_to_blacklist(refresh_token)


def _bcrypt_accepts(password: str) -> bool:
    # bcrypt refuses NUL, and a lone surrogate has no UTF-8 encoding.
    if "\x00" in password:
        return False
    try:
        password.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _current_password_matches(password: str, password_hash: str) -> bool:
    # Anything bcrypt or passlib would raise on counts as wrong, not a 500.
    if len(password) > MAX_PASSWORD_CHARS or not _bcrypt_accepts(password):
        return False
    return verify_password(password, password_hash)


async def change_password(
    user: User, current_password: str, new_password: str, db: AsyncSession
) -> dict:
    """
    Changes the user's own password and returns a new token pair signed with
    the new hash. Checks run in the order of docs/change-password.md 3.2; the
    first one that fails raises PasswordChangeError. Commits on success.
    """
    if is_demo_account(user.email):
        raise PasswordChangeError("DEMO_ACCOUNT")
    # len() counts code points, as the page does with [...s].length.
    if len(new_password) < MIN_NEW_PASSWORD_CHARS:
        raise PasswordChangeError("PASSWORD_TOO_SHORT")
    if not _bcrypt_accepts(new_password):
        raise PasswordChangeError("PASSWORD_INVALID")
    if len(new_password.encode("utf-8")) > MAX_NEW_PASSWORD_BYTES:
        raise PasswordChangeError("PASSWORD_TOO_LONG")

    if await is_account_locked(user.email):
        raise PasswordChangeError("ACCOUNT_LOCKED")

    verified_hash = user.password_hash
    if not _current_password_matches(current_password, verified_hash):
        attempts = await increment_login_attempts(user.email)
        remaining = MAX_LOGIN_ATTEMPTS - attempts
        if remaining <= 0:
            raise PasswordChangeError("ACCOUNT_LOCKED")
        raise PasswordChangeError("WRONG_PASSWORD", remaining=remaining)

    if new_password == current_password:
        raise PasswordChangeError("PASSWORD_UNCHANGED")

    # Clear the count before writing: if Redis fails here, nothing has changed.
    await reset_login_attempts(user.email)

    new_hash = hash_password(new_password)
    result = await db.execute(
        update(User)
        .where(User.id == user.id, User.password_hash == verified_hash)
        .values(password_hash=new_hash)
        .execution_options(synchronize_session=False)
    )
    # Only the row count decides; the in-memory user is not consulted.
    if result.rowcount != 1:
        raise PasswordChangeError("PASSWORD_CHANGED_ELSEWHERE")
    await db.commit()

    return generate_tokens(user, password_hash=new_hash)

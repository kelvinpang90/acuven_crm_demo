"""One-time link into the Chatbot workbench (docs/chatbot-workbench.md section 5.1).

The token and the URL carry a login credential for 60 seconds; neither is logged.
"""

import time
import uuid

from jose import jwt

from app.config import settings

TOKEN_TTL_SECONDS = 60
ISSUER = "crm"
AUDIENCE = "acuven-workbench"
KEY_ID = "current"


class WorkbenchNotConfiguredError(Exception):
    pass


def is_configured() -> bool:
    return bool(
        settings.workbench_url and settings.workbench_tenant and settings.chatbot_login_secret
    )


def build_link(user_id: str, conversation_ref: str | None) -> str:
    """Sign a workbench login token for user_id and return the URL that carries it.

    conversation_ref empty: no conv claim, the workbench opens on its list.
    The caller (the endpoint) checks is_configured() first.
    """
    if not is_configured():
        raise WorkbenchNotConfiguredError("workbench link is not configured")

    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": user_id,
        "ten": settings.workbench_tenant,
        "iat": now,
        "exp": now + TOKEN_TTL_SECONDS,
        "jti": str(uuid.uuid4()),
    }
    if conversation_ref:
        claims["conv"] = conversation_ref

    token = jwt.encode(
        claims,
        settings.chatbot_login_secret.encode("utf-8"),
        algorithm="HS256",
        headers={"kid": KEY_ID},
    )
    return f"{settings.workbench_url.rstrip('/')}/workbench/#crm={token}"

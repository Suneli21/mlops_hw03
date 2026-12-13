from fastapi import Header, HTTPException
from nimbusdesk.core.config import settings
from nimbusdesk.rag.schemas import AccessContext


def get_current_identity(authorization: str | None = Header(None)) -> dict:
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    token = authorization.removeprefix("Bearer ").strip()
    user = settings.auth_tokens.get(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")
    return user


def to_access(identity: dict) -> AccessContext:
    return AccessContext(user_id=identity["user_id"], tenant_id=identity["tenant_id"], role=identity["role"])


def require_role(identity: dict, *roles: str) -> dict:
    if identity["role"] not in roles:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    return identity
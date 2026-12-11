from fastapi import Header, HTTPException, Request
from nimbusdesk.infrastructure.service_state_client import ServiceStateClient


async def get_current_identity(request: Request, x_user_id: str = Header(alias="X-User-ID")):
    client: ServiceStateClient = request.app.state.service_state

    try:
        identity = await client.get_identity(x_user_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Identity service unavailable") from exc

    return identity


def require_role(identity: dict, *roles: str):
    if identity["role"] not in roles:
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    return identity
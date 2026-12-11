from fastapi import APIRouter, HTTPException
from nimbusdesk.service.schemas import AccountResponse, IdentityResponse
from nimbusdesk.service.storage import StateStorage

router = APIRouter(tags=["accounts"])


def get_storage() -> StateStorage:
    from nimbusdesk.service.main import storage
    return storage


@router.get("/identities/{user_id}", response_model=IdentityResponse)
async def get_identity(user_id: str):
    identity = await get_storage().get_identity(user_id)

    if identity is None:
        raise HTTPException(status_code=404, detail="Identity not found")

    return identity


@router.get("/accounts/{tenant_id}", response_model=AccountResponse)
async def get_account(tenant_id: str):
    account = await get_storage().get_account(tenant_id)

    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")

    return account
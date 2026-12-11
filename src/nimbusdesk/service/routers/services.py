from fastapi import APIRouter, HTTPException, Query
from nimbusdesk.service.schemas import ServiceStatusResponse
from nimbusdesk.service.storage import StateStorage

router = APIRouter(prefix="/services", tags=["services"])


def get_storage() -> StateStorage:
    from nimbusdesk.service.main import storage

    return storage


@router.get("/{service_id}/status", response_model=ServiceStatusResponse)
async def get_service_status(service_id: str, region: str = Query(min_length=2, max_length=10)):
    status = await get_storage().get_service_status(service_id, region)

    if status is None:
        raise HTTPException(status_code=404, detail="Service status not found")

    return status
from fastapi import APIRouter
from nimbusdesk.core.config import get_settings

router = APIRouter(tags=["Health"])


@router.get("/health/live")
async def liveness():
    return {"status": "alive"}


@router.get("/health/ready")
async def readiness():
    return {"status": "ready"}


@router.get("/health")
async def health():
    settings = get_settings()

    return {
        "status": "ok",
        "application": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
    }
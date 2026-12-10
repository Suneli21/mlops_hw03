from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from nimbusdesk.core.config import get_settings
from nimbusdesk.infrastructure.database import check_database
from nimbusdesk.infrastructure.vector_store import check_qdrant

router = APIRouter(tags=["Health"])


@router.get("/health/live")
async def liveness():
    return {"status": "alive"}


@router.get("/health/ready")
async def readiness():
    checks = {
        "database": False,
        "qdrant": False,
    }

    try:
        checks["database"] = await check_database()
    except Exception:
        pass

    try:
        checks["qdrant"] = await check_qdrant()
    except Exception:
        pass

    is_ready = all(checks.values())
    response = {
        "status": "ready" if is_ready else "not_ready",
        "dependencies": checks,
    }

    return JSONResponse(
        content=response,
        status_code=(status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE),
    )


@router.get("/health")
async def health():
    settings = get_settings()

    return {
        "status": "ok",
        "application": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
    }
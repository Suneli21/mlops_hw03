from contextlib import asynccontextmanager
from fastapi import FastAPI
from nimbusdesk.api.health import router as health_router
from nimbusdesk.core.config import get_settings
from nimbusdesk.infrastructure.database import engine
from nimbusdesk.infrastructure.vector_store import qdrant_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield

    await engine.dispose()
    await qdrant_client.close()


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="NimbusDesk AI Support Agent",
        lifespan=lifespan,
    )

    app.include_router(health_router)
    return app


app = create_app()
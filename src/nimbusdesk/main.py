from contextlib import asynccontextmanager
from fastapi import FastAPI
from nimbusdesk.api.routers import conversations, tickets
from nimbusdesk.core.config import settings
from nimbusdesk.infrastructure.database import check_database, engine
from nimbusdesk.infrastructure.service_state_client import ServiceStateClient
from nimbusdesk.infrastructure.vector_store import check_qdrant


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.service_state = ServiceStateClient()

    yield

    await app.state.service_state.close()
    await engine.dispose()


app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)
app.include_router(conversations.router, prefix="/api/v1")
app.include_router(tickets.router, prefix="/api/v1")


@app.get("/health/live")
async def live():
    return {"status": "alive"}


@app.get("/health/ready")
async def ready():
    db_ok = await check_database()
    qdrant_ok = await check_qdrant()

    return {
        "status": "ready" if db_ok and qdrant_ok else "degraded",
        "postgres": db_ok,
        "qdrant": qdrant_ok,
    }
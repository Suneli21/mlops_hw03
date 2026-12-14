from contextlib import asynccontextmanager
from fastapi import FastAPI
from nimbusdesk.agent.factory import create_agent_dependencies
from nimbusdesk.agent.proposal_service import TicketProposalService
from nimbusdesk.api.routers import chat, conversations, memory, tickets
from nimbusdesk.core.config import settings
from nimbusdesk.infrastructure.database import check_database, engine
from nimbusdesk.infrastructure.service_state_client import ServiceStateClient
from nimbusdesk.infrastructure.tracing import init_tracing
from nimbusdesk.infrastructure.vector_store import check_qdrant
from pathlib import Path
from fastapi.responses import FileResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_tracing()
    service_state = ServiceStateClient()
    app.state.service_state = service_state

    proposal_service = TicketProposalService(service_state=service_state)
    app.state.proposal_service = proposal_service

    dependencies = create_agent_dependencies(service_state=service_state, proposal_service=proposal_service)
    for name, value in dependencies.items():
        setattr(app.state, name, value)

    try:
        yield
    finally:
        await dependencies["qdrant"].close()
        await service_state.close()
        await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, version="0.4.0", lifespan=lifespan)

    app.include_router(conversations.router, prefix="/api/v1")
    app.include_router(tickets.router, prefix="/api/v1")
    app.include_router(chat.router, prefix="/api/v1")
    app.include_router(memory.router, prefix="/api/v1")

    @app.get("/health/live")
    async def live():
        return {"status": "alive"}

    @app.get("/health/ready")
    async def ready():
        db_ok = await check_database()
        qdrant_ok = await check_qdrant()
        llm_configured = settings.llm_api_key is not None
        return {
            "status": "ready" if db_ok and qdrant_ok else "degraded",
            "postgres": db_ok,
            "qdrant": qdrant_ok,
            "llm_configured": llm_configured,
        }
    
    @app.get("/health")
    async def health():
        return {
            "status": "ok",
            "application": settings.app_name,
            "version": app.version,
            "environment": settings.environment,
        }
    

    @app.get("/")
    async def root():
        return FileResponse(Path(__file__).parent / "static" / "index.html")

    return app


app = create_app()
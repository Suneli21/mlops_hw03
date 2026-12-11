from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from nimbusdesk.service.config import service_settings
from nimbusdesk.service.storage import StateStorage

storage = StateStorage(service_settings.data_file)


@asynccontextmanager
async def lifespan(app: FastAPI):
    storage.load()
    yield


app = FastAPI(title="NimbusDesk Service State API", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/identities/{user_id}")
async def get_identity(user_id: str):
    result = storage.identity(user_id)
    if result is None:
        raise HTTPException(404, "Identity not found")
    return result


@app.get("/accounts/{tenant_id}")
async def get_account(tenant_id: str):
    result = storage.account(tenant_id)
    if result is None:
        raise HTTPException(404, "Account not found")
    return result


@app.get("/services/{service_id}/status")
async def get_service_status(service_id: str, region: str):
    result = storage.service_status(service_id, region)
    if result is None:
        raise HTTPException(404, "Service status not found")
    return result


@app.get("/tickets/{ticket_id}")
async def get_ticket(ticket_id: str, tenant_id: str):
    result = storage.ticket(ticket_id, tenant_id)
    if result is None:
        raise HTTPException(404, "Ticket not found")
    return result
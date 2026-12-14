import copy
from contextlib import asynccontextmanager
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from nimbusdesk.service.config import service_settings
from nimbusdesk.service.storage import IdempotencyConflictError, StateStorage

storage = StateStorage(service_settings.data_file)
_initial_state: dict | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _initial_state
    storage.load()
    _initial_state = copy.deepcopy(storage.state)
    yield


app = FastAPI(title="NimbusDesk Service State API", version="1.0.0", lifespan=lifespan)


class TicketCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    user_id: str = Field(min_length=1, max_length=100)
    tenant_id: str = Field(min_length=1, max_length=100)
    service_id: str = Field(min_length=1, max_length=100)
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=5000)
    priority: Literal["P1", "P2", "P3"] = "P3"


@app.post("/admin/reset")
async def admin_reset():
    if _initial_state is not None:
        with storage._lock:
            storage.state = copy.deepcopy(_initial_state)
            storage._save()
    return {"status": "reset"}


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


@app.post("/tickets", status_code=201)
async def create_ticket(request: TicketCreateRequest, idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=200)):
    try:
        ticket, created = storage.create_ticket(**request.model_dump(), idempotency_key=idempotency_key)
    except IdempotencyConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ticket": ticket, "created": created}

@app.get("/admin/snapshot")
async def admin_snapshot():
    with storage._lock:
        tickets = copy.deepcopy(storage.state.get("tickets", []))
    return {"tickets": tickets, "ticket_count": len(tickets)}
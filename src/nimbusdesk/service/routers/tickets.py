from fastapi import APIRouter, HTTPException, Query
from nimbusdesk.service.schemas import TicketCreateRequest, TicketResponse
from nimbusdesk.service.storage import StateStorage

router = APIRouter(prefix="/tickets", tags=["tickets"])


def get_storage() -> StateStorage:
    from nimbusdesk.service.main import storage
    return storage


@router.get("/{ticket_id}", response_model=TicketResponse)
async def get_ticket(ticket_id: str, tenant_id: str = Query(min_length=2)):
    ticket = await get_storage().get_ticket(ticket_id, tenant_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")

    return ticket


@router.post("", response_model=TicketResponse, status_code=201)
async def create_ticket(payload: TicketCreateRequest):
    try:
        return await get_storage().create_ticket(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
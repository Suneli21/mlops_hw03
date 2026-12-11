from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from nimbusdesk.api.dependencies import get_current_identity
from nimbusdesk.infrastructure.database import get_db
from nimbusdesk.infrastructure.models import Ticket

router = APIRouter(prefix="/tickets", tags=["tickets"])


class TicketCreate(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=5000)
    priority: str = Field(default="P3", pattern="^P[1-3]$")


def serialize_ticket(ticket: Ticket):
    return {
        "id": str(ticket.id),
        "subject": ticket.subject,
        "description": ticket.description,
        "priority": ticket.priority,
        "status": ticket.status,
        "created_at": ticket.created_at,
    }


@router.post("", status_code=201)
async def create_ticket(payload: TicketCreate, idempotency_key: str = Header(alias="Idempotency-Key", min_length=8), identity: dict = Depends(get_current_identity), db: AsyncSession = Depends(get_db)):
    existing = await db.scalar(
        select(Ticket).where(
            Ticket.organization_id == identity["tenant_id"],
            Ticket.idempotency_key == idempotency_key,
        )
    )

    if existing is not None:
        if (
            existing.user_id != identity["user_id"]
            or existing.subject != payload.subject
            or existing.description != payload.description
            or existing.priority != payload.priority
        ):
            raise HTTPException(status_code=409, detail="Idempotency key was already used with different data")

        return serialize_ticket(existing)

    ticket = Ticket(organization_id=identity["tenant_id"], user_id=identity["user_id"], idempotency_key=idempotency_key, subject=payload.subject, description=payload.description, priority=payload.priority, status="open")

    db.add(ticket)

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()

        existing = await db.scalar(
            select(Ticket).where(
                Ticket.organization_id == identity["tenant_id"],
                Ticket.idempotency_key == idempotency_key,
            )
        )

        if existing is None:
            raise HTTPException(status_code=409, detail="Ticket creation conflict")

        if (
            existing.user_id != identity["user_id"]
            or existing.subject != payload.subject
            or existing.description != payload.description
            or existing.priority != payload.priority
        ):
            raise HTTPException(status_code=409, detail="Idempotency key was already used with different data")

        return serialize_ticket(existing)

    await db.refresh(ticket)
    return serialize_ticket(ticket)


@router.get("")
async def list_tickets(identity: dict = Depends(get_current_identity), db: AsyncSession = Depends(get_db)):
    result = await db.scalars(
        select(Ticket)
        .where(Ticket.organization_id == identity["tenant_id"])
        .order_by(Ticket.created_at.desc())
    )

    return [serialize_ticket(item) for item in result.all()]
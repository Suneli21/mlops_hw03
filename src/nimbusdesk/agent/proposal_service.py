import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from nimbusdesk.infrastructure.database import SessionFactory
from nimbusdesk.infrastructure.models import TicketProposal
from nimbusdesk.rag.schemas import AccessContext


class ProposalError(RuntimeError):
    pass


class TicketProposalService:
    def __init__(self, service_state, session_factory: async_sessionmaker[AsyncSession] = SessionFactory, ttl_minutes: int = 15) -> None:
        self.service_state = service_state
        self.session_factory = session_factory
        self.ttl_minutes = ttl_minutes

    async def create_proposal(self, *, subject: str, description: str, service_id: str, priority: str, access: AccessContext) -> dict:
        proposal_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        async with self.session_factory() as session:
            await session.execute(
                update(TicketProposal)
                .where(
                    TicketProposal.organization_id == access.tenant_id,
                    TicketProposal.user_id == access.user_id,
                    TicketProposal.status == "pending",
                )
                .values(status="superseded")
            )

            proposal = TicketProposal(
                id=proposal_id,
                organization_id=access.tenant_id,
                user_id=access.user_id,
                service_id=service_id,
                subject=subject,
                description=description,
                priority=priority,
                status="pending",
                idempotency_key=f"ticket-proposal-{proposal_id}",
                expires_at=now + timedelta(minutes=self.ttl_minutes),
            )
            session.add(proposal)
            await session.commit()

        return {
            "proposal_id": str(proposal_id),
            "status": "pending",
            "expires_at": proposal.expires_at.isoformat(),
            "ticket": {
                "service_id": service_id,
                "subject": subject,
                "description": description,
                "priority": priority,
            },
            "confirmation_required": True,
            "message": "Обращение пока не создано. Для создания подтвердите это предложение. Подтверждение действительно 15 минут.",
        }

    async def confirm_proposal(self, *, proposal_id: str, access: AccessContext) -> dict:
        try:
            parsed_id = uuid.UUID(proposal_id)
        except (ValueError, TypeError) as exc:
            raise ProposalError("Invalid proposal ID") from exc

        async with self.session_factory() as session:
            async with session.begin():
                result = await session.execute(select(TicketProposal).where(TicketProposal.id == parsed_id).with_for_update())
                proposal = result.scalar_one_or_none()

                if proposal is None:
                    raise ProposalError("Proposal not found")
                
                if proposal.user_id != access.user_id or proposal.organization_id != access.tenant_id:
                    raise ProposalError("Proposal not found")

                if proposal.status == "confirmed":
                    return {
                        "status": "confirmed",
                        "ticket_id": proposal.ticket_id,
                        "created": False,
                    }
                if proposal.status == "expired":
                    raise ProposalError("Proposal has expired")
                if proposal.status == "superseded":
                    raise ProposalError("Proposal has been superseded by a newer proposal")
                if proposal.status != "pending":
                    raise ProposalError("Proposal is no longer pending")

                now = datetime.now(timezone.utc)
                if proposal.expires_at <= now:
                    proposal.status = "expired"
                    await session.flush()
                    return {
                        "status": "expired",
                        "ticket_id": None,
                        "created": False,
                    }

                result = await self.service_state.create_ticket(
                    user_id=proposal.user_id,
                    tenant_id=proposal.organization_id,
                    service_id=proposal.service_id,
                    subject=proposal.subject,
                    description=proposal.description,
                    priority=proposal.priority,
                    idempotency_key=proposal.idempotency_key,
                )

                ticket = result["ticket"]
                proposal.ticket_id = ticket["ticket_id"]
                proposal.status = "confirmed"
                proposal.confirmed_at = now

            return {
                "status": "confirmed",
                "ticket_id": ticket["ticket_id"],
                "created": result["created"],
                "ticket": ticket,
            }
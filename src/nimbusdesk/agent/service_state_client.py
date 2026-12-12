import httpx
from nimbusdesk.core.config import settings
from nimbusdesk.rag.schemas import AccessContext


class ServiceStateError(RuntimeError):
    pass


class ServiceStateClient:
    def __init__(self) -> None:
        self.base_url = settings.service_state_url.rstrip("/")
        self.timeout = settings.service_state_timeout

    async def _get(self, path: str, params: dict | None = None) -> dict:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(f"{self.base_url}{path}", params=params)
                response.raise_for_status()
                return response.json()

        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise ServiceStateError("Resource not found") from exc
            raise ServiceStateError("Service State API error") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ServiceStateError("Service State API unavailable") from exc

    async def get_identity(self, user_id: str) -> dict:
        return await self._get(f"/identities/{user_id}")

    async def get_account(self, access: AccessContext) -> dict:
        return await self._get(f"/accounts/{access.tenant_id}")

    async def get_service_status(self, service_id: str, access: AccessContext) -> dict:
        account = await self.get_account(access)
        region = account.get("region")

        if not isinstance(region, str) or not region:
            raise ServiceStateError("Account region is unavailable")

        return await self._get(f"/services/{service_id}/status", params={"region": region})

    async def get_ticket(self, ticket_id: str, access: AccessContext) -> dict:
        ticket = await self._get(f"/tickets/{ticket_id}", params={"tenant_id": access.tenant_id})

        if access.role != "operator" and ticket.get("user_id") != access.user_id:
            raise ServiceStateError("Ticket not found")

        return ticket

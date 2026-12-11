import httpx
from nimbusdesk.core.config import settings


class ServiceStateClient:
    def __init__(self):
        self.client = httpx.AsyncClient(base_url=settings.service_state_url, timeout=settings.service_state_timeout)

    async def close(self):
        await self.client.aclose()

    async def _get(self, path: str, **params):
        response = await self.client.get(path, params=params)
        response.raise_for_status()
        return response.json()

    async def get_identity(self, user_id: str):
        return await self._get(f"/identities/{user_id}")

    async def get_account(self, tenant_id: str):
        return await self._get(f"/accounts/{tenant_id}")

    async def get_service_status(self, service_id: str, region: str):
        return await self._get(f"/services/{service_id}/status", region=region)

    async def get_ticket(self, ticket_id: str, tenant_id: str):
        return await self._get(f"/tickets/{ticket_id}", tenant_id=tenant_id)
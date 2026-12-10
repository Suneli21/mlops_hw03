from qdrant_client import AsyncQdrantClient
from nimbusdesk.core.config import get_settings

settings = get_settings()

qdrant_client = AsyncQdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key, timeout=5)

async def check_qdrant() -> bool:
    await qdrant_client.get_collections()
    return True
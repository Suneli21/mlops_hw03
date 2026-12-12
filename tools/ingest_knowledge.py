import asyncio
from qdrant_client import AsyncQdrantClient
from nimbusdesk.core.config import settings
from nimbusdesk.rag.embeddings import EmbeddingService
from nimbusdesk.rag.ingestion import ingest_knowledge
from nimbusdesk.rag.vector_store import KnowledgeVectorStore


async def main() -> None:
    client = AsyncQdrantClient(url=settings.qdrant_url)

    try:
        embeddings = EmbeddingService()
        vector_store = KnowledgeVectorStore(client, embeddings)

        count = await ingest_knowledge("data/knowledge.jsonl", vector_store)
        print(f"Knowledge index rebuilt. Indexed chunks: {count}")
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())

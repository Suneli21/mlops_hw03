import uuid
from qdrant_client import AsyncQdrantClient, models
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from nimbusdesk.core.config import settings
from nimbusdesk.infrastructure.database import SessionFactory
from nimbusdesk.infrastructure.models import Memory
from nimbusdesk.infrastructure.tracing import get_tracer
from nimbusdesk.rag.embeddings import EmbeddingService
from nimbusdesk.rag.schemas import AccessContext


class MemoryService:
    def __init__(self, qdrant: AsyncQdrantClient, embeddings: EmbeddingService, session_factory: async_sessionmaker[AsyncSession] = SessionFactory) -> None:
        self.qdrant = qdrant
        self.embeddings = embeddings
        self.session_factory = session_factory
        self.collection = settings.memory_collection
        self.dimension = settings.embedding_dimension

    async def _ensure_collection(self) -> None:
        if not await self.qdrant.collection_exists(self.collection):
            await self.qdrant.create_collection(collection_name=self.collection, vectors_config=models.VectorParams(size=self.dimension, distance=models.Distance.COSINE))

    async def save(self, content: str, access: AccessContext) -> dict:
        await self._ensure_collection()
        memory_id = uuid.uuid4()
        vector = self.embeddings.embed_query(content)
        async with self.session_factory() as session:
            memory = Memory(id=memory_id, organization_id=access.tenant_id, user_id=access.user_id, content=content, version=1, is_deleted=False)
            session.add(memory)
            await session.commit()
        await self.qdrant.upsert(
            collection_name=self.collection,
            wait=True,
            points=[models.PointStruct(id=str(memory_id), vector=vector, payload={
                "memory_id": str(memory_id),
                "user_id": access.user_id,
                "tenant_id": access.tenant_id,
                "version": 1,
                "content": content,
            })],
        )
        return {"memory_id": str(memory_id), "content": content, "version": 1}

    async def search(self, query: str, access: AccessContext, top_k: int | None = None) -> list[dict]:
        tracer = get_tracer()
        with tracer.start_as_current_span("memory.search") as span:
            span.set_attribute("memory.query", query[:200])
            await self._ensure_collection()
            vector = self.embeddings.embed_query(query)
            response = await self.qdrant.query_points(
                collection_name=self.collection,
                query=vector,
                limit=(top_k or settings.memory_top_k) * 3,
                query_filter=models.Filter(must=[
                    models.FieldCondition(key="user_id", match=models.MatchValue(value=access.user_id)),
                    models.FieldCondition(key="tenant_id", match=models.MatchValue(value=access.tenant_id)),
                ]),
                with_payload=True,
            )
            if not response.points:
                return []
            memory_ids = [uuid.UUID(p.payload["memory_id"]) for p in response.points]
            async with self.session_factory() as session:
                rows = await session.scalars(select(Memory).where(
                    Memory.id.in_(memory_ids),
                    Memory.user_id == access.user_id,
                    Memory.organization_id == access.tenant_id,
                    Memory.is_deleted.is_(False),
                ))
                db_map = {m.id: m for m in rows.all()}
            results: list[dict] = []
            
            for point in response.points:
                mid = uuid.UUID(point.payload["memory_id"])
                db_mem = db_map.get(mid)
                if db_mem is None:
                    continue
                if db_mem.version != point.payload.get("version"):
                    continue
                results.append({
                    "memory_id": str(mid),
                    "content": db_mem.content,
                    "version": db_mem.version,
                    "score": float(point.score or 0.0),
                })
                
                if len(results) >= (top_k or settings.memory_top_k):
                    break
            span.set_attribute("memory.results", len(results))
            return results

    async def update(self, memory_id: str, content: str, access: AccessContext) -> dict:
        try:
            mid = uuid.UUID(memory_id)
        except (ValueError, TypeError):
            raise ValueError("Invalid memory ID")
        
        async with self.session_factory() as session:
            memory = await session.get(Memory, mid)
            if memory is None or memory.user_id != access.user_id or memory.organization_id != access.tenant_id or memory.is_deleted:
                raise ValueError("Memory not found")
            
            memory.content = content
            memory.version += 1
            new_version = memory.version
            await session.commit()
        
        await self._ensure_collection()
        vector = self.embeddings.embed_query(content)
        
        await self.qdrant.upsert(
            collection_name=self.collection,
            wait=True,
            points=[models.PointStruct(id=memory_id, vector=vector, payload={
                "memory_id": memory_id,
                "user_id": access.user_id,
                "tenant_id": access.tenant_id,
                "version": new_version,
                "content": content,
            })],
        )
        return {"memory_id": memory_id, "content": content, "version": new_version}

    async def delete(self, memory_id: str, access: AccessContext) -> dict:
        try:
            mid = uuid.UUID(memory_id)
        except (ValueError, TypeError):
            raise ValueError("Invalid memory ID")
        
        async with self.session_factory() as session:
            memory = await session.get(Memory, mid)
            if memory is None or memory.user_id != access.user_id or memory.organization_id != access.tenant_id:
                raise ValueError("Memory not found")
            
            memory.is_deleted = True
            memory.version += 1
            await session.commit()
        try:
            await self.qdrant.delete(collection_name=self.collection, points_selector=models.PointIdsList(points=[memory_id]), wait=True)

        except Exception:
            pass
        return {"memory_id": memory_id, "deleted": True}

    async def list(self, access: AccessContext) -> list[dict]:
        async with self.session_factory() as session:
            rows = await session.scalars(select(Memory).where(
                Memory.user_id == access.user_id,
                Memory.organization_id == access.tenant_id,
                Memory.is_deleted.is_(False),
            ))
            return [{"memory_id": str(m.id), "content": m.content, "version": m.version} for m in rows.all()]
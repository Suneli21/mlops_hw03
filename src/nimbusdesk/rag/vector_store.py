from uuid import NAMESPACE_URL, uuid5
from qdrant_client import AsyncQdrantClient, models
from nimbusdesk.core.config import settings
from nimbusdesk.rag.embeddings import EmbeddingService
from nimbusdesk.rag.schemas import AccessContext, KnowledgeDocument, RetrievedChunk
from nimbusdesk.rag.chunking import split_text


class KnowledgeVectorStore:
    def __init__(self, client: AsyncQdrantClient, embeddings: EmbeddingService) -> None:
        self.client = client
        self.embeddings = embeddings
        self.collection = settings.rag_collection
        self.dimension = settings.embedding_dimension

    async def rebuild(self, documents: list[KnowledgeDocument]) -> int:
        current_documents = [document for document in documents if document.status == "current"]

        if await self.client.collection_exists(self.collection):
            await self.client.delete_collection(self.collection)

        await self.client.create_collection(collection_name=self.collection, vectors_config=models.VectorParams(size=self.dimension, distance=models.Distance.COSINE))

        points: list[models.PointStruct] = []

        for document in current_documents:
            chunks = split_text(document.text)
            vectors = self.embeddings.embed_documents(chunks)

            for index, (chunk, vector) in enumerate(zip(chunks, vectors)):
                chunk_id = (f"{document.document_id}:v{document.version}:c{index}")
                point_id = str(uuid5(NAMESPACE_URL, chunk_id))

                points.append(
                    models.PointStruct(
                        id=point_id,
                        vector=vector,
                        payload={
                            "document_id": document.document_id,
                            "version": document.version,
                            "chunk_id": chunk_id,
                            "title": document.title,
                            "text": chunk,
                            "scope": document.scope,
                            "tenant_id": document.tenant_id,
                            "status": document.status,
                            "source_kind": document.source_kind,
                        },
                    )
                )

        if points:
            await self.client.upsert(collection_name=self.collection,points=points, wait=True)

        return len(points)

    @staticmethod
    def _access_filter(access: AccessContext) -> models.Filter:
        allowed_scopes = [
            models.FieldCondition(key="scope", match=models.MatchValue(value="public")),
            models.Filter(must=[
                    models.FieldCondition(key="scope", match=models.MatchValue(value="tenant")),
                    models.FieldCondition(key="tenant_id", match=models.MatchValue(value=access.tenant_id)),
                ]
            ),
        ]

        if access.role == "operator":
            allowed_scopes.append(
                models.Filter(must=[
                        models.FieldCondition(key="scope", match=models.MatchValue(value="operator")),
                        models.FieldCondition(key="tenant_id", match=models.MatchValue(value=access.tenant_id)),
                    ]
                )
            )

        return models.Filter(must=[models.FieldCondition(key="status", match=models.MatchValue(value="current"))], should=allowed_scopes)

    @staticmethod
    def _is_allowed(payload: dict, access: AccessContext) -> bool:
        if payload.get("status") != "current":
            return False

        scope = payload.get("scope")

        if scope == "public":
            return payload.get("tenant_id") is None

        if payload.get("tenant_id") != access.tenant_id:
            return False

        if scope == "tenant":
            return True

        if scope == "operator":
            return access.role == "operator"

        return False

    async def search(self, query: str, access: AccessContext, limit: int | None = None) -> list[RetrievedChunk]:
        if not query.strip():
            return []

        if not await self.client.collection_exists(self.collection):
            return []

        query_vector = self.embeddings.embed_query(query)

        response = await self.client.query_points(
            collection_name=self.collection,
            query=query_vector,
            query_filter=self._access_filter(access),
            limit=limit or settings.rag_top_k,
            with_payload=True,
        )

        results: list[RetrievedChunk] = []

        for point in response.points:
            payload = point.payload or {}

            if not self._is_allowed(payload, access):
                continue

            score = float(point.score or 0.0)

            if score < settings.rag_score_threshold:
                continue

            results.append(
                RetrievedChunk(
                    document_id=payload["document_id"],
                    version=payload["version"],
                    chunk_id=payload["chunk_id"],
                    title=payload["title"],
                    text=payload["text"],
                    scope=payload["scope"],
                    tenant_id=payload.get("tenant_id"),
                    source_kind=payload["source_kind"],
                    score=score,
                )
            )

        return results

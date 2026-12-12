from functools import cached_property
from fastembed import TextEmbedding
from nimbusdesk.core.config import settings


class EmbeddingService:
    def __init__(self) -> None:
        self.model_name = settings.embedding_model

    @cached_property
    def model(self) -> TextEmbedding:
        return TextEmbedding(model_name=self.model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        vectors = list(self.model.embed(texts))
        return [vector.tolist() for vector in vectors]


    def embed_query(self, query: str) -> list[float]:
        vectors = list(self.model.embed([query]))

        if not vectors:
            raise RuntimeError("Embedding model returned no query vector")

        return vectors[0].tolist()
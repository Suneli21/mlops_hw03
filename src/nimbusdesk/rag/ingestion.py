import json
from pathlib import Path
from nimbusdesk.rag.schemas import KnowledgeDocument
from nimbusdesk.rag.vector_store import KnowledgeVectorStore


def load_knowledge(path: str | Path) -> list[KnowledgeDocument]:
    path = Path(path)
    documents: list[KnowledgeDocument] = []

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                raw = json.loads(line)
                document = KnowledgeDocument.model_validate(raw)
            except Exception as exc:
                raise ValueError(f"Invalid knowledge document at {path}:{line_number}: {exc}") from exc

            documents.append(document)

    seen: set[tuple[str, int]] = set()

    for document in documents:
        key = (document.document_id, document.version)

        if key in seen:
            raise ValueError(f"Duplicate document version: {key}")

        seen.add(key)

    current_versions: dict[str, int] = {}

    for document in documents:
        if document.status != "current":
            continue

        if document.document_id in current_versions:
            raise ValueError(f"Multiple current versions for {document.document_id}")

        current_versions[document.document_id] = document.version

    return documents


async def ingest_knowledge(path: str | Path, vector_store: KnowledgeVectorStore) -> int:
    documents = load_knowledge(path)
    return await vector_store.rebuild(documents)

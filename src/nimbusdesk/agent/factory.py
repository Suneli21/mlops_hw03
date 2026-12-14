from qdrant_client import AsyncQdrantClient
from nimbusdesk.agent.llm import OpenAICompatibleClient
from nimbusdesk.agent.memory import MemoryService
from nimbusdesk.agent.orchestrator import AgentOrchestrator
from nimbusdesk.agent.tools import ToolRegistry
from nimbusdesk.core.config import settings
from nimbusdesk.rag.embeddings import EmbeddingService
from nimbusdesk.rag.vector_store import KnowledgeVectorStore


def create_agent_dependencies(service_state, proposal_service) -> dict:
    qdrant = AsyncQdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)
    embeddings = EmbeddingService()
    vector_store = KnowledgeVectorStore(client=qdrant, embeddings=embeddings)
    memory_service = MemoryService(qdrant=qdrant, embeddings=embeddings)
    llm = OpenAICompatibleClient()
    tools = ToolRegistry(
        vector_store=vector_store,
        service_state=service_state,
        proposal_service=proposal_service,
        memory_service=memory_service,
        llm=llm,
    )
    orchestrator = AgentOrchestrator(llm=llm, tools=tools)
    return {
        "qdrant": qdrant,
        "embeddings": embeddings,
        "vector_store": vector_store,
        "memory_service": memory_service,
        "llm": llm,
        "tools": tools,
        "orchestrator": orchestrator,
    }
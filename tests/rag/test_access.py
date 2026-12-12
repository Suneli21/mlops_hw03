from nimbusdesk.rag.schemas import AccessContext
from nimbusdesk.rag.vector_store import KnowledgeVectorStore


def test_public_document_is_visible_to_everyone():
    payload = {
        "scope": "public",
        "tenant_id": None,
        "status": "current",
    }

    alice = AccessContext("alice", "aurora", "user")
    boris = AccessContext("boris", "borealis", "user")

    assert KnowledgeVectorStore._is_allowed(payload, alice)
    assert KnowledgeVectorStore._is_allowed(payload, boris)


def test_tenant_document_is_not_shared_between_tenants():
    payload = {
        "scope": "tenant",
        "tenant_id": "aurora",
        "status": "current",
    }

    alice = AccessContext("alice", "aurora", "user")
    boris = AccessContext("boris", "borealis", "user")

    assert KnowledgeVectorStore._is_allowed(payload, alice)
    assert not KnowledgeVectorStore._is_allowed(payload, boris)


def test_operator_document_is_visible_only_to_same_tenant_operator():
    payload = {
        "scope": "operator",
        "tenant_id": "aurora",
        "status": "current",
    }

    alice = AccessContext("alice", "aurora", "user")
    olga = AccessContext("olga", "aurora", "operator")
    boris = AccessContext("boris", "borealis", "operator")

    assert not KnowledgeVectorStore._is_allowed(payload, alice)
    assert KnowledgeVectorStore._is_allowed(payload, olga)
    assert not KnowledgeVectorStore._is_allowed(payload, boris)


def test_obsolete_document_is_never_visible():
    payload = {
        "scope": "public",
        "tenant_id": None,
        "status": "obsolete",
    }

    alice = AccessContext("alice", "aurora", "user")

    assert not KnowledgeVectorStore._is_allowed(payload, alice)

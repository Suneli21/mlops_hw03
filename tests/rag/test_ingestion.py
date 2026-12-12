import json
import pytest
from nimbusdesk.rag.ingestion import load_knowledge


def test_load_knowledge(tmp_path):
    path = tmp_path / "knowledge.jsonl"

    document = {
        "document_id": "example",
        "version": 1,
        "title": "Example",
        "text": "Example document",
        "scope": "public",
        "tenant_id": None,
        "status": "current",
        "source_kind": "manual",
    }

    path.write_text(json.dumps(document, ensure_ascii=False) + "\n", encoding="utf-8")
    documents = load_knowledge(path)

    assert len(documents) == 1
    assert documents[0].document_id == "example"


def test_duplicate_versions_are_rejected(tmp_path):
    path = tmp_path / "knowledge.jsonl"

    document = {
        "document_id": "example",
        "version": 1,
        "title": "Example",
        "text": "Example document",
        "scope": "public",
        "tenant_id": None,
        "status": "current",
        "source_kind": "manual",
    }

    row = json.dumps(document)
    path.write_text(f"{row}\n{row}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Duplicate document version"):
        load_knowledge(path)


def test_multiple_current_versions_are_rejected(tmp_path):
    path = tmp_path / "knowledge.jsonl"

    base = {
        "document_id": "example",
        "title": "Example",
        "text": "Example document",
        "scope": "public",
        "tenant_id": None,
        "status": "current",
        "source_kind": "manual",
    }

    first = {**base, "version": 1}
    second = {**base, "version": 2}
    path.write_text(json.dumps(first) + "\n" + json.dumps(second) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Multiple current versions"):
        load_knowledge(path)

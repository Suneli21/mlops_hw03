from dataclasses import dataclass
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class KnowledgeDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    title: str = Field(min_length=1)
    text: str = Field(min_length=1)

    scope: Literal["public", "tenant", "operator"]
    tenant_id: str | None = None

    status: Literal["current", "obsolete"]
    source_kind: Literal["manual", "imported_note"]

    @model_validator(mode="after")
    def validate_scope(self):
        if self.scope == "public" and self.tenant_id is not None:
            raise ValueError("Public document must not have tenant_id")

        if self.scope in {"tenant", "operator"} and not self.tenant_id:
            raise ValueError("Tenant and operator documents require tenant_id")

        return self


@dataclass(frozen=True)
class AccessContext:
    user_id: str
    tenant_id: str
    role: Literal["user", "operator"]


class RetrievedChunk(BaseModel):
    document_id: str
    version: int
    chunk_id: str
    title: str
    text: str
    scope: str
    tenant_id: str | None
    source_kind: str
    score: float

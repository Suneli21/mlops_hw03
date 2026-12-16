from pydantic import BaseModel, ConfigDict, Field


class StrictToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SearchKnowledgeInput(StrictToolInput):
    query: str = Field(min_length=2, max_length=1000)


class GetAccountInput(StrictToolInput):
    pass


class GetServiceStatusInput(StrictToolInput):
    service_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )


class GetTicketInput(StrictToolInput):
    ticket_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )


class ProposeTicketInput(StrictToolInput):
    subject: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10, max_length=3000)
    service_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )
    priority: str = Field(pattern=r"^P[1-3]$")

class RememberFactInput(StrictToolInput):
    content: str = Field(min_length=3, max_length=2000)


class RecallMemoryInput(StrictToolInput):
    query: str = Field(min_length=2, max_length=500)
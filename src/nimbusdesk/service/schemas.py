from pydantic import BaseModel, Field


class IdentityResponse(BaseModel):
    user_id: str
    tenant_id: str
    role: str


class AccountResponse(BaseModel):
    tenant_id: str
    name: str
    plan: str
    region: str
    storage_used_gib: int
    storage_limit_gib: int


class ServiceStatusResponse(BaseModel):
    service_id: str
    region: str
    status: str
    incident_id: str | None
    description: str


class TicketResponse(BaseModel):
    ticket_id: str
    user_id: str
    tenant_id: str
    service_id: str
    subject: str
    description: str
    priority: str
    status: str


class TicketCreateRequest(BaseModel):
    user_id: str
    tenant_id: str
    service_id: str
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=5000)
    priority: str = "P3"
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from nimbusdesk.api.dependencies import get_current_identity, to_access


router = APIRouter(prefix="/memory", tags=["memory"])


class MemoryCreate(BaseModel):
    content: str = Field(min_length=3, max_length=2000)


class MemoryUpdate(BaseModel):
    content: str = Field(min_length=3, max_length=2000)


@router.get("")
async def list_memory(request: Request, identity: dict = Depends(get_current_identity)):
    return await request.app.state.memory_service.list(to_access(identity))


@router.post("", status_code=201)
async def create_memory(payload: MemoryCreate, request: Request, identity: dict = Depends(get_current_identity)):
    return await request.app.state.memory_service.save(payload.content, to_access(identity))


@router.patch("/{memory_id}")
async def update_memory(memory_id: str, payload: MemoryUpdate, request: Request, identity: dict = Depends(get_current_identity)):
    try:
        return await request.app.state.memory_service.update(memory_id, payload.content, to_access(identity))
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@router.delete("/{memory_id}")
async def delete_memory(memory_id: str, request: Request, identity: dict = Depends(get_current_identity)):
    try:
        return await request.app.state.memory_service.delete(memory_id, to_access(identity))
    except ValueError as exc:
        raise HTTPException(404, str(exc))
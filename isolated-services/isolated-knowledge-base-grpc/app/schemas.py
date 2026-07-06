from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from uuid import UUID
from datetime import datetime


class BaseFieldsSchema(BaseModel):
    id: UUID
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime]
    is_active: bool

    class Config:
        orm_mode = True


class DocumentCreate(BaseModel):
    type: str
    data: Optional[Dict[str, Any]] = {}


class DocumentUpdate(BaseModel):
    id: UUID
    type: Optional[str] = None
    data: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None


class DocumentResponse(BaseFieldsSchema):
    type: str
    data: Dict[str, Any]


class DocumentListResponse(BaseModel):
    documents: List[DocumentResponse]
    total: int
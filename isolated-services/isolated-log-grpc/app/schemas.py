# app/schemas/log_service.py
from pydantic import BaseModel
from typing import Optional, Dict, Any
from app.models import LogBase  # import the base model


class LogResponse(BaseModel):
    id: str
    created_at: str
    updated_at: str
    metadata: Optional[Dict[str, Any]]
    service_name: str
    log_type: str
    severity: str
    message: str


class LogUpdate(BaseModel):
    service_name: Optional[str] = None
    log_type: Optional[str] = None
    severity: Optional[str] = None
    message: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

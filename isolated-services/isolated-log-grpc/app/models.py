from pydantic import BaseModel
from uuid import UUID
from datetime import datetime
from typing import Optional, Dict, Any


class LogBase(BaseModel):
    metadata: Optional[Dict[str, Any]]
    service_name: str
    log_type: str
    severity: str
    message: str

    class Config:
        json_encoders = {
            UUID: str,  # converts UUID → string
            datetime: lambda v: v.isoformat(),  # ISO string
        }

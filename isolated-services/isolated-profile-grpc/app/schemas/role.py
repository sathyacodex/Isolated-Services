from typing import Optional, Dict, Any
from pydantic import BaseModel

class RoleCreate(BaseModel):
    title: str
    description: Optional[str] = None
    permissions: Optional[Dict[str, Any]] = None  # google.protobuf.Struct equivalent
    metadatas: Optional[Dict[str, Any]] = None  # equivalent of google.protobuf.Struct
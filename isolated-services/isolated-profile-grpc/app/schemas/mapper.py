from pydantic import BaseModel
from typing import Dict, Any, Optional

class MapperCreate(BaseModel):
    from_id: str
    from_type: str
    to_id: str
    to_type: str
    metadatas: Optional[Dict[str, Any]] = None  # equivalent of google.protobuf.Struct
from pydantic import BaseModel
from typing import Dict, Any, Optional

class GrantCreate(BaseModel):
    from_id: Optional[str] = None
    to_id: Optional[str] = None
    grant_type: Optional[str] = None
    code: Optional[str] = None
    currency: Optional[str] = None
    price: Optional[float] = None
    validity: Optional[str] = None
    metadatas: Optional[Dict[str, Any]] = None
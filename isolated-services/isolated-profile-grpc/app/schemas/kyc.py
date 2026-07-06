from typing import Optional, Dict, Any
from pydantic import BaseModel


class KycCreate(BaseModel):
    account_id: str
    name: str
    path: str
    status: str
    description: Optional[str] = None
    reason: Optional[str] = None
    metadatas: Optional[Dict[str, Any]] = None
    filename: Optional[str] = None
    expiry_date: Optional[str] = None
    issue_date: Optional[str] = None
    document_number: Optional[str] = None
    kyc_type: Optional[str] = None
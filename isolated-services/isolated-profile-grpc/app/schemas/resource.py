from typing import Any, Dict, Optional
from pydantic import BaseModel

class ResourceCreate(BaseModel):
    account_id: str
    name: Optional[str] = None
    nickname: Optional[str] = None
    description: Optional[str] = None
    currency: str = "GHS"
    balance: float = 0.0
    payment_type: Optional[str] = None
    type: Optional[str] # This is the type of resource, e.g. card, wallet, bank, etc.
    number: Optional[str] = None
    expiry: Optional[str] = None
    is_primary: Optional[bool] = False
    beneficiary_id: Optional[str] = None # This is the id of the beneficiary in the payment gateway
    metadatas: Optional[Dict[str, Any]] = None  # equivalent of google.protobuf.Struct
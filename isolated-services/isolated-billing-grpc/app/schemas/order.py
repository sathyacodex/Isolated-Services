from typing import Optional, Dict, Any, List
from pydantic import BaseModel

class OrderCreate(BaseModel):
    account_id: Optional[str] = None
    payment_type: Optional[str] = None
    start_at: Optional[str] = None
    end_at: Optional[str] = None
    grace_period_days: Optional[str] = None
    cancelled_at: Optional[str] = None
    reason: Optional[str] = None
    transaction: Optional[Dict[str, Any]] = None   # google.protobuf.Struct
    invoice: Optional[List[Dict[str, Any]]] = None       # google.protobuf.Struct
    metadatas: Optional[Dict[str, Any]] = None        # google.protobuf.Struct
    status: Optional[str] = None
    applied_discounts: Optional[List[Dict[str, Any]]] = None
    applied_taxes: Optional[List[Dict[str, Any]]] = None
    address_id: Optional[str] = None

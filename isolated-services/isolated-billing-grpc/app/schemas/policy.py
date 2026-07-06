from pydantic import BaseModel
from typing import Dict, Any, Optional

class PolicyCreate(BaseModel):
    policy_no: Optional[str] = None
    policy_file: Optional[str] = None
    reason: Optional[str] = None
    description: Optional[str] = None
    refund_to: Optional[Dict[str, Any]] = None
    user_type: Optional[str] = None
    policy_type: Optional[str] = None
    metadatas: Optional[Dict[str, Any]] = None        # google.protobuf.Struct
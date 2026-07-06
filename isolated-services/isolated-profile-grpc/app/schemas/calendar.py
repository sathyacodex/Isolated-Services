from typing import Optional, Dict, Any
from pydantic import BaseModel

class CalendarCreate(BaseModel):
    account_id: str
    title: str
    description: Optional[str] = None
    start_date: str    # Consider using date type
    end_date: Optional[str] = None
    start_time: str    # Consider using time type
    end_time: Optional[str] = None
    timezone: str
    repeat_type: Optional[str] = None
    blocked_for_id: str
    blocked_for_type: str
    metadatas: Optional[Dict[str, Any]] = None  # equivalent of google.protobuf.Struct
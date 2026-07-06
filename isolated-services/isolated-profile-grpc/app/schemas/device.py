from pydantic import BaseModel, EmailStr, constr, validator
from typing import Optional, Dict, Any
from datetime import date

class DeviceCreate(BaseModel):
    account_id: Optional[str] = None
    device_id: Optional[str] = None
    notification_token: Optional[str] = None
from typing import Optional, Dict, Any
from pydantic import BaseModel

class AddressCreate(BaseModel):
    account_id: str
    title: Optional[str] = None
    nickname: Optional[str] = None
    address: str
    address_type: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None
    coordinates: Optional[Dict[str, Any]] = None  # equivalent of google.protobuf.Struct
    landmark: Optional[str] = None
    is_primary: Optional[bool] = None
    phone_number: Optional[str] = None
    country_code: Optional[str] = None
    metadatas: Optional[Dict[str, Any]] = None  # equivalent of google.protobuf.Struct
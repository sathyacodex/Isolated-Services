from pydantic import BaseModel, EmailStr, Field, constr, validator
from typing import Optional, Dict, Any, List
from datetime import date, datetime
from app.models_enum import Gender, AccountStatus, UserStatus


class AccountCreate(BaseModel):
    auth_id: str
    name: Optional[str] = None
    first_name: Optional[str] = Field(None, max_length=50)
    last_name: Optional[str] = Field(None, max_length=50)
    middle_name: Optional[str] = Field(None, max_length=50)
    country_code: str
    phone_number: str
    email: Optional[EmailStr] = None
    dob: Optional[date] = None
    gender: Optional[Gender] = None
    status: Optional[UserStatus] = None
    account_status: Optional[AccountStatus] = None
    avatar_path: Optional[str] = None
    notification_token: Optional[str] = None
    metadatas: Optional[Dict[str, Any]] = None  # equivalent of google.protobuf.Struct
    pin: Optional[str] = None
    last_login_at: Optional[datetime] = None
    nationality: Optional[str] = None
    description: Optional[str] = None
    service_fee: Optional[float] = None
    duration: Optional[str] = None
    preferred_communication_mode: Optional[List[str]] = None
    experience: Optional[float] = None
    known_languages: Optional[List[str]] = None
    slots: Optional[Dict[str, Any]] = None  # e.g. {"schedule": [...]} — google.protobuf.Struct
    is_active: Optional[bool] = None
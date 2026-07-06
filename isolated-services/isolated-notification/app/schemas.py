from pydantic import BaseModel, validator
from uuid import UUID
from datetime import datetime


class NotificationCreate(BaseModel):
    user_id: str
    title: str
    message: str

    phone_number: str
    country_code: str
    email_to: str
    email_body: str
    email_subject: str = "Mail from PassMall"

    @validator("country_code")
    def validate_country_code(cls, value):
        if not value.startswith("+"):
            raise ValueError("Enter valid country code (must start with '+').")
        return value


class NotificationOut(BaseModel):
    id: UUID
    user_id: str
    title: str
    message: str
    created_at: datetime

    phone_number: str
    country_code: str
    email_to: str
    email_body: str
    email_subject: str

    class Config:
        orm_mode = True

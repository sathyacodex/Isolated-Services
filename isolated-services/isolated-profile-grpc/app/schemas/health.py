from pydantic import BaseModel
from typing import Optional, Dict, Any
from datetime import date
from uuid import UUID

from app.models_enum import Gender, ReportType


class HealthCreate(BaseModel):
    account_id: UUID

    gender: Gender
    dob: date

    height: float
    weight: float
    blood_group: str

    body_temperature: Optional[float] = None
    blood_pressure: Optional[str] = None

    drug_name: Optional[str] = None
    route: Optional[str] = None
    drug_dosage: Optional[str] = None
    dosage_form: Optional[str] = None
    quantity: Optional[str] = None
    frequency: Optional[str] = None

    from_id: Optional[UUID] = None
    date_of_order: Optional[date] = None

    type_of_test: Optional[str] = None
    report_path: Optional[str] = None
    reason_for_test: Optional[str] = None
    report_type: Optional[ReportType] = None

    metadatas: Optional[Dict[str, Any]] = None  # google.protobuf.Struct equivalent

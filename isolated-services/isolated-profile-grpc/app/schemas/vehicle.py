# app/schemas/vehicle.py
from pydantic import BaseModel
from typing import Optional
from datetime import date
from uuid import UUID


class VehicleCreate(BaseModel):
    account_id: UUID
    registration_number: str
    engine_number: Optional[str] = None
    chassis_number: Optional[str] = None
    vehicle_type: Optional[str] = None
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    color: Optional[str] = None
    fuel_type: Optional[str] = None
    engine_capacity_cc: Optional[str] = None
    seating_capacity: Optional[str] = None
    manufacture_year: Optional[str] = None
    registration_date: Optional[date] = None
    rc_expiry_date: Optional[date] = None
    rc_file_name: Optional[str] = None
    is_primary: Optional[bool] = False

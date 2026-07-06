from pydantic import BaseModel, EmailStr, constr, validator
from typing import Optional, Dict, Any
from datetime import date

class ProductTypeCreate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
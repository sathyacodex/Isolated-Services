from typing import Optional
from pydantic import BaseModel


class WalletCreate(BaseModel):
    account_id: str
    name: str
    description: Optional[str] = None
    currency: str
    balance: float
    wallet_type: str

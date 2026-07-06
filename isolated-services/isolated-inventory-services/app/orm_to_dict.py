from sqlalchemy.inspection import inspect
from enum import Enum
from datetime import datetime, date
from uuid import UUID
from decimal import Decimal

def orm_to_dict(obj):
    if obj is None:
        return None

    data = {}
    for c in inspect(obj).mapper.column_attrs:
        val = getattr(obj, c.key)

        if isinstance(val, (datetime, date)):
            val = val.isoformat()

        elif isinstance(val, UUID):
            val = str(val)

        elif isinstance(val, Decimal):
            val = float(val)

        elif isinstance(val, Enum):      # 🔥 THIS FIXES IT
            val = val.value

        elif isinstance(val, dict):
            # ensure nested dict is JSON-safe
            val = {
                k: (v.value if isinstance(v, Enum) else v)
                for k, v in val.items()
            }

        data[c.key] = val

    return data

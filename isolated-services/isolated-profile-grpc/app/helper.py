import logging
from google.protobuf.struct_pb2 import Struct
from datetime import datetime, date, time
import uuid
from models import Calendar, Account

logger = logging.getLogger(__name__)

def orm_to_proto(orm_obj, proto_class):
    try:
        proto_fields = {field.name for field in proto_class.DESCRIPTOR.fields}
        data = {}

        for field in proto_fields:
            if hasattr(orm_obj, field):
                value = getattr(orm_obj, field)

                # ✅ Handle dict (JSONB)
                if isinstance(value, dict):
                    struct_obj = Struct()
                    struct_obj.update(value)
                    value = struct_obj

                # ✅ Handle datetime
                elif isinstance(value, datetime):
                    value = value.isoformat()

                # ✅ Handle date
                elif isinstance(value, date):
                    value = value.isoformat()

                # ✅ Handle time
                elif isinstance(value, time):
                    value = value.strftime("%H:%M:%S")

                # ✅ Handle UUID
                elif isinstance(value, uuid.UUID):
                    value = str(value)

                # ✅ Handle Enums (SQLAlchemy Enum values)
                elif hasattr(value, "name"):
                    value = value.name

                data[field] = value

        return proto_class(**data)

    except Exception as e:
        logger.error(f"❌ Error converting ORM object to protobuf for {value}: {e}")
        raise e


def pydantic_error_to_struct(err: list) -> Struct:
    s = Struct()
    s.update({"errors": err})
    return s

def struct_to_dict(struct_obj: Struct):
    """Convert protobuf Struct to a Python dict."""
    return {k: v for k, v in struct_obj.items()}

from sqlalchemy import cast, DateTime, func

def is_overlapping(db, payload):
    # Use SQL CONCAT function with space
    new_start = cast(func.concat(payload["start_date"], ' ', payload["start_time"]), DateTime)
    new_end   = cast(func.concat(payload["end_date"], ' ', payload["end_time"]), DateTime)

    conflict = (
        db.query(Calendar)
        .filter(
            Calendar.account_id == payload["account_id"],
            cast(func.concat(Calendar.start_date, ' ', Calendar.start_time), DateTime) < new_end,
            cast(func.concat(Calendar.end_date, ' ', Calendar.end_time), DateTime) > new_start,
        )
        .first()
    )
    
    return conflict


def get_account_status_count(db):
    query = (
        db.query(
            Account.account_status,
            func.count(Account.id).label("count")
        )
        .group_by(Account.account_status)
    )

    result = db.execute(query)
    rows = result.all()

    return {status: count for status, count in rows}

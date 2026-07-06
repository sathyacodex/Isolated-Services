import logging
from sqlalchemy.inspection import inspect
from datetime import datetime, date, time
from google.protobuf.struct_pb2 import Struct
from datetime import datetime, date, time
import uuid
import json
import enum
from sqlalchemy import extract
from app.database import get_db_session


logger = logging.getLogger(__name__)

def orm_to_proto(orm_obj, proto_class):
    """Convert SQLAlchemy ORM object → PROTO response with correct types."""

    # Step 1: ORM → raw dict
    orm_dict = {}
    mapper = inspect(orm_obj)

    for attr in mapper.attrs:
        key = attr.key
        value = getattr(orm_obj, key)

        # Normalize ORM values
        if isinstance(value, uuid.UUID):
            value = str(value)

        elif isinstance(value, enum.Enum):
            value = value.value if hasattr(value, "value") else value.name

        elif isinstance(value, datetime):
            value = value.isoformat()

        elif isinstance(value, date):
            value = value.isoformat()

        elif isinstance(value, time):
            value = value.strftime("%H:%M:%S")

        elif isinstance(value, dict):
            value = json.dumps(value)

        orm_dict[key] = value

    # Step 2: Convert OR normalize values based on proto type
    proto_ready = {}
    descriptor = proto_class.DESCRIPTOR

    for field in descriptor.fields:
        name = field.name

        if name not in orm_dict:
            continue

        value = orm_dict[name]

        # Enforce correct proto value types
        if field.type == field.TYPE_STRING:
            proto_ready[name] = "" if value is None else str(value)

        elif field.type == field.TYPE_BOOL:
            proto_ready[name] = bool(value)

        elif field.type in (field.TYPE_INT32, field.TYPE_INT64):
            proto_ready[name] = int(value) if value is not None else 0

        elif field.type in (field.TYPE_FLOAT, field.TYPE_DOUBLE):
            proto_ready[name] = float(value) if value is not None else 0.0

        elif field.type == field.TYPE_MESSAGE:
            # Struct fields
            if field.message_type.full_name == "google.protobuf.Struct":
                struct_obj = Struct()
                if isinstance(value, dict):
                    struct_obj.update(value)
                elif isinstance(value, str):
                    try:
                        struct_obj.update(json.loads(value))
                    except:
                        struct_obj.update({})
                proto_ready[name] = struct_obj

    # Step 3: Build proto object safely
    return proto_class(**proto_ready)



# def orm_to_proto(orm_obj, proto_class):
#     try:
#         proto_fields = {field.name for field in proto_class.DESCRIPTOR.fields}
#         data = {}

#         for field in proto_fields:
#             if hasattr(orm_obj, field):
#                 value = getattr(orm_obj, field)

#                 # ✅ Handle dict (JSONB)
#                 if isinstance(value, dict):
#                     struct_obj = Struct()
#                     struct_obj.update(value)
#                     value = struct_obj

#                 # ✅ Handle datetime
#                 elif isinstance(value, datetime):
#                     value = value.isoformat()

#                 # ✅ Handle date
#                 elif isinstance(value, date):
#                     value = value.isoformat()

#                 # ✅ Handle time
#                 elif isinstance(value, time):
#                     value = value.strftime("%H:%M:%S")

#                 # ✅ Handle UUID
#                 elif isinstance(value, uuid.UUID):
#                     value = str(value)

#                 # ✅ Handle Enums (SQLAlchemy Enum values)
#                 elif hasattr(value, "name"):
#                     value = value.name

#                 data[field] = value

#         return proto_class(**data)

#     except Exception as e:
#         logger.error(f"❌ Error converting ORM object to protobuf: {e}")
#         raise e


def pydantic_error_to_struct(err: list) -> Struct:
    s = Struct()
    s.update({"errors": err})
    return s

def struct_to_dict(struct_obj: Struct):
    """Convert protobuf Struct to a Python dict."""
    return {k: v for k, v in struct_obj.items()}


async def generate_lookup_id(prefix: str, model, db):
    """
    Generate a unique booking order ID in the format: REQ-MMYY-COUNT
    """
    try:
        now = datetime.now()
        year_suffix = str(now.year)[-2:]
        month_suffix = f"{now.month:02d}"

        prefix_pattern = f"{prefix}-{month_suffix}{year_suffix}%"

        latest_rec = (
            db.query(model.lookup_id)
            .filter(
                model.lookup_id.like(prefix_pattern),
                extract('year', model.created_at) == now.year,
                extract('month', model.created_at) == now.month
            )
            .order_by(model.created_at.desc())
            .first()
        )

        if latest_rec:
            latest_lookup_id = latest_rec
            try:
                last_count = int(latest_lookup_id.split("-")[-1])
            except (ValueError, IndexError):
                last_count = 0
        else:
            latest_id = None
            last_count = 0

        new_count = last_count + 1
        new_lookup_id = f"{prefix}-{month_suffix}{year_suffix}-{new_count}"
        return new_lookup_id
    except Exception as e:
        # Always return tuple
        fallback_id = f"{prefix}-{month_suffix}{year_suffix}-1"
        return fallback_id, None
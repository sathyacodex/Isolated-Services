import logging
from google.protobuf.struct_pb2 import Struct

logger = logging.getLogger(__name__)

def orm_to_proto(orm_obj, proto_class):
    """Convert SQLAlchemy model instance → protobuf message automatically."""
    proto_fields = {field.name for field in proto_class.DESCRIPTOR.fields}
    data = {}

    for field in proto_fields:
        if hasattr(orm_obj, field):
            value = getattr(orm_obj, field)

            # Convert datetime to ISO string
            if hasattr(value, "isoformat"):
                value = value.isoformat()

            # Convert UUID to string
            if not isinstance(value, (str, int, float, bool)) and value is not None:
                value = str(value)

            data[field] = value

    return proto_class(**data)


def pydantic_error_to_struct(err: list) -> Struct:
    s = Struct()
    s.update({"errors": err})
    return s

def struct_to_dict(struct_obj: Struct):
    """Convert protobuf Struct to a Python dict."""
    return {k: v for k, v in struct_obj.items()}
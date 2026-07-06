from google.protobuf.json_format import MessageToDict
from google.protobuf.struct_pb2 import Struct

def struct_to_dict(struct: Struct) -> dict:
    if not struct:
        return {}
    return MessageToDict(struct, preserving_proto_field_name=True)


def ch_escape(value):
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"

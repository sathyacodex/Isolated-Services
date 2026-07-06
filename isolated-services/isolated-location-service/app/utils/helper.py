import json
from google.protobuf.struct_pb2 import Struct


def struct_to_dict(struct_obj: Struct):
        """Convert protobuf Struct into Python dict."""
        if not struct_obj:
            return {}
        return json.loads(struct_obj.__str__().replace("'", '"'))
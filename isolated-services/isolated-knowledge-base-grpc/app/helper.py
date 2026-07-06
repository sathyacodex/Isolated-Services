from app.generated import knowledge_base_pb2 as pb2
from models_enum import ProductCode


def proto_to_db_product_code(proto_value):
    try:
        return ProductCode(pb2.ProductCode.Name(proto_value))
    except ValueError:
        raise ValueError("Invalid product_code")


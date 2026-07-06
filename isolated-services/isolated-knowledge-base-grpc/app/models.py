from datetime import datetime
from uuid import uuid4
from bson import ObjectId


class BaseDocument:
    """Generic MongoDB document model with common fields"""

    @staticmethod
    def create(
        type_: str,
        data: dict = None,
        **kwargs
    ) -> dict:
        """Create a generic document"""
        doc = {
            "_id": str(uuid4()),
            "type": type_,
            "data": data or {},
            "is_active": True,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
            "deleted_at": None,
            **kwargs
        }
        return doc

    @staticmethod
    def to_proto(doc: dict) -> dict:
        """Convert MongoDB document to protobuf-compatible dict"""
        if not doc:
            return None

        return {
            "id": str(doc.get("_id", "")),
            "type": doc.get("type", ""),
            "data": doc.get("data", {}),
            "created_at": doc.get("created_at"),
            "updated_at": doc.get("updated_at"),
            "deleted_at": doc.get("deleted_at"),
            "is_active": doc.get("is_active", True),
        }


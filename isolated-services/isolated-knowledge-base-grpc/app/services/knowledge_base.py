import grpc
from google.protobuf.timestamp_pb2 import Timestamp
from datetime import datetime
from app.generated import knowledge_base_pb2 as pb2
from app.generated import knowledge_base_pb2_grpc as pb2_grpc
from models import BaseDocument
from database import documents_collection

# Generic document service - can store any type of data


def to_timestamp(dt: datetime):
    if not dt:
        return None
    ts = Timestamp()
    ts.FromDatetime(dt)
    return ts


class KBService(pb2_grpc.KBServiceServicer):
    def CreateKB(self, request, context):
        try:
            # Create generic document
            doc = BaseDocument.create(
                type_=request.type,
                data=dict(request.data.fields) if request.data else {},
            )

            # Insert into MongoDB
            result = documents_collection.insert_one(doc)
            doc["_id"] = str(result.inserted_id)

            return pb2.KBResponse(document=self._build_document(doc))
        except Exception as e:
            context.abort(grpc.StatusCode.INTERNAL, str(e))

    def GetKB(self, request, context):
        try:
            doc = documents_collection.find_one({"_id": request.id})
            if not doc:
                context.abort(grpc.StatusCode.NOT_FOUND, "Document not found")

            return pb2.KBResponse(document=self._build_document(doc))
        except Exception as e:
            context.abort(grpc.StatusCode.INTERNAL, str(e))

    def UpdateKB(self, request, context):
        try:
            update_data = {"updated_at": datetime.utcnow()}

            if request.type:
                update_data["type"] = request.type
            if request.data:
                update_data["data"] = dict(request.data.fields)
            if request.is_active is not None:
                update_data["is_active"] = request.is_active

            result = documents_collection.find_one_and_update(
                {"_id": request.id},
                {"$set": update_data},
                return_document=True
            )

            if not result:
                context.abort(grpc.StatusCode.NOT_FOUND, "Document not found")

            return pb2.KBResponse(document=self._build_document(result))
        except Exception as e:
            context.abort(grpc.StatusCode.INTERNAL, str(e))

    def DeleteKB(self, request, context):
        try:
            # Soft delete by setting deleted_at
            update_data = {
                "deleted_at": datetime.utcnow(),
                "is_active": False,
                "updated_at": datetime.utcnow()
            }

            result = documents_collection.find_one_and_update(
                {"_id": request.id},
                {"$set": update_data},
                return_document=True
            )

            if not result:
                context.abort(grpc.StatusCode.NOT_FOUND, "Document not found")

            return pb2.KBResponse(document=self._build_document(result))
        except Exception as e:
            context.abort(grpc.StatusCode.INTERNAL, str(e))

    def ListKBs(self, request, context):
        try:
            query_filter = {"deleted_at": None}  # Only active documents

            # Type filter
            if request.type:
                query_filter["type"] = request.type

            # Dynamic filters from request
            filter_fields = dict(request.filter.fields) if request.filter else {}
            query_filter.update(filter_fields)

            # Pagination
            page = request.page if request.page > 0 else 1
            page_size = request.page_size if request.page_size > 0 else 20
            offset = (page - 1) * page_size

            # Execute query
            total = documents_collection.count_documents(query_filter)
            docs = list(
                documents_collection.find(query_filter)
                .sort("created_at", -1)  # Sort by creation date descending
                .skip(offset)
                .limit(page_size)
            )

            return pb2.KBListResponse(
                documents=[self._build_document(d) for d in docs],
                total=total,
                page=page,
                page_size=page_size,
                total_pages=(total + page_size - 1) // page_size
            )
        except Exception as e:
            context.abort(grpc.StatusCode.INTERNAL, str(e))

    def _build_document(self, doc: dict):
        from google.protobuf.struct_pb2 import Struct
        data_struct = Struct()
        data_struct.update(doc.get("data", {}))

        return pb2.Document(
            id=str(doc.get("_id", "")),
            type=doc.get("type", ""),
            data=data_struct,
            created_at=to_timestamp(doc.get("created_at")),
            updated_at=to_timestamp(doc.get("updated_at")),
            deleted_at=to_timestamp(doc.get("deleted_at")),
            is_active=doc.get("is_active", True),
        )
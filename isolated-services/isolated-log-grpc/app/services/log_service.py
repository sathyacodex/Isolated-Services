# import aiofiles
import traceback
import grpc
import json
import logging
import tempfile
import os
from google.protobuf import empty_pb2
from generated import log_service_pb2, log_service_pb2_grpc
from google.protobuf.json_format import MessageToDict
from app.clickhouse_database.deps import log_manager
from app.helper import struct_to_dict, ch_escape
from google.protobuf.struct_pb2 import Struct


logger = logging.getLogger(__name__)

class LogService(log_service_pb2_grpc.LogServiceServicer):

    async def List(self, request, context):
        try:
            filter_fields = dict(getattr(request.filter, "fields", {}))
            filter_metadata = struct_to_dict(
                getattr(request.filter, "meta_data", Struct())
            )

            where_clauses = []

            # --------------------
            # Field filters
            # --------------------
            for key, value in filter_fields.items():
                where_clauses.append(f"{key} = {ch_escape(value)}")

            # --------------------
            # Metadata filters
            # --------------------
            for key, value in filter_metadata.items():
                where_clauses.append(f"mapContains(metadata, '{key}')")
                where_clauses.append(f"metadata['{key}'] = {ch_escape(value)}")

            where_sql = ""
            if where_clauses:
                where_sql = "WHERE " + " AND ".join(where_clauses)

            page = request.page or 1
            page_size = request.page_size or 20
            offset = (page - 1) * page_size

            total = await log_manager.get_total_logs(where_sql)

            rows = await log_manager.fetch_logs(
                limit=page_size,
                offset=offset,
                where_sql=where_sql
            )

            response = log_service_pb2.LogListResponse()

            for row in rows:
                item = response.items.add()
                item.id = row.id
                item.service_name = row.service_name
                item.log_type = row.log_type
                item.severity = row.severity
                item.message = row.message
                item.created_at = row.created_at
                item.updated_at = row.updated_at
                item.metadata = row.metadata

            response.total = total
            response.page = page
            response.page_size = page_size
            response.total_pages = (total + page_size - 1) // page_size

            return response

        except Exception as e:
            logger.exception("Failed to list logs")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))

    
    async def Update(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )
            id = request_dict.pop("id")

            await log_manager.update_log(log_id=id, fields=request_dict)

            return log_service_pb2.CreateLogResponse(
                data=log_service_pb2.SuccessResponse(
                    status="success",
                    message="Log updated successfully"
                )
            )
        except Exception as e:
            return log_service_pb2.CreateLogResponse(
                error=log_service_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
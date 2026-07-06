from datetime import date, datetime
from decimal import Decimal
import logging
import traceback
from uuid import UUID

import grpc
from google.protobuf.json_format import MessageToDict
from google.protobuf.struct_pb2 import Struct

from generated import health_pb2, health_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Health
from app.schemas.health import HealthCreate
from pydantic import ValidationError
from sqlalchemy import cast, String, and_

logger = logging.getLogger(__name__)


class HealthService(health_pb2_grpc.HealthServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating health record...")

            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            # Validate with Pydantic
            try:
                validated_data = HealthCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                return health_pb2.CreateHealthResponse(
                    error=health_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )

            with get_db_session() as db:
                health = Health(**validated_data.dict())
                db.add(health)
                db.commit()
                db.refresh(health)

            base_health = orm_to_proto(health, health_pb2.BaseHealth)
            return health_pb2.CreateHealthResponse(data=base_health)

        except Exception as e:
            traceback.print_exc()
            return health_pb2.CreateHealthResponse(
                error=health_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
    async def Read(self, request, context):
        try:
            with get_db_session() as db:
                health = (
                    db.query(Health)
                    .filter(Health.id == request.id, Health.is_active == True)
                    .first()
                )

                if not health:
                    return health_pb2.BaseHealth()

                base_health = orm_to_proto(health, health_pb2.BaseHealth)
                return base_health

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return health_pb2.BaseHealth()

    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Health).filter(Health.is_active == True)

                # -------- Search fields (ILIKE)
                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Health, key, None)
                    if column is not None:
                        query = query.filter(
                            cast(column, String).ilike(f"%{value}%")
                        )

                # -------- Search metadata
                search_meta = struct_to_dict(
                    getattr(request.search_key, "meta_data", Struct())
                )
                for key, value in search_meta.items():
                    query = query.filter(
                        and_(
                            Health.metadatas.has_key(key),
                            cast(Health.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                # -------- Filter fields (exact match)
                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Health, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                # -------- Filter metadata
                filter_meta = struct_to_dict(
                    getattr(request.filter, "meta_data", Struct())
                )
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Health.metadatas.has_key(key),
                            Health.metadatas[key].astext == str(value)
                        )
                    )

                # -------- Pagination
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size

                total = query.count()
                records = query.offset(offset).limit(page_size).all()

                response = health_pb2.HealthListResponse()

                for health in records:
                    item = response.data.add()
                    proto_obj = orm_to_proto(health, health_pb2.BaseHealth)
                    item.CopyFrom(proto_obj)

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size

                return response

        except Exception as e:
            traceback.print_exc()
            logger.error(f"Error listing Health: {e}")
            return health_pb2.HealthListResponse()

    async def Update(self, request, context):
        try:
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            health_id = request_dict.pop("id")
            metadatas = request_dict.pop("metadatas", {})

            with get_db_session() as db:
                health = db.query(Health).filter(Health.id == health_id).first()

                if not health:
                    return health_pb2.CreateHealthResponse(
                        error=health_pb2.ErrorResponse(
                            status="error",
                            message="Health record not found"
                        )
                    )

                for key, value in request_dict.items():
                    setattr(health, key, value)

                if metadatas:
                    health.metadatas = {
                        **(health.metadatas or {}),
                        **metadatas
                    }

                db.commit()
                db.refresh(health)

                base_health = orm_to_proto(health, health_pb2.BaseHealth)
                return health_pb2.CreateHealthResponse(data=base_health)

        except Exception as e:
            return health_pb2.CreateHealthResponse(
                error=health_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )

    async def Delete(self, request, context):
        try:
            with get_db_session() as db:
                health = db.query(Health).filter(Health.id == request.id).first()

                if not health:
                    return health_pb2.ErrorResponse(
                        status="error",
                        message="Health record not found"
                    )

                health.is_active = False
                health.deleted_at = datetime.utcnow()

                db.commit()

                return health_pb2.ErrorResponse(
                    status="success",
                    message="Health record deleted successfully"
                )

        except Exception as e:
            return health_pb2.ErrorResponse(
                status="error",
                message=str(e)
            )

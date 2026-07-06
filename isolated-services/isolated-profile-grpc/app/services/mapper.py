# import aiofiles
import traceback
import grpc
import json
import logging
import tempfile
import os
from google.protobuf import empty_pb2
from generated import mapper_pb2, mapper_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Mapper
from pydantic import ValidationError
from google.protobuf.json_format import MessageToDict
from app.schemas.mapper import MapperCreate
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct

logger = logging.getLogger(__name__)

class MapperService(mapper_pb2_grpc.MapperServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating Mapper...")
            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            # Validate with Pydantic
            try:
                validated_data = MapperCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                return mapper_pb2.CreateMapperResponse(
                    error=mapper_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )

            with get_db_session() as db:
                new_mapper = Mapper(**validated_data.dict())
                db.add(new_mapper)
                db.commit()
                db.refresh(new_mapper)

            # Convert ORM → Proto
            base_mapper = orm_to_proto(new_mapper, mapper_pb2.BaseMapper)
            logger.info(f"Created Mapper: {base_mapper}")
            return mapper_pb2.CreateMapperResponse(data=base_mapper)
        except Exception as e:
            return mapper_pb2.CreateMapperResponse(
                error=mapper_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        
    async def Read(self, request, context):
        try:
            with get_db_session() as db:
                mapper = db.query(Mapper).filter(Mapper.id == request.id).first()
                if not mapper:
                    return mapper_pb2.CreateMapperResponse(
                        error=mapper_pb2.ErrorResponse(
                            status="error",
                            message="Mapper not found"
                        )
                    )
                base_mapper = orm_to_proto(mapper, mapper_pb2.BaseMapper)
                return mapper_pb2.CreateMapperResponse(data=base_mapper)
        except Exception as e:
            return mapper_pb2.CreateMapperResponse(
                error=mapper_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )

    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Mapper)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Mapper, key, None)
                    if column is not None:
                        # Get the actual type class
                        column_type = type(column.type).__name__
                        logger.info(f"Column type class: {column_type}")
                        
                        # List of types that support ILIKE directly
                        text_types = ['String', 'VARCHAR', 'Text', 'Unicode', 'UnicodeText']
                        
                        if column_type in text_types:
                            query = query.filter(column.ilike(f"%{value}%"))
                        else:
                            # Cast everything else to String to be safe
                            query = query.filter(cast(column, String).ilike(f"%{value}%"))

                search_meta = struct_to_dict(getattr(request.search_key, "metadatas", Struct()))
                for key, value in search_meta.items():
                    query = query.filter(
                        and_(
                            Mapper.metadatas.has_key(key),
                            cast(Mapper.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Mapper, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Mapper.metadatas.has_key(key),
                            Mapper.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = mapper_pb2.MapperListResponse()
                for mapper in result:
                    item = response.data.add()
                    item.id = str(mapper.id)
                    item.metadatas=mapper.metadatas if mapper.metadatas else {}
                    item.created_at=mapper.created_at.isoformat() if mapper.created_at else ""
                    item.updated_at=mapper.updated_at.isoformat() if mapper.updated_at else ""
                    item.deleted_at=mapper.deleted_at.isoformat() if mapper.deleted_at else ""
                    item.is_active=mapper.is_active
                    item.from_id =str(mapper.from_id)
                    item.from_type = mapper.from_type
                    item.to_id = str(mapper.to_id)
                    item.to_type = mapper.to_type

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            traceback.print_exc()
            logger.info(f"Error listing Mapper: {e}")
    
    async def Update(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )
            id = request_dict.pop("id")
            metadatas = request_dict.pop("metadatas", {})

            with get_db_session() as db:
                mapper_obj = db.query(Mapper).filter(Mapper.id == id).first()
                logger.info(mapper_obj, 'mapper_obj')
                if not mapper_obj:
                    return mapper_pb2.CreateMapperResponse(
                        error=mapper_pb2.ErrorResponse(
                            status="error",
                            message="Mapper not found"
                        )
                    )
                # Dynamically update fields
                for key, value in request_dict.items():
                    setattr(mapper_obj, key, value)

                if metadatas:
                    mapper_obj.metadatas = {
                        **(mapper_obj.metadatas or {}),
                        **metadatas
                    }

                db.commit()
                db.refresh(mapper_obj)

                # Convert ORM → Proto
                base_mapper = orm_to_proto(mapper_obj, mapper_pb2.BaseMapper)
            return mapper_pb2.CreateMapperResponse(data=base_mapper)
        except Exception as e:
            return mapper_pb2.CreateMapperResponse(
                error=mapper_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        

    async def Delete(self, request, context):
        with get_db_session() as db:
            mapper_obj = db.query(Mapper).filter(Mapper.id == request.id).first()

            if not mapper_obj:
                return mapper_pb2.ErrorResponse(
                    status="error",
                    message="Mapper not found"
                )

            db.delete(mapper_obj)
            db.commit()
            return mapper_pb2.ErrorResponse(
                    status="success",
                    message="Record deleted successfully"
                )




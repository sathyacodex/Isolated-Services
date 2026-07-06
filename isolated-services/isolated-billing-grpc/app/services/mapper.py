# import aiofiles
import grpc
import json
import logging
import tempfile
import os
from google.protobuf import empty_pb2
from generated import mapper_pb2, mapper_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct
from database import get_db_session
from models import Mapper
from pydantic import ValidationError
from google.protobuf.json_format import MessageToDict
from app.schemas.mapper import MapperCreate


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

    async def List(self, request, context):
        try:
            id = request.id

            page = request.page or 1
            page_size = request.page_size or 20
            offset = (page - 1) * page_size

            filters = []

            if id:
                filters.append(Mapper.id == id)

            with get_db_session() as session:
                query = session.query(Mapper)

                if filters:
                    query = query.filter(*filters)

                total = query.count()

                rows = query.order_by(Mapper.created_at.asc()).offset(offset).limit(page_size).all()

            response = mapper_pb2.MapperListResponse()
            response.total = total
            response.page = page
            response.page_size = page_size
            response.total_pages = (total + page_size - 1) // page_size

            for row in rows:
                item = mapper_pb2.BaseMapper(
                    id=str(row.id),
                    metadatas=row.metadatas if row.metadatas else {},
                    created_at=row.created_at.isoformat() if row.created_at else "",
                    updated_at=row.updated_at.isoformat() if row.updated_at else "",
                    deleted_at=row.deleted_at.isoformat() if row.deleted_at else "",
                    is_active=row.is_active,
                    from_id= str(row.from_id),
                    from_type= row.from_type,
                    to_id= str(row.to_id),
                    to_type= row.to_type
                    
                )
                response.data.append(item)

            return response
        except Exception as e:
            logger.info(f"Error listing Mappers: {e}")
    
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




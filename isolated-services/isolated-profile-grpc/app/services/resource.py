# import aiofiles
import traceback
import grpc
import json
import logging
import tempfile
import os
from google.protobuf import empty_pb2
from generated import resource_pb2, resource_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Resource
from pydantic import ValidationError
from google.protobuf.json_format import MessageToDict
from app.schemas.resource import ResourceCreate
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct

logger = logging.getLogger(__name__)

class ResourceService(resource_pb2_grpc.ResourceServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating Resource...")
            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True,
                always_print_fields_with_no_presence=True
            )

            # Validate with Pydantic
            try:
                validated_data = ResourceCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                return resource_pb2.CreateResourceResponse(
                    error=resource_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )

            with get_db_session() as db:
                new_resource = Resource(**validated_data.dict())
                db.add(new_resource)
                db.commit()
                db.refresh(new_resource)

            # Convert ORM → Proto
            base_resource = orm_to_proto(new_resource, resource_pb2.BaseResource)

            logger.info(f"Created resource: {base_resource}")
            return resource_pb2.CreateResourceResponse(data=base_resource)
        except Exception as e:
            return resource_pb2.CreateResourceResponse(
                error=resource_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        
    async def Read(self, request, context):
        try:
            with get_db_session() as db:
                resource = db.query(Resource).filter(Resource.id == request.id).first()
                if not resource:
                    return resource_pb2.CreateResourceResponse(
                        error=resource_pb2.ErrorResponse(
                            status="error",
                            message="Resource not found"
                        )
                    )
                base_resource = orm_to_proto(resource, resource_pb2.BaseResource)
                return resource_pb2.CreateResourceResponse(data=base_resource)
        except Exception as e:
            return resource_pb2.CreateResourceResponse(
                error=resource_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )

    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Resource)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Resource, key, None)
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
                            Resource.metadatas.has_key(key),
                            cast(Resource.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Resource, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Resource.metadatas.has_key(key),
                            Resource.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = resource_pb2.ResourceListResponse()
                for resource in result:
                    item = response.data.add()
                    item.id = str(resource.id)
                    item.metadatas=resource.metadatas if resource.metadatas else {}
                    item.created_at=resource.created_at.isoformat() if resource.created_at else ""
                    item.updated_at=resource.updated_at.isoformat() if resource.updated_at else ""
                    item.deleted_at=resource.deleted_at.isoformat() if resource.deleted_at else ""
                    item.is_active=resource.is_active
                    item.account_id = str(resource.account_id)
                    item.name = resource.name if resource.name else ""
                    item.nickname = resource.nickname if resource.nickname else ""
                    item.description = resource.description if resource.description else ""
                    item.currency = resource.currency if resource.currency else ""
                    item.balance = resource.balance if resource.balance else 0.0
                    item.payment_type = resource.payment_type if resource.payment_type else ""
                    item.type = resource.type if resource.type else ""
                    item.number = resource.number if resource.number else ""
                    item.expiry = resource.expiry if resource.expiry else ""
                    item.is_primary = resource.is_primary if resource.is_primary else False
                    item.beneficiary_id = resource.beneficiary_id if resource.beneficiary_id else ""

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            traceback.print_exc()
            logger.info(f"Error listing resources: {e}")
    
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
                resource_obj = db.query(Resource).filter(Resource.id == id).first()
                logger.info("resource_obj=%s", resource_obj)

                if not resource_obj:
                    return resource_pb2.CreateResourceResponse(
                        error=resource_pb2.ErrorResponse(
                            status="error",
                            message="Resource not found"
                        )
                    )
                
                # Dynamically update fields
                for key, value in request_dict.items():
                    setattr(resource_obj, key, value)

                if metadatas:
                    resource_obj.metadatas = {
                        **(resource_obj.metadatas or {}),
                        **metadatas
                    }

                db.commit()
                db.refresh(resource_obj)

                # Convert ORM → Proto
                base_resource = orm_to_proto(resource_obj, resource_pb2.BaseResource)
            return resource_pb2.CreateResourceResponse(data=base_resource)
        except Exception as e:
            return resource_pb2.CreateResourceResponse(
                error=resource_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        

    async def Delete(self, request, context):
        with get_db_session() as db:
            resource_obj = db.query(Resource).filter(Resource.id == request.id).first()

            if not resource_obj:
                return resource_pb2.ErrorResponse(
                    status="error",
                    message="resource not found"
                )

            db.delete(resource_obj)
            db.commit()
            return resource_pb2.ErrorResponse(
                    status="success",
                    message="Record deleted successfully"
                )




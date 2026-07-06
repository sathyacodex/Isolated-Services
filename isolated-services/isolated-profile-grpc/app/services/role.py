import json
import logging
import os
import traceback
from generated import role_pb2, role_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Role
from google.protobuf.json_format import MessageToDict
from pydantic import ValidationError
from app.schemas.role import RoleCreate
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct

logger = logging.getLogger(__name__)

class RoleService(role_pb2_grpc.RoleServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating Role...")
            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            # Validate with Pydantic
            try:
                validated_data = RoleCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                return role_pb2.CreateRoleResponse(
                    error=role_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )

            with get_db_session() as db:
                new_role = Role(**validated_data.dict())
                db.add(new_role)
                db.commit()
                db.refresh(new_role)

            # Convert ORM → Proto
            base_role = orm_to_proto(new_role, role_pb2.BaseRole)
            logger.info(f"Created Role: {base_role}")
            return role_pb2.CreateRoleResponse(data=base_role)
        except Exception as e:
            return role_pb2.CreateRoleResponse(
                error=role_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        
    async def Read(self, request, context):
        try:
            with get_db_session() as db:
                role = db.query(Role).filter(Role.id == request.id).first()
                if not role:
                    return role_pb2.CreateRoleResponse(
                        error=role_pb2.ErrorResponse(
                            status="error",
                            message="Role not found"
                        )
                    )
                base_role = orm_to_proto(role, role_pb2.BaseRole)
                return role_pb2.CreateRoleResponse(data=base_role)
        except Exception as e:
            return role_pb2.CreateRoleResponse(
                error=role_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )

    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Role)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Role, key, None)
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
                            Role.metadatas.has_key(key),
                            cast(Role.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Role, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Role.metadatas.has_key(key),
                            Role.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = role_pb2.RoleListResponse()
                for role in result:
                    item = response.data.add()
                    item.id = str(role.id)
                    item.metadatas=role.metadatas if role.metadatas else {}
                    item.created_at=role.created_at.isoformat() if role.created_at else ""
                    item.updated_at=role.updated_at.isoformat() if role.updated_at else ""
                    item.deleted_at=role.deleted_at.isoformat() if role.deleted_at else ""
                    item.is_active=role.is_active
                    item.title = role.title if role.title else ""
                    item.description = role.description if role.description else ""
                    item.permissions = role.permissions if role.permissions else {}

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            traceback.print_exc()
            logger.info(f"Error listing Role: {e}")
    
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
                role_obj = db.query(Role).filter(Role.id == id).first()
                logger.info(role_obj, 'role_obj')
                if not role_obj:
                    return role_pb2.CreateRoleResponse(
                        error=role_pb2.ErrorResponse(
                            status="error",
                            message="Role not found"
                        )
                    )
                # Dynamically update fields
                for key, value in request_dict.items():
                    setattr(role_obj, key, value)

                if metadatas:
                    role_obj.metadatas = {
                        **(role_obj.metadatas or {}),
                        **metadatas
                    }

                db.commit()
                db.refresh(role_obj)

                # Convert ORM → Proto
                base_role = orm_to_proto(role_obj, role_pb2.BaseRole)
            return role_pb2.CreateRoleResponse(data=base_role)
        except Exception as e:
            return role_pb2.CreateRoleResponse(
                error=role_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        

    async def Delete(self, request, context):
        with get_db_session() as db:
            role_obj = db.query(Role).filter(Role.id == request.id).first()

            if not role_obj:
                return role_pb2.ErrorResponse(
                    status="error",
                    message="Role not found"
                )

            db.delete(role_obj)
            db.commit()
            return role_pb2.ErrorResponse(
                    status="success",
                    message="Record deleted successfully"
                )




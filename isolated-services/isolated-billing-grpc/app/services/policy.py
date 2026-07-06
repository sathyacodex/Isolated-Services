from datetime import date, datetime
from decimal import Decimal
import json
import logging
import traceback
from uuid import UUID
from google.protobuf import empty_pb2
import grpc
from generated import policy_pb2, policy_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Policy
from google.protobuf.json_format import MessageToDict
from app.schemas.policy import PolicyCreate
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import JSONB, ENUM
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct
from sqlalchemy.inspection import inspect
from app.orm_to_dict import orm_to_dict
from google.protobuf.struct_pb2 import Struct
from google.protobuf.json_format import ParseDict

logger = logging.getLogger(__name__)


class PolicyService(policy_pb2_grpc.PolicyServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating Policy...")
            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            # Validate with Pydantic
            try:
                validated_data = PolicyCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                return policy_pb2.CreatePolicyResponse(
                    error=policy_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )
            
            logger.info(f"Validated data: {validated_data}")

            with get_db_session() as db:
                new_acc = Policy(**validated_data.dict())
                db.add(new_acc)
                db.commit()
                db.refresh(new_acc)

            # Convert ORM → Proto
            base_acc = orm_to_proto(new_acc, policy_pb2.BasePolicy)
            logger.info(f"Created Policy: {base_acc}")
            return policy_pb2.CreatePolicyResponse(data=base_acc)
        except Exception as e:
            return policy_pb2.CreatePolicyResponse(
                error=policy_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )


    async def Read(self, request, context):
        try:
            with get_db_session() as db:
                result = db.query(Policy).filter(Policy.id == request.id).first()

                if not result:
                    return policy_pb2.ReadPolicy(data=Struct())

                # ---------------------------
                # Base Policy
                # ---------------------------
                policy_obj = result
                response_dict = orm_to_dict(policy_obj)

                # ---------------------------
                # Return as Struct-compatible dict
                # ---------------------------
                return policy_pb2.ReadPolicy(data=response_dict)

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return policy_pb2.ReadPolicy()

        
        
    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Policy)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Policy, key, None)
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
                            Policy.metadatas.has_key(key),
                            cast(Policy.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Policy, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Policy.metadatas.has_key(key),
                            Policy.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = policy_pb2.PolicyListResponse()
                for policy in result:
                    item = response.data.add()
                    item.id = str(policy.id)
                    item.metadatas=policy.metadatas if policy.metadatas else {}
                    item.created_at=policy.created_at.isoformat() if policy.created_at else ""
                    item.updated_at=policy.updated_at.isoformat() if policy.updated_at else ""
                    item.deleted_at=policy.deleted_at.isoformat() if policy.deleted_at else ""
                    item.is_active=policy.is_active
                    item.policy_no = policy.policy_no if policy.policy_no else ""
                    item.policy_file = policy.policy_file if policy.policy_file else ""
                    item.reason = policy.reason if policy.reason else ""
                    item.description = policy.description if policy.description else ""
                    item.refund_to = policy.refund_to if policy.refund_to else {}
                    item.user_type = policy.user_type if policy.user_type else ""
                    item.policy_type = policy.policy_type if policy.policy_type else ""

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            traceback.print_exc()
            logger.info(f"Error listing policys: {e}")
    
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
                acc_obj = db.query(Policy).filter(Policy.id == id).first()
                logger.info(acc_obj, 'acc_obj')
                if not acc_obj:
                    return policy_pb2.CreatePolicyResponse(
                        error=policy_pb2.ErrorResponse(
                            status="error",
                            message="Policy not found"
                        )
                    )
                
                logger.info(f"Before Request dict: {request_dict}")
                
                # Dynamically update fields
                for key, value in request_dict.items():
                    setattr(acc_obj, key, value)

                if metadatas:
                    acc_obj.metadatas = {
                        **(acc_obj.metadatas or {}),
                        **metadatas
                    }

                db.commit()
                db.refresh(acc_obj)

                # Convert ORM → Proto
                base_acc = orm_to_proto(acc_obj, policy_pb2.BasePolicy)
            return policy_pb2.CreatePolicyResponse(data=base_acc)
        except Exception as e:
            return policy_pb2.CreatePolicyResponse(
                error=policy_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        

    async def Delete(self, request, context):
        with get_db_session() as db:
            acc_obj = db.query(Policy).filter(Policy.id == request.id).first()

            if not acc_obj:
                return policy_pb2.ErrorResponse(
                    status="error",
                    message="Policy not found"
                )

            db.delete(acc_obj)
            db.commit()
            return policy_pb2.ErrorResponse(
                    status="success",
                    message="Record deleted successfully"
                )
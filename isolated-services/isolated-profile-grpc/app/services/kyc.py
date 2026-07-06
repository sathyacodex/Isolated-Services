import json
import logging
import traceback
from generated import kyc_pb2, kyc_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Kyc
from pydantic import ValidationError
from google.protobuf.json_format import MessageToDict
from app.schemas.kyc import KycCreate
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct

logger = logging.getLogger(__name__)

class KycService(kyc_pb2_grpc.KycServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating Kyc...")
            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            # Validate with Pydantic
            try:
                validated_data = KycCreate(**request_dict)
            except ValidationError as e:
                logger.exception("Validation error while creating Kyc")
                struct_err = pydantic_error_to_struct(e.errors())
                return kyc_pb2.CreateKycResponse(
                    error=kyc_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )

            with get_db_session() as db:
                new_kyc = Kyc(**validated_data.dict())
                db.add(new_kyc)
                db.commit()
                db.refresh(new_kyc)

            # Convert ORM → Proto
            base_kyc = orm_to_proto(new_kyc, kyc_pb2.BaseKyc)
            logger.info(f"Created Kyc: {base_kyc}")
            return kyc_pb2.CreateKycResponse(data=base_kyc)
        except Exception as e:
            logger.exception("Exception while creating Kyc")
            return kyc_pb2.CreateKycResponse(
                error=kyc_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        
    async def Read(self, request, context):
        try:
            logger.info(f"Reading Kyc with ID: {request.id}")
            with get_db_session() as db:
                kyc = db.query(Kyc).filter(Kyc.id == request.id).first()
                if not kyc:
                    return kyc_pb2.CreateKycResponse(
                        error=kyc_pb2.ErrorResponse(
                            status="error",
                            message="Kyc not found"
                        )
                    )
                base_kyc = orm_to_proto(kyc, kyc_pb2.BaseKyc)
                return kyc_pb2.CreateKycResponse(data=base_kyc)
        except Exception as e:
            logger.exception(f"Exception while reading Kyc with ID {request.id}")
            return kyc_pb2.CreateKycResponse(
                error=kyc_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )

    async def List(self, request, context):
        try:
            logger.info(f'list kyc called')
            with get_db_session() as db:
                query = db.query(Kyc)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Kyc, key, None)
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
                            Kyc.metadatas.has_key(key),
                            cast(Kyc.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Kyc, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Kyc.metadatas.has_key(key),
                            Kyc.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = kyc_pb2.KycListResponse()
                for kyc in result:
                    item = response.data.add()
                    item.id = str(kyc.id)
                    item.metadatas=kyc.metadatas if kyc.metadatas else {}
                    item.created_at=kyc.created_at.isoformat() if kyc.created_at else ""
                    item.updated_at=kyc.updated_at.isoformat() if kyc.updated_at else ""
                    item.deleted_at=kyc.deleted_at.isoformat() if kyc.deleted_at else ""
                    item.is_active=kyc.is_active
                    item.account_id = str(kyc.account_id) if kyc.account_id else ""
                    item.name = kyc.name if kyc.name else ""
                    item.path = kyc.path if kyc.path else ""
                    item.status = kyc.status if kyc.status else ""
                    item.description = kyc.description if kyc.description else ""
                    item.reason = kyc.reason if kyc.reason else ""

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            logger.exception("Exception while listing Kyc")
            return kyc_pb2.KycListResponse()
            
    
    async def Update(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            logger.info(f"Updating Kyc with ID: {request.id}")
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )
            id = request_dict.pop("id")
            metadatas = request_dict.pop("metadatas", {})

            with get_db_session() as db:
                kyc_obj = db.query(Kyc).filter(Kyc.id == id).first()
                logger.info(kyc_obj, 'kyc_obj')
                if not kyc_obj:
                    return kyc_pb2.CreateKycResponse(
                        error=kyc_pb2.ErrorResponse(
                            status="error",
                            message="Kyc not found"
                        )
                    )
                # Dynamically update fields
                for key, value in request_dict.items():
                    setattr(kyc_obj, key, value)

                if metadatas:
                    kyc_obj.metadatas = {
                        **(kyc_obj.metadatas or {}),
                        **metadatas
                    }

                db.commit()
                db.refresh(kyc_obj)

                # Convert ORM → Proto
                base_kyc = orm_to_proto(kyc_obj, kyc_pb2.BaseKyc)
            return kyc_pb2.CreateKycResponse(data=base_kyc)
        except Exception as e:
            logger.exception(f"Exception while updating Kyc with ID {request.id}")
            return kyc_pb2.CreateKycResponse(
                error=kyc_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        

    async def Delete(self, request, context):
        try:
            logger.info(f"Deleting Kyc with ID: {request.id}")
            with get_db_session() as db:
                kyc_obj = db.query(Kyc).filter(Kyc.id == request.id).first()

                if not kyc_obj:
                    return kyc_pb2.ErrorResponse(
                        status="error",
                        message="Kyc not found"
                    )

                db.delete(kyc_obj)
                db.commit()
                return kyc_pb2.ErrorResponse(
                        status="success",
                        message="Record deleted successfully"
                    )
        except Exception as e:
            logger.exception(f"Exception while deleting Kyc with ID {request.id}")
            return kyc_pb2.ErrorResponse(
                status="error",
                message=str(e)
            )




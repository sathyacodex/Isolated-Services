import json
import logging
import traceback
from generated import address_pb2, address_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Address
from google.protobuf.json_format import MessageToDict
from pydantic import ValidationError
from app.schemas.address import AddressCreate
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct


logger = logging.getLogger(__name__)

class AddressService(address_pb2_grpc.AddressServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating Address...")
            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            # Validate with Pydantic
            try:
                validated_data = AddressCreate(**request_dict)
            except ValidationError as e:
                logger.exception("Validation error while creating address")
                struct_err = pydantic_error_to_struct(e.errors())
                return address_pb2.CreateAddressResponse(
                    error=address_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )

            # logger.info(f"Validated data: {validated_data.model_dump()}")
            
            with get_db_session() as db:
                new_address = Address(**validated_data.model_dump())
                db.add(new_address)
                db.commit()
                db.refresh(new_address)

            # Convert ORM → Proto
            base_acc = orm_to_proto(new_address, address_pb2.BaseAddress)
            # logger.info(f"Created Address: {base_acc}")
            return address_pb2.CreateAddressResponse(data=base_acc)
        except Exception as e:
            logger.exception("Exception while creating address")
            return address_pb2.CreateAddressResponse(
                error=address_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        
    async def Read(self, request, context):
        try:
            logger.info(f"Reading Address with ID: {request.id}")
            with get_db_session() as db:
                address = db.query(Address).filter(Address.id == request.id).first()
                if not address:
                    return address_pb2.CreateAddressResponse(
                        error=address_pb2.ErrorResponse(
                            status="error",
                            message="Address not found"
                        )
                    )
                base_acc = orm_to_proto(address, address_pb2.BaseAddress)
                return address_pb2.CreateAddressResponse(data=base_acc)
        except Exception as e:
            logger.exception(f"Exception while reading address with ID {request.id}")
            return address_pb2.CreateAddressResponse(
                error=address_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )

    async def List(self, request, context):
        try:
            logger.info(f'list request received')
            with get_db_session() as db:
                query = db.query(Address)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Address, key, None)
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
                            Address.metadatas.has_key(key),
                            cast(Address.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Address, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Address.metadatas.has_key(key),
                            Address.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = address_pb2.AddressListResponse()
                for address in result:
                    item = response.data.add()
                    item.id = str(address.id)
                    item.metadatas=address.metadatas if address.metadatas else {}
                    item.created_at=address.created_at.isoformat() if address.created_at else ""
                    item.updated_at=address.updated_at.isoformat() if address.updated_at else ""
                    item.deleted_at=address.deleted_at.isoformat() if address.deleted_at else ""
                    item.is_active=address.is_active
                    item.account_id = str(address.account_id)
                    item.title = address.title if address.title else ""
                    item.nickname = address.nickname if address.nickname else ""
                    item.address = address.address if address.address else ""
                    item.address_type = address.address_type if address.address_type else ""
                    item.city = address.city if address.city else ""
                    item.state = address.state if address.state else ""
                    item.zip_code = address.zip_code if address.zip_code else ""
                    item.coordinates = address.coordinates if address.coordinates else {}
                    item.landmark = address.landmark if address.landmark else ""
                    item.is_primary = address.is_primary if address.is_primary else False
                    item.phone_number = address.phone_number if address.phone_number else ""
                    item.country_code = address.country_code if address.country_code else ""


                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            logger.exception("Exception while listing addresses")
    
    async def Update(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            logger.info(f'update request received for id: {request.id}')
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )
            id = request_dict.pop("id")
            metadatas = request_dict.pop("metadatas", {})

            with get_db_session() as db:
                address_obj = db.query(Address).filter(Address.id == id).first()
                logger.info(address_obj, 'address_obj')
                if not address_obj:
                    return address_pb2.CreateAddressResponse(
                        error=address_pb2.ErrorResponse(
                            status="error",
                            message="Address not found"
                        )
                    )
                # Dynamically update fields
                for key, value in request_dict.items():
                    setattr(address_obj, key, value)

                if metadatas:
                    address_obj.metadatas = {
                        **(address_obj.metadatas or {}),
                        **metadatas
                    }

                db.commit()
                db.refresh(address_obj)

                # Convert ORM → Proto
                base_address = orm_to_proto(address_obj, address_pb2.BaseAddress)
            return address_pb2.CreateAddressResponse(data=base_address)
        except Exception as e:
            logger.exception(f"Exception while updating address for ID {request.id}")
            return address_pb2.CreateAddressResponse(
                error=address_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        

    async def Delete(self, request, context):
        logger.info(f'delete request received for id: {request.id}')
        try:
            with get_db_session() as db:
                address_obj = db.query(Address).filter(Address.id == request.id).first()

                if not address_obj:
                    return address_pb2.ErrorResponse(
                        status="error",
                        message="Address not found"
                    )

                db.delete(address_obj)
                db.commit()
                return address_pb2.ErrorResponse(
                        status="success",
                        message="Record deleted successfully"
                    )
        except Exception as e:
            logger.exception(f"Exception while deleting address for ID {request.id}")
            return address_pb2.ErrorResponse(
                status="error",
                message=str(e)
            )



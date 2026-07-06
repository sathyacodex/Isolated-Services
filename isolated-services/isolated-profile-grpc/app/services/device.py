from datetime import date, datetime
from decimal import Decimal
import json
import logging
import traceback
from uuid import UUID
from google.protobuf import empty_pb2
import grpc
from generated import device_pb2, device_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Device
from google.protobuf.json_format import MessageToDict
from app.schemas.device import DeviceCreate
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import JSONB, ENUM
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct
from sqlalchemy.inspection import inspect
from app.orm_to_dict import orm_to_dict
from google.protobuf.struct_pb2 import Struct
from google.protobuf.json_format import ParseDict

logger = logging.getLogger(__name__)


class DeviceService(device_pb2_grpc.DeviceServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating Device...")
            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            # Validate with Pydantic
            try:
                validated_data = DeviceCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                return device_pb2.CreateDeviceResponse(
                    error=device_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )
            
            logger.info(f"Validated data: {validated_data}")

            with get_db_session() as db:
                new_acc = Device(**validated_data.dict())
                db.add(new_acc)
                db.commit()
                db.refresh(new_acc)

            # Convert ORM → Proto
            base_acc = orm_to_proto(new_acc, device_pb2.BaseDevice)
            logger.info(f"Created Device: {base_acc}")
            return device_pb2.CreateDeviceResponse(data=base_acc)
        except Exception as e:
            return device_pb2.CreateDeviceResponse(
                error=device_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )


    async def Read(self, request, context):
        try:
            with get_db_session() as db:
                result = db.query(Device).filter(Device.id == request.id).first()

                if not result:
                    return device_pb2.ReadDevice(data=Struct())

                # ---------------------------
                # Base Device
                # ---------------------------
                device_obj = result
                response_dict = orm_to_dict(device_obj)

                # ---------------------------
                # Return as Struct-compatible dict
                # ---------------------------
                return device_pb2.ReadDevice(data=response_dict)

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return device_pb2.ReadDevice()

        
        
    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Device)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Device, key, None)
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
                            Device.metadatas.has_key(key),
                            cast(Device.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Device, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Device.metadatas.has_key(key),
                            Device.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = device_pb2.DeviceListResponse()
                for device in result:
                    item = response.data.add()
                    item.id = str(device.id)
                    item.metadatas=device.metadatas if device.metadatas else {}
                    item.created_at=device.created_at.isoformat() if device.created_at else ""
                    item.updated_at=device.updated_at.isoformat() if device.updated_at else ""
                    item.deleted_at=device.deleted_at.isoformat() if device.deleted_at else ""
                    item.is_active=device.is_active
                    item.account_id = str(device.account_id) if device.account_id else ""
                    item.device_id = device.device_id if device.device_id else ""
                    item.notification_token = device.notification_token if device.notification_token else ""

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            traceback.print_exc()
            logger.info(f"Error listing devices: {e}")
    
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
                acc_obj = db.query(Device).filter(Device.id == id).first()
                logger.info(acc_obj, 'acc_obj')
                if not acc_obj:
                    return device_pb2.CreateDeviceResponse(
                        error=device_pb2.ErrorResponse(
                            status="error",
                            message="Device not found"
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
                base_acc = orm_to_proto(acc_obj, device_pb2.BaseDevice)
            return device_pb2.CreateDeviceResponse(data=base_acc)
        except Exception as e:
            return device_pb2.CreateDeviceResponse(
                error=device_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        

    async def Delete(self, request, context):
        with get_db_session() as db:
            acc_obj = db.query(Device).filter(Device.id == request.id).first()

            if not acc_obj:
                return device_pb2.ErrorResponse(
                    status="error",
                    message="Device not found"
                )

            db.delete(acc_obj)
            db.commit()
            return device_pb2.ErrorResponse(
                    status="success",
                    message="Record deleted successfully"
                )




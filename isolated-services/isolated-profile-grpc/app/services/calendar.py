# import aiofiles
import traceback
import grpc
import json
import logging
import tempfile
import os
from google.protobuf import empty_pb2
from generated import calendar_pb2, calendar_pb2_grpc
from helper import is_overlapping, orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import Calendar
from pydantic import ValidationError
from google.protobuf.json_format import MessageToDict
from app.schemas.calendar import CalendarCreate
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct
from env_reader import env



logger = logging.getLogger(__name__)

class CalendarService(calendar_pb2_grpc.CalendarServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating Calendar...")
            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            # Check for overlapping dates
            OVERLAP_SLOT = env.OVERLAP_SLOT
            if OVERLAP_SLOT == False:
                with get_db_session() as db:
                    is_overlap = is_overlapping(db, request_dict)
                    if is_overlap:
                        logger.error("Overlapping dates detected")
                        return calendar_pb2.CreateCalendarResponse(
                            error=calendar_pb2.ErrorResponse(
                                status="error",
                                message="Overlapping dates"
                            )
                        )

            # Validate with Pydantic
            try:
                validated_data = CalendarCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                logger.exception(f"Validation error while creating calendar: {e}")
                return calendar_pb2.CreateCalendarResponse(
                    error=calendar_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )

            with get_db_session() as db:
                new_calendar = Calendar(**validated_data.dict())
                db.add(new_calendar)
                db.commit()
                db.refresh(new_calendar)

            # Convert ORM → Proto
            base_calendar = orm_to_proto(new_calendar, calendar_pb2.BaseCalendar)
            # logger.info(f"Created Calendar: {base_calendar}")
            return calendar_pb2.CreateCalendarResponse(data=base_calendar)
        except Exception as e:
            logger.exception("Exception while creating calendar")
            return calendar_pb2.CreateCalendarResponse(
                error=calendar_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        
    async def Read(self, request, context):
        try:
            logger.info(f"Reading Calendar with ID: {request.id}")
            with get_db_session() as db:
                calendar = db.query(Calendar).filter(Calendar.id == request.id).first()
                if not calendar:
                    return calendar_pb2.CreateCalendarResponse(
                        error=calendar_pb2.ErrorResponse(
                            status="error",
                            message="Calendar not found"
                        )
                    )
                base_calendar = orm_to_proto(calendar, calendar_pb2.BaseCalendar)
                return calendar_pb2.CreateCalendarResponse(data=base_calendar)
        except Exception as e:
            logger.exception(f"Exception while reading calendar with ID {request.id}")
            return calendar_pb2.CreateCalendarResponse(
                error=calendar_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )

    async def List(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Calendar)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Calendar, key, None)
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
                            Calendar.metadatas.has_key(key),
                            cast(Calendar.metadatas[key].astext, String).ilike(f"%{value}%")
                        )
                    )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Calendar, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                for key, value in filter_meta.items():
                    query = query.filter(
                        and_(
                            Calendar.metadatas.has_key(key),
                            Calendar.metadatas[key].astext == str(value)
                        )
                    )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = calendar_pb2.CalendarListResponse()
                for calendar in result:
                    item = response.data.add()
                    item.id = str(calendar.id)
                    item.metadatas=calendar.metadatas if calendar.metadatas else {}
                    item.created_at=calendar.created_at.isoformat() if calendar.created_at else ""
                    item.updated_at=calendar.updated_at.isoformat() if calendar.updated_at else ""
                    item.deleted_at=calendar.deleted_at.isoformat() if calendar.deleted_at else ""
                    item.is_active=calendar.is_active
                    item.account_id = str(calendar.account_id)
                    item.title = calendar.title if calendar.title else ""
                    item.description = calendar.description if calendar.description else ""
                    item.start_date = calendar.start_date.isoformat() if calendar.start_date else ""
                    item.end_date = calendar.end_date.isoformat() if calendar.end_date else ""
                    item.start_time = calendar.start_time.isoformat() if calendar.start_time else ""
                    item.end_time = calendar.end_time.isoformat() if calendar.end_time else ""
                    item.timezone = calendar.timezone if calendar.timezone else ""
                    item.repeat_type = calendar.repeat_type if calendar.repeat_type else ""
                    item.blocked_for_id = str(calendar.blocked_for_id) if calendar.blocked_for_id else ""
                    item.blocked_for_type = calendar.blocked_for_type if calendar.blocked_for_type else ""

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
           logger.exception("Exception while listing calendars")
    
    async def Update(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            logger.info(f"Update request received for Calendar ID: {request.id}")
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )
            id = request_dict.pop("id")
            metadatas = request_dict.pop("metadatas", {})

            with get_db_session() as db:
                calendar_obj = db.query(Calendar).filter(Calendar.id == id).first()
                logger.info(calendar_obj, 'calendar_obj')
                if not calendar_obj:
                    return calendar_pb2.CreateCalendarResponse(
                        error=calendar_pb2.ErrorResponse(
                            status="error",
                            message="Calendar not found"
                        )
                    )
                # Dynamically update fields
                for key, value in request_dict.items():
                    setattr(calendar_obj, key, value)

                if metadatas:
                    calendar_obj.metadatas = {
                        **(calendar_obj.metadatas or {}),
                        **metadatas
                    }

                db.commit()
                db.refresh(calendar_obj)

                # Convert ORM → Proto
                base_calendar = orm_to_proto(calendar_obj, calendar_pb2.BaseCalendar)
            return calendar_pb2.CreateCalendarResponse(data=base_calendar)
        except Exception as e:
            logger.exception(f"Exception while updating calendar with ID {request.id}")
            return calendar_pb2.CreateCalendarResponse(
                error=calendar_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )
        

    async def Delete(self, request, context):
        logger.info(f"Delete request received for Calendar ID: {request.id}")
        try:
            with get_db_session() as db:
                calendar_obj = db.query(Calendar).filter(Calendar.id == request.id).first()

                if not calendar_obj:
                    return calendar_pb2.ErrorResponse(
                        status="error",
                        message="Calendar not found"
                    )

                db.delete(calendar_obj)
                db.commit()
                return calendar_pb2.ErrorResponse(
                        status="success",
                        message="Record deleted successfully"
                    )

        except Exception as e:
            logger.exception(f"Exception while deleting calendar with ID {request.id}")
            return calendar_pb2.ErrorResponse(
                        status="error",
                        message=str(e)
                    )


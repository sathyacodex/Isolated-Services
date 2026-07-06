import json
import traceback
from generated import room_pb2, room_pb2_grpc
from database import get_db_session
from models import Room, Participant
import logging
from helper import orm_to_proto
from models_enum import RoomStatus, RoomType
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct
from helper import struct_to_dict
from kafka_producer.producer import chat_producer
from base_logger import log_handler as logger
# logger = logging.getLogger(__name__)


class RoomService(room_pb2_grpc.RoomServiceServicer):

    async def Create(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            print(request, 'request')
            room_data = {
                "title": request.title,
                "description": request.description,
                "room_type": request.room_type,
                # "status": RoomStatus.OCCUPIED if request.room_type == RoomType.PERSONAL else RoomStatus.OPEN
                "status": request.status
            }
            with get_db_session() as db:
                new_room = Room(**room_data)
                db.add(new_room)
                db.commit()
                db.refresh(new_room)


                # Create participants
                for participant_id in request.participant_ids:
                    participant_data = {
                        "room_id": new_room.id,
                        "user_id": participant_id
                    }
                    new_participant = Participant(**participant_data)
                    db.add(new_participant)
                    db.commit()

                # Convert ORM → BaseRoom
                base_room = orm_to_proto(new_room, room_pb2.BaseRoom)
            return room_pb2.CreateRoomResponse(data=base_room)
        except Exception as e:
            logger.exception(f"Error in Create Room: {str(e)}")
            return room_pb2.CreateRoomResponse(
                error=room_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )

    async def ListRooms(self, request, context):
        try:
            # data = {
            #         # 'id': "c8807d10-6179-461e-bbc5-3d1411ecbc6d",
            #         # 'created_at': '2023-09-11 12:00:00',
            #         'service_name': 'chat',
            #         'log_type': 'info',
            #         'severity': 'INFO',
            #         'message': 'ListRooms',
            #         'metadata': {}
            #     }
            # await chat_producer(data)



            with get_db_session() as db:
                query = db.query(Room)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Room, key, None)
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
                # Uncomment if metadata search is implemented
                # search_meta = struct_to_dict(getattr(request.search_key, "metadatas", Struct()))
                # for key, value in search_meta.items():
                #     query = query.filter(
                #         and_(
                #             Room.metadatas.has_key(key),
                #             cast(Room.metadatas[key].astext, String).ilike(f"%{value}%")
                #         )
                #     )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Room, key, None)
                    if column is not None:
                        query = query.filter(column == value)
                        
                # uncomment if metadata filter is implemented
                # filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                # for key, value in filter_meta.items():
                #     query = query.filter(
                #         and_(
                #             Room.metadatas.has_key(key),
                #             Room.metadatas[key].astext == str(value)
                #         )
                #     )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = room_pb2.RoomListResponse()
                for room in result:
                    item = response.items.add()
                    item.id = str(room.id)
                    # uncomment if metadata is implemented
                    # item.metadatas=json.dumps(room.metadatas) if room.metadatas else ""
                    item.created_at=room.created_at.isoformat() if room.created_at else ""
                    item.updated_at=room.updated_at.isoformat() if room.updated_at else ""
                    item.deleted_at=room.deleted_at.isoformat() if room.deleted_at else ""
                    item.is_active=room.is_active
                    item.title=room.title
                    item.description=room.description
                    item.room_type=room.room_type
                    item.status=room.status

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            logger.exception(f"Error listing Room: {e}")
    
    async def Update(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            title = request.title
            description = request.description
            room_type = request.room_type
            participant_ids = request.participant_ids
            room_id = request.id

            with get_db_session() as db:
                room_obj = db.query(Room).filter(Room.id == room_id).first()
                logger.info(room_obj, 'room_obj')
                if not room_obj:
                    return room_pb2.CreateRoomResponse(
                        error=room_pb2.ErrorResponse(
                            status="error",
                            message="Room not found"
                        )
                    )
                if title:
                    room_obj.title = title
                if description:
                    room_obj.description = description
                if room_type:
                    room_obj.room_type = room_type
                if participant_ids:
                    if room_obj.status == RoomStatus.OPEN and room_obj.room_type == RoomType.SUPPORT:
                        # Create participants
                        for participant_id in request.participant_ids:
                            participant_data = {
                                "room_id": room_id,
                                "user_id": participant_id
                            }
                            new_participant = Participant(**participant_data)
                            db.add(new_participant)
                        room_obj.status = RoomStatus.OCCUPIED
                        db.commit()
                db.commit()
                db.refresh(room_obj)

                # Convert ORM → BaseRoom
                base_room = orm_to_proto(room_obj, room_pb2.BaseRoom)
            return room_pb2.CreateRoomResponse(data=base_room)
        except Exception as e:
            logger.exception(f"Error in Update Room: {str(e)}")
            return room_pb2.CreateRoomResponse(
                error=room_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )



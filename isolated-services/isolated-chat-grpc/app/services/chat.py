import asyncio
import uuid
import time
import traceback
from generated import chat_pb2_grpc, chat_pb2
from typing import Dict
import logging
from kafka_producer.producer import chat_producer
from mixins import RedisMixin
from database import get_db_session
# from models import ConversationData
from sqlalchemy.future import select
import json
from models import Message, Participant
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct
from helper import struct_to_dict
from base_logger import log_handler as logger
# logger = logging.getLogger(__name__)


class ChatService(chat_pb2_grpc.ChatServiceServicer, RedisMixin):
    def __init__(self):
        self._redis = None

    async def Chat(self, request_iterator, context):
        self._redis = await self.get_redis_client()

        # read metadata to identify the client
        md = dict(context.invocation_metadata())
        room_id = md.get("room_id")  # Postman must send metadata: conversation_id: 'uuid'
        username = md.get("username")  # Postman must send metadata: username: 'sender_id'

        # async def reader():
        #     async for msg in request_iterator:
        #         data = {
        #             "sender_id": msg.sender_id,
        #             # "receiver_id": msg.receiver_id,
        #             "room_id": msg.room_id,
        #             "message": msg.message,
        #         }
        #         await chat_producer(data)
        #         print("Pushed to Kafka:", data)

        # reader_task = asyncio.create_task(reader())

        try:
            last_id = "$"
            stream_key = f"chat:{room_id}"

            while True:
                messages = await self._redis.xread(
                    {stream_key: last_id},
                    block=0,     # wait forever
                    count=1
                )

                logger.info(f"Messages: {messages}")

                if messages:
                    _, entries = messages[0]
                    entry_id, fields = entries[0]
                    last_id = entry_id

                    # Only deliver messages meant for this user
                    with get_db_session() as db:
                        participant_ids = [
                            user_id
                            for (user_id,) in db.query(Participant.user_id)
                            .filter(
                                Participant.room_id == room_id,
                                Participant.user_id != fields["sender_id"]
                            )
                            .all()
                        ]

                        logger.info(f"Participant IDs: {participant_ids}")
                        logger.info(f"Username UUID: {uuid.UUID(username)}")

                        if uuid.UUID(username) in participant_ids:
                            logger.info(f"Delivering message to {username}: {fields}")
                            chat_msg = chat_pb2.ChatMessage(
                                sender_id=fields["sender_id"],
                                room_id=fields["room_id"],
                                message=fields["message"]
                            )
                            yield chat_msg

        finally:
            logger.info(f"Chat ended for user {username} in room {room_id}")
            # reader_task.cancel()


    async def ListMessages(self, request, context):
        try:
            with get_db_session() as db:
                query = db.query(Message)

                for key, value in getattr(request.search_key, "fields", {}).items():
                    column = getattr(Message, key, None)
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

                #Uncomment if metadata search is implemented
                # search_meta = struct_to_dict(getattr(request.search_key, "metadatas", Struct()))
                # for key, value in search_meta.items():
                #     query = query.filter(
                #         and_(
                #             Message.metadatas.has_key(key),
                #             cast(Message.metadatas[key].astext, String).ilike(f"%{value}%")
                #         )
                #     )

                for key, value in getattr(request.filter, "fields", {}).items():
                    column = getattr(Message, key, None)
                    if column is not None:
                        query = query.filter(column == value)

                #uncomment if metadata filter is implemented
                # filter_meta = struct_to_dict(getattr(request.filter, "metadatas", Struct()))
                # for key, value in filter_meta.items():
                #     query = query.filter(
                #         and_(
                #             Message.metadatas.has_key(key),
                #             Message.metadatas[key].astext == str(value)
                #         )
                #     )
                page = request.page or 1
                page_size = request.page_size or 20
                offset = (page - 1) * page_size
                total = query.count()
                result = query.offset(offset).limit(page_size).all()

                response = chat_pb2.MessageListResponse()
                for msg in result:
                    item = response.data.add()
                    item.id = str(msg.id)
                    # uncomment if metadata is implemented
                    # item.metadatas=json.dumps(msg.metadatas) if msg.metadatas else ""
                    item.created_at=msg.created_at.isoformat() if msg.created_at else ""
                    item.updated_at=msg.updated_at.isoformat() if msg.updated_at else ""
                    item.room_id= str(msg.room_id)
                    item.from_user_id= str(msg.from_user_id)
                    item.message= msg.message
                    item.message_type= msg.message_type

                response.total = total
                response.page = page
                response.page_size = page_size
                response.total_pages = (total + page_size - 1) // page_size
                return response
        except Exception as e:
            logger.exception(f"Error listing Messages: {e}")
# One to One Chat without Kafka, Redis
# class ChatService(chat_new_pb2_grpc.ChatServiceServicer):
#     def __init__(self):
#         # username -> asyncio.Queue
#         self._clients = {}
#         self._lock = asyncio.Lock()

#     async def Chat(self, request_iterator, context):
#         queue = asyncio.Queue()

#         # read metadata to identify the client
#         md = dict(context.invocation_metadata())
#         username = md.get("username")  # Postman must send metadata: username:user1

#         async with self._lock:
#             self._clients[username] = queue
#             print(f"{username} connected")

#         async def reader():
#             logger.info(f"Reader started for {username}")
#             async for msg in request_iterator:
#                 logger.info(f"Received message from {username}: {msg}")
#                 receiver = msg.receiver

#                 data = {
#                     "receiver": "user1",
#                     "text": "how can I help u",
#                     "timestamp": "15458",
#                     "user": "user2"
#                 }

#                 await chat_producer(data)

#                 async with self._lock:
#                     # deliver only to target user
#                     if receiver in self._clients:
#                         await self._clients[receiver].put(msg)

#         reader_task = asyncio.create_task(reader())

#         try:
#             while True:
#                 msg = await queue.get()
#                 yield msg
#         finally:
#             reader_task.cancel()
#             async with self._lock:
#                 self._clients.pop(username, None)
#                 print(f"{username} disconnected")
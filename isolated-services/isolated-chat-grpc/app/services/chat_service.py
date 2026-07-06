import asyncio
import json
import grpc
from redis.asyncio import Redis
from generated import chat_pb2, chat_pb2_grpc
# from mixins import RedisMixin
from kafka_producer.producer import chat_producer  # your existing producer
from base_logger import log_handler as logger


class ChatService(chat_pb2_grpc.ChatServiceServicer):

    async def SendMessage(self, request, context):
        """Receives message from client and sends to Kafka/Redis."""
        try:
            data = {
                "conversation_id": request.conversation_id,
                "from_id": request.from_id,
                "to_id": request.to_id,
                "message": request.message
            }

            # ✅ Send to Kafka topic
            await chat_producer(data)

            # # ✅ Optionally, push to Redis stream for real-time delivery
            # redis_client = await self.get_redis_client()
            # await redis_client.xadd(f"chat:{request.conversation_id}", {"message": json.dumps(data)})

            return chat_pb2.ChatResponse(status="success", message="Message sent successfully")
        except Exception as e:
            logger.exception(f"Error in SendMessage: {str(e)}")
            return chat_pb2.ChatResponse(status="error", message=str(e))

    async def ReceiveMessages(self, request, context):
        """Streams chat messages in real-time via Redis Streams."""
        redis_client = await self.get_redis_client()
        stream_key = f"chat:{request.conversation_id}"

        last_id = "0-0"
        try:
            while True:
                # Block until new messages arrive
                messages = await redis_client.xread({stream_key: last_id}, block=5000, count=10)
                if messages:
                    for stream, entries in messages:
                        for msg_id, fields in entries:
                            last_id = msg_id
                            msg_data = json.loads(fields["message"])
                            yield chat_pb2.ChatMessage(
                                conversation_id=msg_data["conversation_id"],
                                from_=msg_data["from"],
                                to=msg_data["to"],
                                message=msg_data["message"],
                                message_type=msg_data["message_type"],
                            )
        except asyncio.CancelledError:
            print("Client disconnected.")

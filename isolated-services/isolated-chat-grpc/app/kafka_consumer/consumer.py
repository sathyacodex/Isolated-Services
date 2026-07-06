import os
import asyncio
import json
import logging
from kafka_consumer.config import KafkaConsumerManager
from mixins import RedisMixin
from database import get_db_session
from sqlalchemy import insert
from models import Message
from env_reader import env
from base_logger import log_handler as logger


redis_obj = RedisMixin()


async def consume_chat_messages():
    logger.info("🟢 Kafka consumer task starting...")
    redis_client = await redis_obj.get_redis_client()
    consumer = await KafkaConsumerManager.get_consumer("chat")
    try:
        async for msg in consumer:
            data = json.loads(msg.value.decode())
            logger.info(f"📩 Consumed messages: {data}")
            # Optionally: write to Redis or DB here
            room_id = data["room_id"]
            stream_key = f"chat:{room_id}"

            data_dict = {
                "sender_id": data["sender_id"],
                # "receiver_id": data["receiver_id"],
                "room_id": data["room_id"],
                "message": data["message"],
            }

            await redis_client.xadd(stream_key, data_dict)

            print(f"Added to Redis stream {stream_key}: {data}")

            # Push into Redis list (queue)
            await redis_client.rpush("chat_queue", json.dumps(data_dict))
    except Exception as e:
        logger.exception(f"❌ Kafka consumer error: {e}")
    finally:
        await KafkaConsumerManager.close()


async def flush_chat_queue(
    interval=env.BATCH_UPDATE_INTERVAL,
    batch_size=env.BATCH_UPDATE_SIZE,
):
    """Flush chats from Redis list into Postgres in batches"""
    redis_client = await redis_obj.get_redis_client()
    while True:
        try:
            batch = []
            for _ in range(batch_size):
                item = await redis_client.lpop("chat_queue")
                if not item:
                    break
                data = json.loads(item)
                batch.append(
                    {
                        "room_id": data.get("room_id"),
                        "message": data.get("message"),
                        "from_user_id": data.get("sender_id"),
                        "message_type": "TEXT",
                    }
                )

            if batch:
                with get_db_session() as db:
                    db.execute(insert(Message), batch)
                    db.commit()
                    print(f"[DB Writer] Flushed {len(batch)} locations to DB")

        except Exception as e:
            logger.exception(f"❌ DB flush error: {e}")

        await asyncio.sleep(interval)

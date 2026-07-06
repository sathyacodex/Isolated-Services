import json
import os
from aiokafka import AIOKafkaProducer
from app.env_reader import env

KAFKA_LOG_HOST = env.KAFKA_LOG_HOST
KAFKA_LOG_PORT = env.KAFKA_LOG_PORT
LOG_TOPIC = env.LOG_KAFKA_TOPIC

BOOTSTRAP_SERVERS = f"{KAFKA_LOG_HOST}:{KAFKA_LOG_PORT}"

producer: AIOKafkaProducer | None = None


async def get_producer() -> AIOKafkaProducer:
    global producer
    if producer is None:
        producer = AIOKafkaProducer(
            bootstrap_servers=BOOTSTRAP_SERVERS,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        )
        await producer.start()
    return producer


async def send_log_event(payload: dict):
    prod = await get_producer()
    await prod.send_and_wait(LOG_TOPIC, payload)

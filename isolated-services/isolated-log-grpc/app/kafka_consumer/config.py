import os
from aiokafka import AIOKafkaConsumer
import asyncio


class KafkaConsumerManager:
    _consumer = None

    @classmethod
    async def get_consumer(cls, topic: str = None, force_new_group=False):
        if topic is None:
            topic = os.getenv("KAFKA_TOPIC", "log-service")

        kafka_host = os.getenv("KAFKA_HOST", "kafka")
        kafka_port = os.getenv("KAFKA_PORT", "9092")

        if cls._consumer is None:
            base_group = "isolated-log-service"
            group_id = f"{base_group}-group"
            if force_new_group:
                group_id = f"{base_group}-group-{int(asyncio.get_event_loop().time())}"
                print(f"⚠️ Using NEW consumer group_id → {group_id}")
            cls._consumer = AIOKafkaConsumer(
                topic,
                bootstrap_servers=f"{kafka_host}:{kafka_port}",
                enable_auto_commit=True,
                auto_offset_reset="earliest",
                group_id=group_id,
            )
            await cls._consumer.start()

        return cls._consumer

    @classmethod
    async def close(cls):
        if cls._consumer:
            await cls._consumer.stop()
            cls._consumer = None

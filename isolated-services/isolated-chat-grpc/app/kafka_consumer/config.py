import os
from aiokafka import AIOKafkaConsumer
from env_reader import env

class KafkaConsumerManager:
    _consumer = None

    @classmethod
    async def get_consumer(cls, topic: str = "chat"):
        """Lazily initialize and return a running AIOKafkaConsumer"""
        if cls._consumer is None:
            cls._consumer = AIOKafkaConsumer(
                topic,
                bootstrap_servers=f"{env.KAFKA_HOST}:{env.KAFKA_PORT}",
                enable_auto_commit=True,
                auto_offset_reset="latest",
                group_id="chat-consumer-group",
            )
            await cls._consumer.start()
        return cls._consumer

    @classmethod
    async def close(cls):
        """Gracefully close the consumer"""
        if cls._consumer:
            await cls._consumer.stop()
            cls._consumer = None
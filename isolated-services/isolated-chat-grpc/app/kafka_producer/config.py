import os
from aiokafka import AIOKafkaProducer
from env_reader import env

class KafkaProducerManager:
    _producer = None

    @classmethod
    async def get_producer(cls):
        """Lazily initialize and return a running AIOKafkaProducer"""
        if cls._producer is None:
            cls._producer = AIOKafkaProducer(
                bootstrap_servers=f"{env.KAFKA_HOST}:{env.KAFKA_PORT}"
            )
            await cls._producer.start()
        return cls._producer

    @classmethod
    async def close(cls):
        """Gracefully close the producer"""
        if cls._producer:
            await cls._producer.stop()
            cls._producer = None
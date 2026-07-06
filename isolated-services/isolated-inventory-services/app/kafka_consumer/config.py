from aiokafka import AIOKafkaConsumer
from env_reader import env

class KafkaConsumerManager:
    _consumers = {}  # Dictionary to store multiple consumers by topic

    @classmethod
    async def get_consumer(cls, topic: str = "cart", group_id: str = None):
        """Lazily initialize and return a running AIOKafkaConsumer for a specific topic"""
        if topic not in cls._consumers:
            # Use topic-specific group_id if not provided
            if group_id is None:
                group_id = f"{topic}-consumer-group"
                
            consumer = AIOKafkaConsumer(
                topic,
                bootstrap_servers=f"{env.KAFKA_HOST}:{env.KAFKA_PORT}",
                enable_auto_commit= False,
                auto_offset_reset= "earliest",
                group_id=group_id,
            )
            await consumer.start()
            cls._consumers[topic] = consumer
        return cls._consumers[topic]

    @classmethod
    async def close(cls, topic: str = None):
        """Gracefully close a specific consumer or all consumers
        
        Args:
            topic: If provided, closes only that topic's consumer.
                   If None, closes all consumers (for graceful shutdown).
        """
        if topic:
            # Close specific topic consumer
            if topic in cls._consumers:
                await cls._consumers[topic].stop()
                del cls._consumers[topic]
        else:
            # Close all consumers (for graceful shutdown)
            for topic_name, consumer in cls._consumers.items():
                await consumer.stop()
            cls._consumers.clear()

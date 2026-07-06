import os
import asyncio
from aiokafka import AIOKafkaConsumer
from aiokafka.errors import KafkaConnectionError
from env_reader import env


# KAFKA_HOST = os.getenv("KAFKA_HOST", "kafka")
# KAFKA_PORT = os.getenv("KAFKA_PORT", "9092")
# BOOTSTRAP = f"{KAFKA_HOST}:{KAFKA_PORT}"


# LOCATION_TOPIC = os.getenv("LOCATION_TOPIC", "location-updates")
KAFKA_HOST = env.KAFKA_HOST
KAFKA_PORT = env.KAFKA_PORT
BOOTSTRAP = f"{KAFKA_HOST}:{KAFKA_PORT}"
LOCATION_TOPIC = env.LOCATION_TOPIC if hasattr(env, 'LOCATION_TOPIC') else "location-updates"


class KafkaConsumerManager:
    _consumer = None

    @classmethod
    async def get_consumer(cls, topic: str = LOCATION_TOPIC,force_new_group=False):
        if cls._consumer is None:
            base_group = "isolated-location-service"
            group_id = f"{base_group}-group"

            if force_new_group:
                group_id = f"{base_group}-group-{int(asyncio.get_event_loop().time())}"
                print(f"⚠️ Using NEW consumer group_id → {group_id}")

            cls._consumer = AIOKafkaConsumer(
                topic,
                bootstrap_servers=f"{KAFKA_HOST}:{KAFKA_PORT}",
                enable_auto_commit=False,
                auto_offset_reset="earliest",
                group_id=group_id,
            )
            # Retry 10 times (20 seconds total)
            for attempt in range(1, 11):
                try:
                    print(f"🔄 Kafka Connect Attempt {attempt}/10 → {BOOTSTRAP}")
                    await cls._consumer.start()
                    await cls._consumer.seek_to_beginning()
                    print("🔥 Kafka consumer connected successfully!")
                    break
                except KafkaConnectionError as e:
                    print(f"❌ Kafka not ready ({e}), retrying in 2s...")
                    await asyncio.sleep(2)

            else:
                raise Exception("❌ Kafka failed to connect after 10 attempts.")
            # await cls._consumer.start()
        return cls._consumer

    @classmethod
    async def close(cls):
        if cls._consumer:
            await cls._consumer.stop()
            print("🔌 Kafka consumer closed.")
            cls._consumer = None

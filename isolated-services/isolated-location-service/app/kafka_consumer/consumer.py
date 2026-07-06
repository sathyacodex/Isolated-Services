import os
import asyncio
import json
import grpc
from uuid import UUID
from kafka_consumer.config import KafkaConsumerManager
from mixins import RedisMixin
from generated import location_pb2_grpc
from database import AsyncSessionLocal as async_session
from models import Location
from datetime import datetime
from geoalchemy2.shape import from_shape
from shapely.geometry import Point
from sqlalchemy.dialects.postgresql import insert
from env_reader import env


REDIS = RedisMixin()
KAFKA_TOPIC = env. LOCATION_TOPIC if hasattr(env, 'LOCATION_TOPIC') else "location-updates"
BATCH_UPDATE_INTERVAL = int(env.BATCH_UPDATE_INTERVAL)          # seconds
BATCH_UPDATE_SIZE = int(env.BATCH_UPDATE_SIZE)
GRPC_HOST = env.GRPC_HOST
GRPC_PORT = env.GRPC_PORT


async def wait_for_grpc():
    for attempt in range(1, 11):
        try:
            # channel = grpc.aio.insecure_channel("localhost:50055")
            channel = grpc.aio.insecure_channel(f"{GRPC_HOST}:{GRPC_PORT}")
            await channel.channel_ready()
            print(f"gRPC connected (attempt {attempt}/10)")
            return location_pb2_grpc.LocationServiceStub(channel)
        except Exception:
            print(f"gRPC not ready, retrying in 2s ({attempt}/10)")
            await asyncio.sleep(2)

    raise Exception(" gRPC server failed to become ready.")




async def flush_location_queue(
    redis_client,
    interval= BATCH_UPDATE_INTERVAL ,         # every 1 sec
    batch_size= BATCH_UPDATE_SIZE      # write 200 records at a time
):
    # redis_client = await REDIS.get_redis_client()

    while True:
        try:
            batch = []

            # Collect batch from Redis
            for _ in range(batch_size):
                item = await redis_client.lpop("location_queue")
                # print("lpop item:", item)
                if not item:
                    break

                data = json.loads(item)

                account_id = UUID(data["account_id"])
                from_id = UUID(data["from_id"]) if data.get("from_id") else None

                point_geom = from_shape(
                    Point(float(data["longitude"]), float(data["latitude"])),
                    srid=4326
                )

                row = {
                    "account_id": account_id,
                    "type": data["type"].upper(),
                    "coordinates": point_geom,
                    "status": data.get("status", "UNKNOWN"),
                    "offset": data.get("offset", 0),
                    "from_id": from_id,
                    "from_type": data.get("from_type"),
                    "created_at": datetime.utcfromtimestamp(data["timestamp"] / 1000)
                }

                batch.append(row)

            # Insert the batch
            if batch:
                async with async_session() as session:
                    stmt = insert(Location)
                    await session.execute(stmt, batch)
                    await session.commit()

                print(f"[DB Writer] Flushed {len(batch)} locations → DB")

        except Exception as e:
            print("DB flush error:", e)

        await asyncio.sleep(interval)


# -----------------------------
# Kafka consumer loop
# -----------------------------
async def consume_location_messages(redis_client):
    # redis_client = await REDIS.get_redis_client()

    # IMPORTANT: add auto_offset_reset="earliest" inside your KafkaConsumerManager
    consumer = await KafkaConsumerManager.get_consumer(KAFKA_TOPIC,force_new_group=True)

    stub = await wait_for_grpc()
    stream = stub.SyncLocation()

    print("🚀 Location consumer started...")

    try:
        async for msg in consumer:
            print("🔥 Received from Kafka:", msg.value)

            try:
                data = json.loads(msg.value.decode())
            except Exception as e:
                print("❌ Malformed Kafka message:", e)
                continue

            account_id = str(data.get("account_id"))
            typ = data.get("type", "UNKNOWN").upper()
            lat = float(data.get("latitude"))
            lng = float(data.get("longitude"))

            geo_key = f"loc:{typ}"
            stream_key = f"stream:loc:{typ}:{account_id}"

            # Redis GEOADD
            try:
                await redis_client.geoadd(geo_key, (lng, lat, account_id))
            except Exception as e:
                print("❌ GEOADD failed:", e)

            # Redis XADD event stream
            try:
                await redis_client.xadd(stream_key, {
                    "account_id": account_id,
                    "type": typ,
                    "lat": str(lat),
                    "lng": str(lng),
                    "status": data.get("status", "UNKNOWN"),
                    "offset": str(data.get("offset", 0)),
                    "from_id": str(data.get("from_id") or ""),
                    "from_type": str(data.get("from_type") or ""),
                    "timestamp": str(data.get("timestamp") or int(datetime.utcnow().timestamp() * 1000)),
                })
            except Exception as e:
                print("❌ XADD failed:", e)

            print("📌 Kafka → Redis write OK:", account_id, typ, lat, lng)

            # Save to DB in background
            # asyncio.create_task(save_location(data))
            # print("before Queue push → location_queue:", data["account_id"])
            await redis_client.rpush("location_queue", json.dumps(data))
            # print("🧪 Queue push → location_queue:", data["account_id"])
            await consumer.commit()

    finally:
        await KafkaConsumerManager.close()

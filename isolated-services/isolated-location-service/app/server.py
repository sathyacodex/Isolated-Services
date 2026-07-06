import asyncio
import grpc
from kafka_consumer.consumer import consume_location_messages, flush_location_queue
from generated import location_pb2_grpc
from services.location import LocationService
from env_reader import env
from mixins import RedisMixin

GRPC_HOST = env.GRPC_HOST
GRPC_PORT = env.GRPC_PORT


async def serve():
    print("🔥 serve() CALLED — gRPC server is starting",flush=True)
    server = grpc.aio.server()

    service = LocationService()
    await service.init()

    REDIS = RedisMixin()
    redis_client = await REDIS.get_redis_client()

    location_pb2_grpc.add_LocationServiceServicer_to_server(service, server)
    consumer_task = asyncio.create_task(
        consume_location_messages(redis_client),
        name="consume-location-messages",
    )
    flush_task = asyncio.create_task(
        flush_location_queue(redis_client),
        name="flush-location-queue",
        )


    server.add_insecure_port(f"[::]:{GRPC_PORT}")
    print(f"🚀 gRPC LocationService running on port {GRPC_PORT}",flush=True)

    # await server.start()
    # await server.wait_for_termination()
    try:
        await server.start()
        await server.wait_for_termination()

    finally:
        print("🛑 shutting down background tasks", flush=True)

        consumer_task.cancel()
        flush_task.cancel()

        await asyncio.gather(
            consumer_task,
            flush_task,
            return_exceptions=True,
        )

        await redis_client.close()

        print("✅ shutdown complete", flush=True)


if __name__ == "__main__":
    asyncio.run(serve())

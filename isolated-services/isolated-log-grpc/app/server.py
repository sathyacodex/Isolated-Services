import asyncio
import logging
import grpc
from watchfiles import run_process
from generated import hello_pb2, hello_pb2_grpc, log_service_pb2, log_service_pb2_grpc
from app.clickhouse_database.deps import log_manager
from app.kafka_consumer.consumer import consume_notifications
# from kafka_consumer.consumer import consume_chat_messages, flush_chat_queue
from services.log_service import LogService
# from services.room import RoomService
# from services.file import FileService
# from database import engine
# from models import alembic_metadata

# Create all tables in the database
# alembic_metadata.create_all(bind=engine)

# -------------------------------------
# Logger setup
# -------------------------------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
logger = logging.getLogger(__name__)


# -------------------------------------
# gRPC Service
# -------------------------------------
class HelloService(hello_pb2_grpc.HelloServiceServicer):
    def SayHello(self, request, context):
        message = f"Hello, {request.name}"
        return hello_pb2.HelloReply(message=message)


async def serve_grpc():
    server = grpc.aio.server()

    logger.info("⏳ Initializing ClickHouse...")
    await log_manager.init_clickhouse()
    logger.info("✅ ClickHouse initialized")

    hello_pb2_grpc.add_HelloServiceServicer_to_server(HelloService(), server)

    asyncio.create_task(consume_notifications())
    log_service_pb2_grpc.add_LogServiceServicer_to_server(LogService(), server)
    # chat_pb2_grpc.add_ChatServiceServicer_to_server(ChatService(), server)
    # file_pb2_grpc.add_FileServiceServicer_to_server(FileService(), server)

    # background tasks
    # bg_tasks = [
    #     asyncio.create_task(consume_chat_messages()),
    #     asyncio.create_task(flush_chat_queue())
    # ]

    server.add_insecure_port("[::]:50057")
    await server.start()
    logger.info("🚀 gRPC Server started on port 50057")

    try:
        await server.wait_for_termination()
    except KeyboardInterrupt:
        logger.info("Stopping gRPC server...")
        await server.stop(0)
        # for t in bg_tasks:
        #     t.cancel()


def start_grpc():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        loop.run_until_complete(serve_grpc())
    except KeyboardInterrupt:
        pass
    finally:
        loop.stop()
        loop.close()


# -------------------------------------
# Watch mode (auto reload)
# -------------------------------------
if __name__ == "__main__":
    run_process(
    ".",               # ✅ watch current directory
    target=start_grpc,
    args=(),
)
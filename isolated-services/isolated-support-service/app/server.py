import asyncio
import logging
import signal
import grpc
from watchfiles import run_process
from database import engine
from models import alembic_metadata
from generated import support_pb2_grpc
from services.support import SupportService
from base_logger import log_handler as logger


# Create all tables in the database
alembic_metadata.create_all(bind=engine)




async def serve_grpc():
    server = grpc.aio.server()
    support_pb2_grpc.add_SupportServiceServicer_to_server(SupportService(), server)

    server.add_insecure_port("[::]:50056")
    await server.start()
    logger.info("gRPC Server running on port 50056")

    # Graceful shutdown handling
    stop_event = asyncio.Event()

    def shutdown():
        logger.warning(" Shutdown signal received")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown)
        except NotImplementedError:
            pass  # Windows

    await stop_event.wait()
    await server.stop(grace=5)
    logger.info("Server stopped cleanly")


# -------------------------------------
# Entrypoint for watchfiles
# -------------------------------------
def start_grpc():
    asyncio.run(serve_grpc())


# -------------------------------------
# Watch mode (auto reload)
# -------------------------------------
if __name__ == "__main__":
    run_process(
        ".",
        target=start_grpc,
        args=(),
    )
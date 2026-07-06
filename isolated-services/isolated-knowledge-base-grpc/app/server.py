import asyncio
import logging
import signal
import grpc
from watchfiles import run_process
# create_indexes imported lazily inside ensure_indexes to avoid startup failures
from generated import knowledge_base_pb2_grpc
from services.knowledge_base import KBService
from base_logger import log_handler as logger


# create_indexes was moved into the async startup to avoid early connection failures

async def ensure_indexes(): 
    """Attempt to create indexes before serving requests."""
    try:
        from database import create_indexes
        create_indexes()
    except Exception as e:
        logger.warning(f"Failed to create indexes during startup: {e}")
        logger.info("Service will continue without indexes; MongoDB operations may be slower.")


async def serve_grpc():
    # ensure indexes before accepting traffic (but don't fail if MongoDB is down)
    # await ensure_indexes()

    server = grpc.aio.server()
    knowledge_base_pb2_grpc.add_KBServiceServicer_to_server(KBService(), server)

    server.add_insecure_port("[::]:50061")
    await server.start()
    
    asyncio.create_task(ensure_indexes())
    
    logger.info("gRPC Server running on port 50061")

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
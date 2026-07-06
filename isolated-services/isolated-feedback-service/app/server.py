import asyncio
import logging
import grpc
import sys
from watchfiles import run_process

from services.feedback import FeedbackService
from generated import feedback_pb2_grpc , feedback_pb2
from base_logger import log_handler
# from database import engine
# from app.models import alembic_metadata

# Create database tables
# alembic_metadata.create_all(bind=engine)

# logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
# logger = logging.getLogger(__name__)


async def serve_grpc():
    
    server = grpc.aio.server()

    feedback_pb2_grpc.add_FeedbackServiceServicer_to_server(
        FeedbackService(), server
    )

    server.add_insecure_port("[::]:50054")
    await server.start()

    log_handler.info("🚀 isolated-feedback-service gRPC Server started on port 50054")

    stop_event = asyncio.Event()

    # Signal handlers only work on Unix-like systems
    if sys.platform != 'win32':
        # When process reloader kills process → trigger shutdown
        loop = asyncio.get_running_loop()
        loop.add_signal_handler(
            2, lambda: stop_event.set()  # SIGINT
        )
        loop.add_signal_handler(
            15, lambda: stop_event.set() # SIGTERM
        )

    # Wait until reload/CTRL+C triggers stop
    await stop_event.wait()

    log_handler.info("🛑 isolated-feedback-service stopping gRPC server...")

    await server.stop(grace=3)
    log_handler.info("✔ isolated-feedback-service gRPC Server stopped ")

def start_grpc():
    """
    IMPORTANT: prevent asyncio.run() crash during process reload.
    """
    try:
        asyncio.run(serve_grpc())
    except RuntimeError:
        # This happens when watchfiles force-kills loop
        log_handler.exception("RuntimeError caught - likely due to process reload")
        pass
    except KeyboardInterrupt :
        log_handler.exception("KeyboardInterrupt caught - shutting down")
        pass
    except Exception as e:
        log_handler.exception("Unexpected error in gRPC server")


if __name__ == "__main__":
    run_process(
        ".",
        target=start_grpc,
    )
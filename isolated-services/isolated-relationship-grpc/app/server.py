import asyncio
import grpc
import logging
import signal
from concurrent import futures

from app.services.relationship import RelationshipServicer
# Import generated gRPC code
from app.generated import relationship_pb2_grpc

from app.database import db
from app.config import get_settings

# load environment settings once and reuse
settings = get_settings()

# configure logging based on settings
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger(__name__)

async def serve():
    """Start the gRPC server"""
    server = grpc.aio.server(
        futures.ThreadPoolExecutor(max_workers=settings.GRPC_MAX_WORKERS)
    )

    relationship_pb2_grpc.add_RelationshipServiceServicer_to_server(
        RelationshipServicer(), server
    )

    server.add_insecure_port(f"[::]:50062")

    # Initialize database connection
    await db.initialize()

    await server.start()
    logger.info(f"🚀 gRPC server started on port {settings.GRPC_PORT}")

    # Setup graceful shutdown
    stop_event = asyncio.Event()

    def _shutdown():
        logger.warning("⛔ Shutdown signal received, stopping server")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _shutdown)
        except NotImplementedError:
            # Windows compatibility
            pass

    # wait until signal triggers
    await stop_event.wait()
    # give grpc server a few seconds to finish
    await server.stop(grace=5)
    logger.info("✅ gRPC server stopped gracefully")

if __name__ == '__main__':
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt received, shutdown complete")

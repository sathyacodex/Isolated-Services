import asyncio
import logging
import signal
import grpc
from services.pdf_service import PdfConverterServicer
from generated import pdf_pb2_grpc
from kafka_consumer.consumer import PdfJobConsumer  # Worker consuming Kafka jobs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
logger = logging.getLogger(__name__)


async def serve_grpc(stop_event: asyncio.Event):
    server = grpc.aio.server()
    pdf_pb2_grpc.add_PdfConverterServicer_to_server(PdfConverterServicer(), server)
    server.add_insecure_port("[::]:50060")
    await server.start()
    logger.info("🚀 gRPC Server running on port 50060")
    await stop_event.wait()
    await server.stop(grace=5)


async def main():
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def shutdown_signal():
        logger.warning("🛑 Shutdown signal received")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown_signal)
        except NotImplementedError:
            pass

    # Start Kafka worker
    consumer = PdfJobConsumer()
    consumer_task = asyncio.create_task(consumer.start())

    # Start gRPC server
    grpc_task = asyncio.create_task(serve_grpc(stop_event))

    # Wait for stop signal
    await stop_event.wait()
    await consumer.stop()

    for task in (consumer_task, grpc_task):
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    logger.info("✅ All services stopped cleanly")


if __name__ == "__main__":
    asyncio.run(main())

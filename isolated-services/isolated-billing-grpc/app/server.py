import asyncio
import logging
import signal
import grpc
from watchfiles import run_process
from database import engine
from models import alembic_metadata
from generated import order_pb2_grpc, mapper_pb2_grpc, transaction_pb2_grpc, invoice_pb2_grpc, policy_pb2_grpc
from services.order import OrderService
from services.mapper import MapperService
from services.transaction import TransactionService
from services.invoice import InvoiceService
from services.policy import PolicyService

# Create all tables in the database
alembic_metadata.create_all(bind=engine)

# -------------------------------------
# Logger setup
# -------------------------------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
logger = logging.getLogger(__name__)



# -------------------------------------
# gRPC Server setup
# -------------------------------------
# async def serve_grpc():
#     server = grpc.aio.server()

#     account_pb2_grpc.add_AccountServiceServicer_to_server(AccountService(), server)
#     server.add_insecure_port("[::]:50053")
#     await server.start()
#     logger.info("🚀 gRPC Server started on port 50053")
#     await server.wait_for_termination()

async def serve_grpc():
    server = grpc.aio.server()
    order_pb2_grpc.add_OrderServiceServicer_to_server(OrderService(), server)
    mapper_pb2_grpc.add_MapperServiceServicer_to_server(MapperService(), server)
    transaction_pb2_grpc.add_TransactionServiceServicer_to_server(TransactionService(), server)
    invoice_pb2_grpc.add_InvoiceServiceServicer_to_server(InvoiceService(), server)
    policy_pb2_grpc.add_PolicyServiceServicer_to_server(PolicyService(), server)
    
    server.add_insecure_port("[::]:50055")
    await server.start()
    logger.info("🚀 gRPC Server running on port 50055")

    # Graceful shutdown handling
    stop_event = asyncio.Event()

    def shutdown():
        logger.warning("⛔ Shutdown signal received")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown)
        except NotImplementedError:
            pass  # Windows

    await stop_event.wait()
    await server.stop(grace=5)
    logger.info("✅ Server stopped cleanly")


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
    ".",               # ✅ watch current directory
    target=start_grpc,
    args=(),
)

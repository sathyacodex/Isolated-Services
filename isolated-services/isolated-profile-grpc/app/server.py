import asyncio
import logging
import signal
import grpc
from watchfiles import run_process
from database import engine
from models import alembic_metadata
from generated import account_pb2_grpc, address_pb2_grpc, mapper_pb2_grpc, role_pb2_grpc, kyc_pb2_grpc, resource_pb2_grpc, calendar_pb2_grpc, device_pb2_grpc,health_pb2_grpc,vehicle_pb2_grpc
from services.account import AccountService
from services.address import AddressService
from services.mapper import MapperService
from services.role import RoleService
from services.kyc import KycService
from services.resource import ResourceService
from services.calendar import CalendarService
from services.device import DeviceService
from services.health import HealthService
from services.vehicle import VehicleService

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
    account_pb2_grpc.add_AccountServiceServicer_to_server(AccountService(), server)
    address_pb2_grpc.add_AddressServiceServicer_to_server(AddressService(), server)
    mapper_pb2_grpc.add_MapperServiceServicer_to_server(MapperService(), server)
    role_pb2_grpc.add_RoleServiceServicer_to_server(RoleService(), server)
    kyc_pb2_grpc.add_KycServiceServicer_to_server(KycService(), server)
    resource_pb2_grpc.add_ResourceServiceServicer_to_server(ResourceService(), server)
    calendar_pb2_grpc.add_CalendarServiceServicer_to_server(CalendarService(), server)
    device_pb2_grpc.add_DeviceServiceServicer_to_server(DeviceService(), server)
    health_pb2_grpc.add_HealthServiceServicer_to_server(HealthService(), server)
    vehicle_pb2_grpc.add_VehicleServiceServicer_to_server(VehicleService(), server)

    server.add_insecure_port("[::]:50053")
    await server.start()
    logger.info("🚀 gRPC Server running on port 50053")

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
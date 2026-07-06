import asyncio
import logging
import grpc
from watchfiles import run_process
from generated import category_pb2_grpc, misc_pb2_grpc, unit_pb2_grpc,discount_pb2_grpc, discount_rule_pb2_grpc,cart_pb2_grpc, item_pb2_grpc, mapper_pb2_grpc,custom_attribute_pb2_grpc, modifier_pb2_grpc, modifier_options_pb2_grpc, variant_pb2_grpc, variant_options_pb2_grpc, product_type_pb2_grpc
from generated import brand_pb2_grpc
from kafka_consumer.consumer import consume_cart
from kafka_consumer.config import KafkaConsumerManager
from services.category import CategoryService
from services.misc import MiscService
from services.unit import UnitService
from services.discount import DiscountService
from services.discount_rule import DiscountRuleService
from services.cart import CartService
from services.item import ItemService
from services.mapper import MapperService
from services.custom_attribute import CustomAttributeService
from services.modifier import ModifierService
from services.modifier_options import ModifieroptionsService
from services.variant import VariantService
from services.variant_options import VariantoptionsService
from services.product_type import ProductTypeService
from services.brand import BrandService

logging.basicConfig(
    level=logging.INFO,  # Set to INFO to reduce verbose logs
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    force=True  # Force reconfiguration
)

# Suppress verbose DEBUG logs from aiokafka and watchfiles
logging.getLogger("aiokafka").setLevel(logging.WARNING)
logging.getLogger("watchfiles").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)

async def serve_grpc():
    grpc_server = grpc.aio.server()

    # Register services
    category_pb2_grpc.add_CategoryServiceServicer_to_server(CategoryService(), grpc_server)
    misc_pb2_grpc.add_MiscServiceServicer_to_server(MiscService(), grpc_server)
    unit_pb2_grpc.add_UnitServiceServicer_to_server(UnitService(), grpc_server)
    discount_pb2_grpc.add_DiscountServiceServicer_to_server(DiscountService(), grpc_server)
    discount_rule_pb2_grpc.add_DiscountRuleServiceServicer_to_server(DiscountRuleService(), grpc_server)
    cart_pb2_grpc.add_CartServiceServicer_to_server(CartService(), grpc_server)
    item_pb2_grpc.add_ItemServiceServicer_to_server(ItemService(),grpc_server)
    mapper_pb2_grpc.add_MapperServiceServicer_to_server(MapperService(),grpc_server)
    custom_attribute_pb2_grpc.add_CustomAttributeServiceServicer_to_server(CustomAttributeService(), grpc_server)
    modifier_pb2_grpc.add_ModifierServiceServicer_to_server(ModifierService(), grpc_server)
    modifier_options_pb2_grpc.add_ModifieroptionsServiceServicer_to_server(ModifieroptionsService(), grpc_server)
    variant_pb2_grpc.add_VariantServiceServicer_to_server(VariantService(), grpc_server)
    variant_options_pb2_grpc.add_VariantoptionsServiceServicer_to_server(VariantoptionsService(), grpc_server)
    brand_pb2_grpc.add_BrandServiceServicer_to_server(BrandService(), grpc_server)
    product_type_pb2_grpc.add_ProductTypeServiceServicer_to_server(ProductTypeService(), grpc_server)
    

    # Start consumer task
    cart_consumer_task = asyncio.create_task(consume_cart())
    
    # Bind server port
    grpc_server.add_insecure_port('[::]:50052')
    await grpc_server.start()
    logger.info("Inventory gRPC Server started on port 50052")

    # Wait until termination, handle graceful shutdown
    try:
        await grpc_server.wait_for_termination()
    except asyncio.CancelledError:
        logger.info("Shutting down gRPC server...")
    finally:
        # Graceful shutdown sequence - always runs, even on exceptions
        logger.info("Starting graceful shutdown...")
        
        # Cancel consumer task
        cart_consumer_task.cancel()
        
        # Wait for task to finish (with timeout)
        try:
            await asyncio.wait_for(
                asyncio.gather(cart_consumer_task, return_exceptions=True),
                timeout=5.0
            )
        except asyncio.TimeoutError:
            logger.warning("Consumer task did not finish within timeout")
        
        # Close all Kafka consumers
        try:
            await KafkaConsumerManager.close()  # Close all consumers
            logger.info("✅ All Kafka consumers closed")
        except Exception as e:
            logger.error(f"Error closing Kafka consumers: {e}")
        
        # Stop gRPC server
        await grpc_server.stop(grace=5)
        logger.info("✅ gRPC Server stopped cleanly")

# -----------------------------
# Start gRPC server (spawn-safe)
# -----------------------------
def start_grpc():
    loop = asyncio.new_event_loop()          # Create a new event loop
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(serve_grpc())
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt received. Shutting down...")
        tasks = asyncio.all_tasks(loop)
        for task in tasks:
            task.cancel()
        loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
    finally:
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.close()
        logger.info("Event loop closed")

# -----------------------------
# Entrypoint with watchfiles hot-reload
# -----------------------------
if __name__ == "__main__":
    run_process(
        ".",                # watch current directory
        target=start_grpc,
        args=(),
    )
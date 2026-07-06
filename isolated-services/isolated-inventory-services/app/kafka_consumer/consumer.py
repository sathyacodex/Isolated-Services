import json
import logging
from datetime import datetime
from kafka_consumer.config import KafkaConsumerManager
from mixins import RedisMixin

logger = logging.getLogger(__name__)
redis_obj = RedisMixin()


async def consume_cart():
    logger.info("Cart Kafka consumer task starting...")
    redis_client = await redis_obj.get_redis_client()

    consumer = await KafkaConsumerManager.get_consumer(
        "cart",
        group_id="cart-consumer-group"
    )

    try:
        async for msg in consumer:
            try:
                data = json.loads(msg.value.decode())
            except Exception:
                logger.error("Invalid JSON format, skipping message")
                continue

            account_id = data.get("account_id")
            service_type = data.get("service_type", "cart")
            line_id = data.get("id")   # ⭐ UNIQUE CART LINE ID

            action = (data.get("action") or data.get("event") or "create").lower()

            # =========================================================
            # SELECT ALL (no item_id required)
            # =========================================================
            if action == "selected_all":
                if not account_id:
                    logger.warning("select_all: missing account_id")
                    continue

                selected = data.get("selected", True)
                cart_key = f"cart:{account_id}:{service_type}"
                raw_items = await redis_client.hgetall(cart_key)

                updated_at = data.get("updated_at") or datetime.utcnow().isoformat()

                for fkey, raw_json in raw_items.items():
                    try:
                        if isinstance(raw_json, bytes):
                            raw_json = raw_json.decode("utf-8")

                        item = json.loads(raw_json)
                        item["selected"] = selected
                        item["updated_at"] = updated_at

                        await redis_client.hset(cart_key, fkey, json.dumps(item))

                    except Exception as e:
                        logger.warning(f"select_all: skip item {fkey}: {e}")

                await consumer.commit()
                logger.info(f"✅ Select all {selected} applied to {cart_key}")
                continue

            # =========================================================
            # VALIDATION
            # =========================================================
            if not account_id or not line_id:
                logger.warning("Missing account_id / item_id / line_id")
                continue

            cart_key = f"cart:{account_id}:{service_type}"
            field_key = line_id

            # =========================================================
            # DELETE
            # =========================================================
            if action == "delete":
                await redis_client.hdel(cart_key, field_key)
                await consumer.commit()

                logger.info(f"🗑️ Deleted {field_key} from {cart_key}")
                continue


            # =========================================================
            # CREATE / UPDATE (UPSERT)
            # =========================================================
            stored_value = json.dumps({
                "id": line_id,
                "account_id": account_id,
                "item_id": data.get("item_id"),
                "variant_id": data.get("variant_id"),
                "modifier_ids": data.get("modifier_ids", []),
                "unit_id": data.get("unit_id"),
                "quantity": data.get("quantity"),
                "unit_price": data.get("unit_price"),
                "line_total": data.get("line_total"),
                "selected": data.get("selected", True),
                "service_type": service_type,
                "created_at": data.get("created_at"),
                "updated_at": data.get("updated_at"),
            })

            await redis_client.hset(cart_key, field_key, stored_value)
            await consumer.commit()

            logger.info(f"✅ Updated {cart_key} -> {field_key}")

    except Exception as e:
        logger.exception(f"Cart Kafka consumer error: {e}")










# import json
# import logging
# from datetime import datetime
# from kafka_consumer.config import KafkaConsumerManager
# from mixins import RedisMixin

# logger = logging.getLogger(__name__)
# redis_obj = RedisMixin()


# async def consume_cart():
#     logger.info("Cart Kafka consumer task starting...")
#     redis_client = await redis_obj.get_redis_client()

#     consumer = await KafkaConsumerManager.get_consumer(
#         "cart",
#         group_id="cart-consumer-group"
#     )

#     try:
#         async for msg in consumer:
#             try:
#                 data = json.loads(msg.value.decode())
#             except Exception:
#                 logger.error("Invalid JSON format, skipping message")
#                 continue

#             account_id = data.get("account_id")
#             item_id = data.get("item_id")
#             service_type = data.get("service_type", "cart")
#             variant_id = data.get("variant_id") or "NA"

#             action = (data.get("action") or data.get("event") or "create").lower()

#             # -----------------------------
#             # SELECT ALL (no item_id required)
#             # -----------------------------
#             if action == "selected_all":
#                 if not account_id:
#                     logger.warning("select_all: missing account_id")
#                     continue
#                 selected = data.get("selected", True)
#                 cart_key = f"cart:{account_id}:{service_type}"
#                 raw_items = await redis_client.hgetall(cart_key)
#                 updated_at = data.get("updated_at") or datetime.utcnow().isoformat()
#                 for fkey, raw_json in raw_items.items():
#                     try:
#                         if isinstance(raw_json, bytes):
#                             raw_json = raw_json.decode("utf-8")
#                         item = json.loads(raw_json)
#                         item["selected"] = selected
#                         item["updated_at"] = updated_at
#                         await redis_client.hset(cart_key, fkey, json.dumps(item))
#                     except Exception as e:
#                         logger.warning(f"select_all: skip item {fkey}: {e}")
#                 await consumer.commit()
#                 logger.info(f"✅ Select all {selected} applied to {cart_key}")
#                 continue

#             if not account_id or not item_id:
#                 logger.warning("Missing account_id or item_id")
#                 continue

#             cart_key = f"cart:{account_id}:{service_type}"
#             field_key = f"{item_id}:{variant_id}"

#             # -----------------------------
#             # DELETE
#             # -----------------------------
#             if action == "delete":
#                 await redis_client.hdel(cart_key, field_key)
#                 await consumer.commit()
#                 logger.info(f"🗑️ Deleted {field_key} from {cart_key}")
#                 continue

#             # -----------------------------
#             # CREATE / UPDATE
#             # -----------------------------
#             stored_value = json.dumps({
#                 "id": data.get("id"),
#                 "account_id": account_id,
#                 "item_id": item_id,
#                 "variant_id": data.get("variant_id"),
#                 "modifier_ids": data.get("modifier_ids", []),
#                 "unit_id": data.get("unit_id"),
#                 "quantity": data.get("quantity"),
#                 "unit_price": data.get("unit_price"),
#                 "line_total": data.get("line_total"),
#                 "selected": data.get("selected", True),
#                 "service_type": service_type,
#                 "created_at": data.get("created_at"),
#                 "updated_at": data.get("updated_at"),
#             })

#             await redis_client.hset(cart_key, field_key, stored_value)
#             await consumer.commit()

#             logger.info(f"✅ Updated {cart_key} -> {field_key}")

#     except Exception as e:
#         logger.exception(f"Cart Kafka consumer error: {e}")

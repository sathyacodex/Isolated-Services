import uuid
import logging
import json
from generated import cart_pb2, cart_pb2_grpc
from app.kafka_producer.producer import cart_producer
from mixins import RedisMixin
from datetime import datetime
from helper import (
    item_exists,
    modifiers_valid_for_item,
    # variant_belongs_to_item,
    variant_option_belongs_to_item,
    get_available_stock,
    calculate_price,
    calculate_checkout_discount,
    calculate_checkout_tax,
)
from utils import fetch_unit_object, fetch_modifier_objects, fetch_variant_object, fetch_item_object
from google.protobuf.struct_pb2 import Struct
from google.protobuf.wrappers_pb2 import BoolValue
from google.protobuf.json_format import MessageToDict

logger = logging.getLogger(__name__)


def struct_to_dict(struct_obj):
    """Convert protobuf Struct to dict safely."""
    if struct_obj and struct_obj.ListFields():
        return MessageToDict(struct_obj)
    return {}    


class CartService(cart_pb2_grpc.CartServiceServicer, RedisMixin):

    async def Create(self, request, context):
        try:
            # -----------------------------
            # 1. Validate required fields
            # -----------------------------
            for name, value in {
                "account_id": request.account_id,
                "item_id": request.item_id,
                "unit_id": request.unit_id,
            }.items():
                if not value:
                    return self._error(f"{name} is required")
                self._validate_uuid(name, value)

            variant_id = request.variant_id or None
            if variant_id:
                self._validate_uuid("variant_id", variant_id)

            # -----------------------------
            # 2. Validate modifiers
            # -----------------------------
            modifier_ids = []
            for mid in request.modifier_ids:
                self._validate_uuid("modifier_id", mid)
                modifier_ids.append(mid)

            # -----------------------------
            # 3. Quantity
            # -----------------------------
            quantity = request.quantity.value if request.HasField("quantity") else 0
            if quantity <= 0:
                return self._error("quantity must be greater than 0")

            # -----------------------------
            # 4. Flags and service type
            # -----------------------------
            selected = request.selected.value if request.HasField("selected") else True
            service_type = request.service_type or "cart"
            if service_type not in ("cart", "wishlist"):
                return self._error("service_type must be cart or wishlist")

            # -----------------------------
            # 5. Domain validation
            # -----------------------------
            if not await item_exists(request.item_id):
                return self._error("Item not found")

            if variant_id and not await variant_option_belongs_to_item(
                request.item_id, variant_id
            ):
                return self._error("Variant option does not belong to item")

            if modifier_ids and not await modifiers_valid_for_item(
                request.item_id, modifier_ids
            ):
                return self._error("Invalid modifiers for item")

            # -----------------------------
            # 6. Stock check
            # -----------------------------
            stock = await get_available_stock(request.item_id, variant_id)
            if quantity > stock:
                return self._error("Insufficient stock")

            # -----------------------------
            # 7. Price snapshot
            # -----------------------------
            # pricing = await calculate_price(
            #     item_id=request.item_id,
            #     variant_id=variant_id,
            #     modifier_ids=modifier_ids,
            # )

            # unit_price = pricing["unit_price"]
            # modifiers_total = sum(pricing.get("modifier_prices", [])) * quantity
            # line_total = (unit_price * quantity) + modifiers_total

            # -----------------------------
            # 8. Redis key
            # -----------------------------
            cart_key = self._cart_key(request.account_id, service_type)
            redis = await self.get_redis_client()

            # -----------------------------
            # 9. Check existing cart line (merge if no modifiers)
            # -----------------------------
            existing_lines = await redis.hgetall(cart_key)
            found_line_id = None
            existing_quantity = 0
            existing_created_at = None

            if not modifier_ids:
                for line_id, raw_json in existing_lines.items():
                    if isinstance(raw_json, bytes):
                        raw_json = raw_json.decode("utf-8")
                    item = json.loads(raw_json)
                    if (
                        item["item_id"] == request.item_id and
                        item.get("variant_id") == (variant_id or "") and
                        item.get("unit_id") == request.unit_id
                    ):
                        found_line_id = item["id"]
                        existing_quantity = item["quantity"]
                        existing_created_at = item["created_at"]
                        break

            # -----------------------------
            # 10. Produce Kafka Event
            # -----------------------------
            if found_line_id:
                # Merge quantity with existing line
                quantity += existing_quantity
                event = {
                    "event": "update",
                    "id": found_line_id,
                    "account_id": request.account_id,
                    "item_id": request.item_id,
                    "variant_id": variant_id,
                    "modifier_ids": modifier_ids,
                    "unit_id": request.unit_id,
                    "quantity": quantity,
                    # "unit_price": unit_price,
                    # "line_total": (unit_price * quantity),
                    "selected": selected,
                    "service_type": service_type,
                    "created_at": existing_created_at,
                    "updated_at": datetime.utcnow().isoformat(),
                }
            else:
                # Create new cart line
                event = {
                    "event": "create",
                    "id": str(uuid.uuid4()),
                    "account_id": request.account_id,
                    "item_id": request.item_id,
                    "variant_id": variant_id,
                    "modifier_ids": modifier_ids,
                    "unit_id": request.unit_id,
                    "quantity": quantity,
                    # "unit_price": unit_price,
                    # "line_total": line_total,
                    "selected": selected,
                    "service_type": service_type,
                    "created_at": datetime.utcnow().isoformat(),
                    "updated_at": datetime.utcnow().isoformat(),
                }

            await cart_producer(event)

            return cart_pb2.CartMessageResponse(
                status="success",
                message="Cart item added successfully",
            )

        except ValueError as e:
            return self._error(str(e))
        except Exception:
            logger.exception("Cart create failed")
            return self._error("Internal server error")

    # -----------------------------
    # Helpers
    # -----------------------------
    def _validate_uuid(self, name: str, value: str):
        try:
            uuid.UUID(value)
        except Exception:
            raise ValueError(f"Invalid UUID for {name}")

    def _cart_key(self, account_id, service_type):
        return f"cart:{account_id}:{service_type}"


    def _error(self, msg):
        return cart_pb2.CartMessageResponse(status="error", message=msg)


    async def Update(self, request, context):
        try:
            # -------------------------------------------------
            # 0. SELECT ALL (cart-level update)
            # -------------------------------------------------
            if request.HasField("selected_all"):

                logger.info("Processing SELECTED  ALL update")
                if not request.account_id:
                    return self._error("account_id is required")

                self._validate_uuid("account_id", request.account_id)

                service_type = request.service_type or "cart"
                if service_type not in ("cart", "wishlist"):
                    return self._error("Invalid service_type")

                event = {
                    "action": "selected_all",
                    "account_id": request.account_id,
                    "selected": bool(request.selected_all.value),
                    "service_type": service_type,
                    "updated_at": datetime.utcnow().isoformat(),
                }

                await cart_producer(event)

                return cart_pb2.CartMessageResponse(
                    status="success",
                    message="Cart updated successfully",
                )

            # -------------------------------------------------
            # 1. Required identifiers (LINE-LEVEL update)
            # -------------------------------------------------
            if not request.account_id or not request.id:
                return self._error("account_id and cart line id are required")

            self._validate_uuid("account_id", request.account_id)

            service_type = request.service_type or "cart"
            if service_type not in ("cart", "wishlist"):
                return self._error("Invalid service_type")

            # -------------------------------------------------
            # 2. Fetch existing cart line
            # -------------------------------------------------
            redis = await self.get_redis_client()

            cart_key = self._cart_key(request.account_id, service_type)
            field_key = request.id   # ⭐ NEW: use line ID

            existing_json = await redis.hget(cart_key, field_key)

            if not existing_json:
                return self._error("Cart item not found")

            if isinstance(existing_json, bytes):
                existing_json = existing_json.decode("utf-8")

            existing = json.loads(existing_json)

            item_id = existing["item_id"]
            variant_id = existing.get("variant_id")

            # -------------------------------------------------
            # 3. Detect changes (partial update)
            # -------------------------------------------------
            quantity_changed = request.HasField("quantity")
            selected_changed = request.HasField("selected")

            # modifiers_changed = bool(request.modifier_ids)
            unit_changed = bool(request.unit_id)

            quantity = (
                request.quantity.value if quantity_changed else existing["quantity"]
            )

            # modifier_ids = (
            #     list(request.modifier_ids)
            #     if modifiers_changed
            #     else existing.get("modifier_ids", [])
            # )

            if len(request.modifier_ids) > 0:
                # Replace with new modifiers
                modifier_ids = list(request.modifier_ids)

            elif request.modifier_ids == [] and "modifier_ids" in existing:
                # Explicit empty list → remove all
                modifier_ids = []

            else:
                # Not provided → keep existing
                modifier_ids = existing.get("modifier_ids", [])


            selected = (
                request.selected.value if selected_changed else existing["selected"]
            )

            unit_id = request.unit_id if unit_changed else existing.get("unit_id")

            # -------------------------------------------------
            # 4. Validate quantity
            # -------------------------------------------------
            if quantity_changed:
                if quantity <= 0:
                    return self._error("Quantity must be greater than 0")

                stock = await get_available_stock(item_id, variant_id)
                if quantity > stock:
                    return self._error("Insufficient stock")

            # -------------------------------------------------
            # 5. Pricing Logic
            # -------------------------------------------------
            # if modifiers_changed or unit_changed:
            #     pricing = await calculate_price(
            #         item_id=item_id,
            #         variant_id=variant_id,
            #         modifier_ids=modifier_ids,
            #     )
            #     unit_price = pricing["unit_price"]
            #     modifier_prices = pricing.get("modifier_prices", [])
            # else:
            #     unit_price = existing["unit_price"]
            #     modifier_prices = existing.get("modifier_prices", [])

            # modifiers_total = sum(modifier_prices) * quantity
            # line_total = (unit_price * quantity) + modifiers_total

            updated_at = datetime.utcnow().isoformat()

            # -------------------------------------------------
            # 6. Produce Kafka Event (source of truth)
            # -------------------------------------------------
            event = {
                "event": "update",
                "id": request.id,   # ⭐ LINE ID
                "account_id": request.account_id,
                "item_id": item_id,
                "variant_id": variant_id,
                "modifier_ids": modifier_ids,
                "unit_id": unit_id,
                "quantity": quantity,
                # "unit_price": unit_price,
                # "line_total": line_total,
                "selected": selected,
                "service_type": service_type,
                "created_at": existing["created_at"],
                "updated_at": updated_at,
            }

            await cart_producer(event)

            return cart_pb2.CartMessageResponse(
                status="success",
                message="Cart item updated successfully",
            )

        except ValueError as e:
            return self._error(str(e))
        except Exception:
            logger.exception("Cart update failed")
            return self._error("Internal server error")



    async def Read(self, request, context):
        try:
            # -------------------------------------------------
            # 1. Required identifiers (LINE-LEVEL read)
            # -------------------------------------------------
            if not request.account_id or not request.id:
                return cart_pb2.CartReadResponse(
                    status="error",
                    message="account_id and cart line id are required",
                )

            self._validate_uuid("account_id", request.account_id)

            service_type = request.service_type or "cart"

            # -------------------------------------------------
            # 2. Fetch from Redis using line ID
            # -------------------------------------------------
            cart_key = self._cart_key(request.account_id, service_type)
            field_key = request.id   # ⭐ NEW DESIGN

            redis = await self.get_redis_client()
            data = await redis.hget(cart_key, field_key)

            if not data:
                return cart_pb2.CartReadResponse(
                    status="error",
                    message="Cart item not found",
                )

            if isinstance(data, bytes):
                data = data.decode("utf-8")

            item = json.loads(data)

            # -------------------------------------------------
            # 3. Build BaseCart response
            # -------------------------------------------------
            base_cart = cart_pb2.BaseCart(
                id=item["id"],
                account_id=item["account_id"],
                item_id=item["item_id"],
                variant_id=item.get("variant_id", ""),
                modifier_ids=item.get("modifier_ids", []),
                unit_id=item.get("unit_id", ""),
                quantity=item["quantity"],
                created_at=item["created_at"],
                updated_at=item["updated_at"],
                selected=BoolValue(value=item.get("selected", True)),
                # line_total=item.get("line_total", 0.0),
                service_type=item.get("service_type", "cart"),
            )

            # -------------------------------------------------
            # 4. Optional enrichments
            # -------------------------------------------------
            unit = await fetch_unit_object(item.get("unit_id"))
            if unit:
                base_cart.unit.CopyFrom(unit)

            modifiers = await fetch_modifier_objects(item.get("modifier_ids", []))
            if modifiers:
                base_cart.modifiers.extend(modifiers)

            # -------------------------------------------------
            # 5. Success response
            # -------------------------------------------------
            return cart_pb2.CartReadResponse(
                status="success",
                message="Cart item fetched",
                data=base_cart,
            )

        except Exception:
            logger.exception("Read cart failed")
            return cart_pb2.CartReadResponse(
                status="error",
                message="Internal server error",
            )



    async def Delete(self, request, context):
        try:
            if not request.account_id or not request.id:
                return cart_pb2.CartMessageResponse(
                    status="error",
                    message="account_id and cart line id are required",
                )

            self._validate_uuid("account_id", request.account_id)
            self._validate_uuid("id", request.id)  # ✅ Validate the line ID too

            service_type = request.service_type or "cart"

            event = {
                "action": "delete",
                "account_id": request.account_id,
                "id": request.id,
                "service_type": service_type,
            }

            await cart_producer(event)

            return cart_pb2.CartMessageResponse(
                status="success",
                message="Cart item delete requested",
            )

        except Exception:
            logger.exception("Delete cart failed")
            return cart_pb2.CartMessageResponse(
                status="error",
                message="Internal server error",
            )



    async def ListCart(self, request, context):
        """List cart items for an account with filters and pagination."""
        try:
            account_id = request.account_id
            if not account_id:
                return cart_pb2.CartListResponse(
                    status="error",
                    message="account_id is required",
                    total=0,
                    page=1,
                    page_size=20,
                    total_pages=0,
                )

            try:
                uuid.UUID(account_id)
            except Exception:
                return cart_pb2.CartListResponse(
                    status="error",
                    message="Invalid account_id UUID",
                    total=0,
                    page=1,
                    page_size=20,
                    total_pages=0,
                )

            page = request.page if request.page > 0 else 1
            page_size = request.page_size if request.page_size > 0 else 20
            offset = (page - 1) * page_size

            redis = await self.get_redis_client()
            service_type = request.service_type or "cart"
            cart_key = self._cart_key(account_id, service_type)

            raw_items = await redis.hgetall(cart_key)
            items = []

            # Extract filters
            search_fields = {}
            search_meta = {}
            if getattr(request, "search_key", None) and request.search_key:
                search_fields = dict(getattr(request.search_key, "fields", {}))
                search_meta = struct_to_dict(
                    getattr(request.search_key, "metadatas", Struct())
                )

            filter_fields = {}
            filter_meta = {}
            if getattr(request, "filter", None) and request.filter:
                filter_fields = dict(getattr(request.filter, "fields", {}))
                filter_meta = struct_to_dict(
                    getattr(request.filter, "metadatas", Struct())
                )

            for _, raw_json in raw_items.items():
                try:
                    if isinstance(raw_json, bytes):
                        raw_json = raw_json.decode("utf-8")

                    data = json.loads(raw_json)
                    data_meta = data.get("metadatas", {})

                    # ---------- FILTER.fields ----------
                    if filter_fields:
                        match = True
                        for key, value in filter_fields.items():

                            if key == "modifier_ids":
                                if str(value) not in [str(mid) for mid in data.get(key, [])]:
                                    match = False
                                    break

                            elif key == "selected":
                                if bool(data.get(key, True)) != (str(value).lower() == "true"):
                                    match = False
                                    break

                            elif key == "account_id":
                                continue

                            else:
                                if str(data.get(key, "")) != str(value):
                                    match = False
                                    break

                        if not match:
                            continue

                    # ---------- FILTER.metadatas ----------
                    if filter_meta:
                        if not all(str(data_meta.get(k, "")) == str(v) for k, v in filter_meta.items()):
                            continue

                    # ---------- SEARCH.fields ----------
                    if search_fields:
                        if not all(
                            str(v).lower() in str(data.get(k, "")).lower()
                            for k, v in search_fields.items()
                        ):
                            continue

                    # ---------- SEARCH.metadatas ----------
                    if search_meta:
                        if not all(
                            str(v).lower() in str(data_meta.get(k, "")).lower()
                            for k, v in search_meta.items()
                        ):
                            continue

                    base_cart = cart_pb2.BaseCart(
                        id=data.get("id", ""),
                        account_id=account_id,
                        item_id=data.get("item_id", ""),
                        variant_id=data.get("variant_id", ""),
                        modifier_ids=data.get("modifier_ids", []),
                        unit_id=data.get("unit_id", ""),
                        quantity=max(1, int(data.get("quantity", 1))),
                        created_at=data.get("created_at", ""),
                        updated_at=data.get("updated_at", ""),
                        selected=BoolValue(value=bool(data.get("selected", True))),
                        # line_total=float(data.get("line_total", 0.0)),
                        service_type=data.get("service_type", "cart"),
                    )

                    # Metadata
                    if data_meta:
                        for k, v in data_meta.items():
                            base_cart.metadatas[k] = "" if v is None else str(v)

                    # Optional enrichment
                    try:
                        unit = await fetch_unit_object(base_cart.unit_id)
                        if unit:
                            base_cart.unit.CopyFrom(unit)

                        modifiers = await fetch_modifier_objects(base_cart.modifier_ids)
                        if modifiers:
                            base_cart.modifiers.extend(modifiers)

                        if base_cart.variant_id and base_cart.variant_id != "NA":
                            variant = await fetch_variant_object(base_cart.variant_id)
                            if variant:
                                base_cart.variant.CopyFrom(variant)

                        item = await fetch_item_object(base_cart.item_id)
                        if item:
                            base_cart.item.CopyFrom(item)

                    except Exception:
                        logger.warning("Enrichment failed", exc_info=True)

                    items.append(base_cart)

                except Exception as e:
                    logger.warning(f"Skipping corrupt cart item: {e}", exc_info=True)

            # ⭐ CRITICAL — sort newest first
            items.sort(key=lambda x: x.created_at, reverse=True)

            total = len(items)
            paginated_items = items[offset: offset + page_size]
            total_pages = (total + page_size - 1) // page_size

            return cart_pb2.CartListResponse(
                status="success",
                message="Cart list fetched successfully",
                items=paginated_items,
                total=total,
                page=page,
                page_size=page_size,
                total_pages=total_pages,
            )

        except Exception as e:
            logger.exception("ListCart failed")
            return cart_pb2.CartListResponse(
                status="error",
                message="Internal server error",
                total=0,
                page=1,
                page_size=20,
                total_pages=0,
            )


    async def Checkout(self, request, context):
        try:
            # ----------------------------
            # Validate account_id
            # ----------------------------
            account_id = request.account_id
            if not account_id:
                return cart_pb2.CheckoutResponse(
                    status="error",
                    message="account_id is required",
                )

            try:
                uuid.UUID(account_id)
            except Exception:
                return cart_pb2.CheckoutResponse(
                    status="error",
                    message="Invalid account_id UUID",
                )

            service_type = request.service_type or "cart"
            redis = await self.get_redis_client()

            # ----------------------------
            # Fetch cart
            # ----------------------------
            cart_key = self._cart_key(account_id, service_type)
            raw_items = await redis.hgetall(cart_key)

            checkout_items = []
            items_subtotal = 0.0
            total_items_quantity = 0

            # ----------------------------
            # Price revalidation
            # ----------------------------
            for _, raw_json in raw_items.items():
                try:
                    if isinstance(raw_json, bytes):
                        raw_json = raw_json.decode("utf-8")

                    data = json.loads(raw_json)

                    if not data.get("selected", True):
                        continue

                    quantity = int(data.get("quantity", 0))
                    if quantity <= 0:
                        continue

                    item_id = data["item_id"]
                    variant_id = data.get("variant_id")
                    modifier_ids = list(data.get("modifier_ids") or [])  # always list, never None
                    unit_id = data["unit_id"]

                    pricing = await calculate_price(
                        item_id=item_id,
                        variant_id=variant_id,
                        modifier_ids=modifier_ids,
                    )

                    unit_price = pricing["unit_price"]
                    modifier_prices = pricing.get("modifier_prices") or []
                    modifiers_total = sum(modifier_prices) * quantity
                    line_total = (unit_price * quantity) + modifiers_total

                    items_subtotal += line_total

                    # modifier_count = len(modifier_ids) if modifier_ids else 0
                    # total_items_quantity += quantity + modifier_count
                    total_items_quantity += quantity

                    item = await fetch_item_object(item_id)

                    checkout_items.append(
                        cart_pb2.CheckoutItem(
                            id=data.get("id", ""),
                            name=item.name,
                            account_id=data.get("account_id", ""),
                            item_id=item_id,
                            variant_id=variant_id or "",
                            modifier_ids=modifier_ids,  # always a list (empty when no modifiers)
                            unit_id=unit_id,
                            quantity=quantity,
                            unit_price=round(unit_price, 2),
                            modifiers_total=round(modifiers_total, 2),  # 0.0 when no modifiers
                            line_total=round(line_total, 2),
                        )
                    )

                except Exception as e:
                    logger.warning(f"Skipping invalid cart item: {e}")

            if not checkout_items:
                return cart_pb2.CheckoutResponse(
                    status="success",
                    message="No items to checkout",
                    items=[],
                    items_subtotal=0.0,
                    total_discount=0.0,
                    payable_amount=0.0,
                    total_items_quantity=0,
                )

            # ----------------------------
            # ITEM-WISE DISCOUNTS
            # ----------------------------
            discount_result = await calculate_checkout_discount(
                account_id=account_id,
                checkout_items=checkout_items,
            )

            applied_discounts_list = discount_result["applied_discounts"]
            total_discount = discount_result.get("total_discount", 0.0)

            # ONLY EXCLUSIVE discounts reduce payable
            # exclusive_discount_total = sum(
            #     d["amount"]
            #     for d in applied_discounts_list
            #     if d["apply_type"] == "EXCLUSIVE"
            # )

            # ----------------------------
            # CALCULATE TAX FROM MISC ITEMS
            # ----------------------------
            tax_result = await calculate_checkout_tax(
                account_id=account_id,
                checkout_items=checkout_items,
                items_subtotal=items_subtotal,
            )

            tax_total = tax_result.get("total_tax", 0.0)
            applied_taxes_list = tax_result.get("applied_taxes", [])

            applied_discounts_pb = [
                cart_pb2.AppliedDiscount(
                    discount_id=d["discount_id"],
                    rule_id=d["rule_id"],
                    item_id=d.get("item_id", ""),
                    amount=round(d["amount"], 2),
                    apply_type=d["apply_type"],  # IMPORTANT
                )
                for d in applied_discounts_list
            ]

            applied_taxes_pb = [
                cart_pb2.AppliedTax(
                    misc_id=t["misc_id"],
                    item_id=t.get("item_id", ""),
                    name=t.get("name", ""),
                    value=round(t.get("value", 0.0), 2),
                    amount=round(t.get("amount", 0.0), 2),
                    apply_type=t.get("apply_type", ""),
                )
                for t in applied_taxes_list
            ]

            response_kwargs = {
                "status": "success",
                "message": "Checkout calculation completed",
                "items": checkout_items,
                "items_subtotal": round(items_subtotal, 2),
                "total_discount": round(total_discount, 2),
                "tax_total": round(tax_total, 2),
                "applied_discounts": applied_discounts_pb,
                "applied_taxes": applied_taxes_pb,
                "total_items_quantity": total_items_quantity,
                # "payable_amount": round(items_subtotal, 2),
            }

            final_res = cart_pb2.CheckoutResponse(**response_kwargs)
            # item = await fetch_item_object(item_id)
            # logger.info(item, 'item')
            # if item:
            #     final_res.item.CopyFrom(item)
            
            return final_res

        except Exception:
            logger.exception("Checkout failed")
            return cart_pb2.CheckoutResponse(
                status="error",
                message="Internal server error",
            )




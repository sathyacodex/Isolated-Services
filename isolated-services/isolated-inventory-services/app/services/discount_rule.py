import json
import grpc
from generated import discount_rule_pb2, discount_rule_pb2_grpc
from database import get_sync_db_session
from models import DiscountRule, Mapper
import logging
from uuid import UUID
from sqlalchemy import select, delete, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct
from google.protobuf.json_format import MessageToDict
from datetime import datetime, timezone
from models_enum import QuantityType as DBQuantityType


logger = logging.getLogger(__name__)


def struct_to_dict(struct_obj):
    """Convert protobuf Struct to dict safely."""
    if struct_obj and struct_obj.ListFields():
        return MessageToDict(struct_obj)
    return {}


class DiscountRuleService(discount_rule_pb2_grpc.DiscountRuleServiceServicer):

    async def CreateDiscountRule(self, request, context):
        """Create discount rule with metadatas support."""
        try:
            # logger.info(f"CreateDiscountRule request: {request}")

            # Validate quantity_type
            if not request.quantity_type:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("quantity_type is required")
                return discount_rule_pb2.DiscountRuleResponse()

            # Convert quantity_type string to enum
            try:
                quantity_type_enum = DBQuantityType[request.quantity_type.upper()]
            except KeyError:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details(f"Invalid quantity_type: {request.quantity_type}. Must be one of: EXACT, MINIMUM, BUY_GET")
                return discount_rule_pb2.DiscountRuleResponse()

            # Convert Struct → dict
            metadatas_dict = struct_to_dict(request.metadatas) if request.metadatas else {}

            # Proto: quantity and apply_to_quantity are int32 (match model Integer)
            quantity = int(getattr(request, "quantity", 0))
            apply_to_quantity = int(getattr(request, "apply_to_quantity", 0))
            if quantity < 0 or apply_to_quantity < 0:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("quantity and apply_to_quantity must be >= 0")
                return discount_rule_pb2.DiscountRuleResponse()

            discount_data = {
                "account_id": UUID(request.account_id) if request.account_id else None,
                "quantity": quantity,
                "quantity_type": quantity_type_enum,
                "apply_to_quantity": apply_to_quantity,
                "metadatas": metadatas_dict if metadatas_dict else None
            }

            with get_sync_db_session() as db:
                new_discount = DiscountRule(**discount_data)

                db.add(new_discount)
                db.flush()

                # Mapper: discount_rule -> item (store item_ids)
                item_ids = list(getattr(request, "item_ids", []) or [])
                for item_id in item_ids:
                    try:
                        db.add(
                            Mapper(
                                from_id=new_discount.id,
                                from_type="discount_rule",
                                to_id=UUID(item_id),
                                to_type="item",
                            )
                        )
                    except Exception:
                        logger.warning("Invalid mapper item_id %s for discount_rule", item_id)
                if item_ids:
                    db.flush()

                db.commit()
                db.refresh(new_discount)

                # Build response
                response = discount_rule_pb2.DiscountRuleResponse(
                    id=str(new_discount.id),
                    account_id=str(new_discount.account_id) if new_discount.account_id else "",
                    quantity=new_discount.quantity,
                    quantity_type=new_discount.quantity_type.name if new_discount.quantity_type else "EXACT",
                    apply_to_quantity=new_discount.apply_to_quantity,
                    created_at=new_discount.created_at.isoformat() if new_discount.created_at else "",
                    updated_at=new_discount.updated_at.isoformat() if new_discount.updated_at else "",
                    deleted_at=new_discount.deleted_at.isoformat() if new_discount.deleted_at else "",
                    is_active=new_discount.is_active if new_discount.is_active is not None else True,
                )

                # Convert metadatas dict → Struct
                if new_discount.metadatas:
                    struct_obj = Struct()
                    struct_obj.update(new_discount.metadatas)
                    response.metadatas.CopyFrom(struct_obj)

                # Populate item_ids in response (from mapper / request)
                if hasattr(response, "item_ids"):
                    for item_id in item_ids:
                        response.item_ids.append(item_id)

            return response

        except Exception as e:
            logger.exception("Discount rule creation failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return discount_rule_pb2.DiscountRuleResponse()

    async def GetDiscountRule(self, request, context):
        """Get a single discount rule by ID."""
        try:
            if not request.id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required")
                return discount_rule_pb2.DiscountRuleResponse()

            with get_sync_db_session() as db:
                discount = (
                    db.query(DiscountRule)
                    .filter(DiscountRule.id == UUID(request.id))
                    .first()
                )

                if not discount:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("Discount rule not found")
                    return discount_rule_pb2.DiscountRuleResponse()

                # Build response
                response = discount_rule_pb2.DiscountRuleResponse(
                    id=str(discount.id),
                    account_id=str(discount.account_id) if discount.account_id else "",
                    quantity=discount.quantity,
                    quantity_type=discount.quantity_type.name if discount.quantity_type else "EXACT",
                    apply_to_quantity=discount.apply_to_quantity,
                    created_at=discount.created_at.isoformat() if discount.created_at else "",
                    updated_at=discount.updated_at.isoformat() if discount.updated_at else "",
                    deleted_at=discount.deleted_at.isoformat() if discount.deleted_at else "",
                    is_active=discount.is_active if discount.is_active is not None else True,
                )

                # Convert metadatas dict → Struct
                if discount.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(discount.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

                # Populate item_ids from mapper (discount_rule -> item)
                mapper_rows = db.execute(
                    select(Mapper).where(
                        Mapper.from_id == discount.id,
                        Mapper.from_type == "discount_rule",
                        Mapper.to_type == "item",
                    )
                ).scalars().all()
                if hasattr(response, "item_ids"):
                    for m in mapper_rows:
                        response.item_ids.append(str(m.to_id))

                return response

        except Exception as e:
            logger.exception("Get discount rule failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return discount_rule_pb2.DiscountRuleResponse()

    async def UpdateDiscountRule(self, request, context):
        """Update discount rule with full metadata support."""
        try:
            discount_id = request.id
            if not discount_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required for update")
                return discount_rule_pb2.DiscountRuleResponse()

            logger.info(f"Update request received for discount rule id: {discount_id}")

            with get_sync_db_session() as db:
                # Fetch object
                discount = (
                    db.query(DiscountRule)
                    .filter(DiscountRule.id == UUID(discount_id))
                    .first()
                )

                if not discount:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("Discount rule not found")
                    return discount_rule_pb2.DiscountRuleResponse()

                # Update scalar fields (proto int32: quantity/apply_to_quantity default 0 when omitted)
                # Note: account_id is not in UpdateDiscountRuleRequest proto, so it cannot be updated
                quantity_val = getattr(request, "quantity", None)
                if quantity_val is not None:
                    discount.quantity = int(quantity_val)

                if request.quantity_type:
                    try:
                        discount.quantity_type = DBQuantityType[request.quantity_type.upper()]
                    except KeyError:
                        context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                        context.set_details(f"Invalid quantity_type: {request.quantity_type}. Must be one of: EXACT, MINIMUM, BUY_GET")
                        return discount_rule_pb2.DiscountRuleResponse()

                apply_val = getattr(request, "apply_to_quantity", None)
                if apply_val is not None:
                    discount.apply_to_quantity = int(apply_val)

                if request.is_active is not None:
                    discount.is_active = request.is_active

                # Metadatas (merge allowed)
                if request.metadatas is not None:
                    new_meta = struct_to_dict(request.metadatas)
                    if new_meta:
                        current_meta = discount.metadatas or {}
                        current_meta.update(new_meta)
                        discount.metadatas = current_meta

                # Mapper: replace discount_rule -> item mappings with request.item_ids
                item_ids = list(getattr(request, "item_ids", []) or [])
                db.execute(
                    delete(Mapper).where(
                        Mapper.from_id == discount.id,
                        Mapper.from_type == "discount_rule",
                        Mapper.to_type == "item",
                    )
                )
                for item_id in item_ids:
                    try:
                        db.add(
                            Mapper(
                                from_id=discount.id,
                                from_type="discount_rule",
                                to_id=UUID(item_id),
                                to_type="item",
                            )
                        )
                    except Exception:
                        logger.warning("Invalid mapper item_id %s for discount_rule", item_id)

                db.commit()
                db.refresh(discount)

                # ORM → Proto
                response = discount_rule_pb2.DiscountRuleResponse(
                    id=str(discount.id),
                    account_id=str(discount.account_id) if discount.account_id else "",
                    quantity=discount.quantity,
                    quantity_type=discount.quantity_type.name if discount.quantity_type else "EXACT",
                    apply_to_quantity=discount.apply_to_quantity,
                    created_at=discount.created_at.isoformat() if discount.created_at else "",
                    updated_at=discount.updated_at.isoformat() if discount.updated_at else "",
                    deleted_at=discount.deleted_at.isoformat() if discount.deleted_at else "",
                    is_active=discount.is_active if discount.is_active is not None else True,
                )

                # Convert metadatas dict → Struct
                if discount.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(discount.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

                # Populate item_ids in response from mapper
                mapper_rows = db.execute(
                    select(Mapper).where(
                        Mapper.from_id == discount.id,
                        Mapper.from_type == "discount_rule",
                        Mapper.to_type == "item",
                    )
                ).scalars().all()
                if hasattr(response, "item_ids"):
                    for m in mapper_rows:
                        response.item_ids.append(str(m.to_id))

                return response

        except Exception as e:
            logger.exception("Discount rule update failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return discount_rule_pb2.DiscountRuleResponse()

    async def DeleteDiscountRule(self, request, context):
        """Delete a discount rule by ID."""
        try:
            discount_id = request.id

            if not discount_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("id is required")
                return discount_rule_pb2.DeleteDiscountRuleResponse(success=False)

            # DB Operations
            with get_sync_db_session() as db:
                discount = (
                    db.query(DiscountRule)
                    .filter(DiscountRule.id == UUID(discount_id))
                    .first()
                )

                if not discount:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("Discount rule id not found")
                    return discount_rule_pb2.DeleteDiscountRuleResponse(success=False)

                discount.is_active = False
                discount.deleted_at = datetime.now(timezone.utc)

                db.commit()
                db.refresh(discount)

            # Success response
            return discount_rule_pb2.DeleteDiscountRuleResponse(success=True)

        except Exception as e:
            logger.exception("Discount rule deletion failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return discount_rule_pb2.DeleteDiscountRuleResponse(success=False)

    async def ListDiscountRule(self, request, context):
        """List discount rules with filtering and pagination."""
        try:
            # page means page number, page_size means page size
            page = getattr(request, "page", 1) if getattr(request, "page", 0) > 0 else 1
            page_size = getattr(request, "page_size", 20) if getattr(request, "page_size", 0) > 0 else 20
            offset = (page - 1) * page_size

            with get_sync_db_session() as db:
                query = db.query(DiscountRule)

                # Handle search_key.fields (ILIKE search on columns)
                if getattr(request, "search_key", None) and request.search_key and request.search_key.fields:
                    search_fields = struct_to_dict(request.search_key.fields)
                    for key, value in search_fields.items():
                        if key in ["id", "account_id"]:
                            continue  # Skip UUID fields in search_key
                        column = getattr(DiscountRule, key, None)
                        if column is not None:
                            # Handle enum field specially
                            if key == "quantity_type":
                                try:
                                    query = query.filter(column == DBQuantityType[str(value).upper()])
                                except (KeyError, AttributeError):
                                    pass  # Invalid enum value, skip
                            else:
                                col_type = str(column.type).lower()
                                val_str = str(value) if value is not None else ""
                                if "varchar" in col_type or "text" in col_type:
                                    query = query.filter(column.ilike(f"%{val_str}%"))
                                else:
                                    query = query.filter(cast(column, String).ilike(f"%{val_str}%"))

                # Handle search_key.metadatas (ILIKE search in JSONB)
                if getattr(request, "search_key", None) and request.search_key and request.search_key.metadatas:
                    search_meta = struct_to_dict(request.search_key.metadatas)
                    for key, value in search_meta.items():
                        query = query.filter(
                            and_(
                                DiscountRule.metadatas.has_key(key),
                                cast(DiscountRule.metadatas[key].astext, String).ilike(f"%{value}%")
                            )
                        )

                # Handle filter.fields (exact match on columns)
                if getattr(request, "filter", None) and request.filter and request.filter.fields:
                    filter_fields = struct_to_dict(request.filter.fields)
                    for key, value in filter_fields.items():
                        if key in ["id", "account_id"]:
                            try:
                                query = query.filter(getattr(DiscountRule, key) == UUID(str(value)))
                            except (ValueError, TypeError, AttributeError):
                                pass
                        else:
                            column = getattr(DiscountRule, key, None)
                            if column is not None:
                                # Handle enum field specially
                                if key == "quantity_type":
                                    try:
                                        query = query.filter(column == DBQuantityType[str(value).upper()])
                                    except (KeyError, AttributeError):
                                        pass  # Invalid enum value, skip
                                else:
                                    query = query.filter(column == value)

                # Handle filter.metadatas (exact match in JSONB)
                if getattr(request, "filter", None) and request.filter and request.filter.metadatas:
                    filter_meta = struct_to_dict(request.filter.metadatas)
                    for key, value in filter_meta.items():
                        query = query.filter(
                            and_(
                                DiscountRule.metadatas.has_key(key),
                                DiscountRule.metadatas[key].astext == str(value)
                            )
                        )

                # Order: newest first (desc), per ListDiscountRuleRequest pagination
                query = query.order_by(DiscountRule.created_at.desc().nullslast())

                # Get total count before pagination (ListDiscountRuleResponse total = int32)
                total_count = int(db.execute(select(func.count()).select_from(query.subquery())).scalar() or 0)

                # Apply pagination (proto: page, page_size)
                query = query.offset(offset).limit(page_size)

                # Execute query
                result = query.all()
                discount_rule_ids = [r.id for r in result]

                # Batch-fetch mapper rows: discount_rule -> item for all result ids
                mapper_group = {}
                if discount_rule_ids:
                    mapper_rows = db.execute(
                        select(Mapper).where(
                            Mapper.from_id.in_(discount_rule_ids),
                            Mapper.from_type == "discount_rule",
                            Mapper.to_type == "item",
                        )
                    ).scalars().all()
                    for m in mapper_rows:
                        mapper_group.setdefault(m.from_id, []).append(str(m.to_id))

                # Build response (proto ListDiscountRuleResponse: items, total, page, page_size, total_pages)
                response = discount_rule_pb2.ListDiscountRuleResponse()
                response.total = total_count
                response.page = page
                response.page_size = page_size
                response.total_pages = (total_count + page_size - 1) // page_size if page_size else 0

                for item_orm in result:
                    item_proto = response.items.add()
                    item_proto.id = str(item_orm.id)
                    item_proto.account_id = str(item_orm.account_id) if item_orm.account_id else ""
                    item_proto.quantity = item_orm.quantity
                    item_proto.quantity_type = item_orm.quantity_type.name if item_orm.quantity_type else "EXACT"
                    item_proto.apply_to_quantity = item_orm.apply_to_quantity
                    item_proto.created_at = item_orm.created_at.isoformat() if item_orm.created_at else ""
                    item_proto.updated_at = item_orm.updated_at.isoformat() if item_orm.updated_at else ""
                    item_proto.deleted_at = item_orm.deleted_at.isoformat() if item_orm.deleted_at else ""
                    item_proto.is_active = item_orm.is_active if item_orm.is_active is not None else True

                    if item_orm.metadatas:
                        item_proto.metadatas.update(item_orm.metadatas)

                    if hasattr(item_proto, "item_ids"):
                        for _id in mapper_group.get(item_orm.id, []):
                            item_proto.item_ids.append(_id)

                return response

        except Exception as e:
            logger.exception("ListDiscountRule failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return discount_rule_pb2.ListDiscountRuleResponse(
                items=[],
                total=0,
                page=getattr(request, "page", 1) if getattr(request, "page", 0) > 0 else 1,
                page_size=getattr(request, "page_size", 20) if getattr(request, "page_size", 0) > 0 else 20,
                total_pages=0,
            )

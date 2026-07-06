import grpc
from generated import item_pb2
from generated import item_pb2_grpc
from models import Item, Mapper, Discount, Variant, Modifier, ModifierOptions, Misc, CustomAttribute, Variantoptions, ProductType
from database import get_sync_db_session
from datetime import datetime, timezone
import uuid
from google.protobuf.timestamp_pb2 import Timestamp
from sqlalchemy import select, delete, cast, String, and_, func, Boolean, Integer, Float
from sqlalchemy.dialects.postgresql import JSONB, ENUM, UUID
from google.protobuf.json_format import MessageToDict
from google.protobuf.struct_pb2 import Struct
from models_enum import CurrencyType, InventoryStatus, StockStatus, RefundMode
from helper import clean_for_proto, orm_to_proto
from google.protobuf.json_format import ParseDict
from collections import defaultdict
from google.protobuf.wrappers_pb2 import BoolValue
import logging

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger(__name__)



def to_timestamp(dt):
    ts = Timestamp()
    if dt:
        ts.FromDatetime(dt)
    return ts

def struct_to_dict(struct_obj: Struct):
    """Convert protobuf Struct to dict safely."""
    if struct_obj and struct_obj.ListFields():
        return MessageToDict(struct_obj)
    return {}

def parse_iso_datetime(dt_str):
    """Parse ISO format datetime string to timezone-aware datetime object."""
    if not dt_str or dt_str.lower() in ["null", ""]:
        return None
    try:
        # Replace Z with +00:00 for UTC
        dt_str_fixed = dt_str.replace('Z', '+00:00')
        dt = datetime.fromisoformat(dt_str_fixed)
        # Ensure timezone-aware (if naive, assume UTC)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, AttributeError):
        return None




def _fill_item_response_related(db, item_id, response):
    """
    Resolve mapper → fetch actual rows per type → fill response
    """
    # 1. Fetch mapper rows
    mapper_rows = db.execute(
        select(Mapper).where(
            Mapper.from_id == item_id,
            Mapper.from_type == "item"
        )
    ).scalars().all()

    if not mapper_rows:
        return

    # 2. Group mapper ids by type
    ids_by_type = defaultdict(set)
    for m in mapper_rows:
        ids_by_type[m.to_type.lower()].add(m.to_id)

    # 3. Resolve per type
    for to_type, ids in ids_by_type.items():
        model = TYPE_MODEL_MAP.get(to_type)
        if not model or not ids:
            continue

        rows = db.execute(
            select(model).where(model.id.in_(ids))
        ).scalars().all()

        # ---------------- DISCOUNTS ----------------
        if to_type == "discount":
            for row in rows:
                pb = response.discounts.add()
                _fill_discount_response(row, pb)

        # ---------------- VARIANTS (parent + options) ----------------
        elif to_type == "variant":
            for variant_orm, options_list in _group_variant_options_by_parent(db, rows):
                pb = response.variants.add()
                _fill_variant_response_with_options(variant_orm, options_list, pb)

        # ---------------- MODIFIERS (parent + options) ----------------
        elif to_type == "modifier":
            for modifier_orm, options_list in _group_modifier_options_by_parent(db, rows):
                pb = response.modifiers.add()
                _fill_modifier_response_with_options(modifier_orm, options_list, pb)

        # ---------------- MISCS ----------------
        elif to_type == "misc":
            for row in rows:
                pb = response.miscs.add()
                _fill_misc_response(row, pb)

        # ---------------- CUSTOM ATTRIBUTES ----------------
        elif to_type == "custom_attribute":
            for row in rows:
                pb = response.custom_attribute.add()
                _fill_custom_attribute_response(row, pb)





def _fill_variant_option_response(row, pb):
    """
    Fill VariantoptionsResponse from Variantoptions ORM
    (matches variant_options.proto VariantoptionsResponse)
    """
    status_val = getattr(row, "status", None)
    stock_status_val = getattr(row, "stock_status", None)
    refund_mode_val = getattr(row, "refund_mode", None)

    d = {
        "id": str(row.id),
        "variant_id": str(row.variant_id) if row.variant_id else "",
        "account_id": str(row.account_id),
        "name": row.name or "",
        "description": row.description or "",
        "unit_id": str(row.unit_id) if row.unit_id else "",
        "currency": row.currency.name if row.currency else "",
        "price": float(row.price or 0),
        "mrp": float(row.mrp or 0),
        "sku": row.sku or "",
        "gtin": row.gtin or "",
        "stock": int(row.stock or 0),
        "weight": float(row.weight or 0),
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
        "deleted_at": row.deleted_at.isoformat() if row.deleted_at else "",
        "expiry_date": row.expiry_date.isoformat() if row.expiry_date else "",
        "manufacturing_date": row.manufacturing_date.isoformat() if row.manufacturing_date else "",
        "duration": int(row.duration or 0),
        "status": status_val.name if status_val else "",
        "low_stock_threshold": int(getattr(row, "low_stock_threshold", None) or 0),
        "stock_status": stock_status_val.name if stock_status_val else "",
        "volumetric_weight": float(getattr(row, "volumetric_weight", None) or 0),
        "delivery_sla": int(getattr(row, "delivery_sla", None) or 0),
        "returnable": bool(row.returnable) if getattr(row, "returnable", None) is not None else False,
        "replaceable": bool(row.replaceable) if getattr(row, "replaceable", None) is not None else False,
        "qc_required": bool(row.qc_required) if getattr(row, "qc_required", None) is not None else False,
        "return_window": int(getattr(row, "return_window", None) or 0),
        "refund_mode": refund_mode_val.name if refund_mode_val else "",
        "free_shipping": bool(row.free_shipping) if getattr(row, "free_shipping", None) is not None else False,
        "cod_available": bool(row.cod_available) if getattr(row, "cod_available", None) is not None else False,
        "is_subscription": bool(row.is_subscription) if getattr(row, "is_subscription", None) is not None else False,
        "cost_price": float(getattr(row, "cost_price", None) or 0),
        "minimum_floor_price": float(getattr(row, "minimum_floor_price", None) or 0),
    }

    ParseDict(clean_for_proto(d), pb, ignore_unknown_fields=True)

    if isinstance(getattr(row, "dimension", None), dict):
        pb.dimension.update(row.dimension)

    if isinstance(getattr(row, "asset_paths", None), dict):
        pb.asset_paths.update(row.asset_paths)

    if isinstance(getattr(row, "metadatas", None), dict):
        pb.metadatas.update(row.metadatas)

    # Wrapper field MUST be set explicitly
    pb.is_active.CopyFrom(
        BoolValue(value=bool(row.is_active) if row.is_active is not None else True)
    )



def _fill_modifier_option_response(row, pb):
    """
    Fill ModifieroptionsResponse from ModifierOptions ORM
    (matches modifier_options.proto ModifieroptionsResponse)
    """

    d = {
        "id": str(row.id),
        "modifier_id": str(row.modifier_id) if row.modifier_id else "",
        "account_id": str(row.account_id),
        "name": row.name or "",
        "currency": row.currency.name if row.currency else "",
        "price": float(row.price or 0),
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
        "deleted_at": row.deleted_at.isoformat() if row.deleted_at else "",
    }

    ParseDict(clean_for_proto(d), pb, ignore_unknown_fields=True)

    # asset_path must be dict for Struct
    ap = getattr(row, "asset_path", None)
    if isinstance(ap, dict):
        pb.asset_path.update(ap)
    elif isinstance(ap, str):
        try:
            import json
            pb.asset_path.update(json.loads(ap))
        except Exception:
            pass

    if isinstance(getattr(row, "metadatas", None), dict):
        pb.metadatas.update(row.metadatas)

    pb.is_active.CopyFrom(
        BoolValue(value=bool(row.is_active) if row.is_active is not None else True)
    )



def _fill_misc_response(row, pb):
    """
    Fill misc.Misc protobuf from Misc ORM (misc.proto)
    """

    pb.id = str(row.id)
    pb.account_id = str(row.account_id)
    pb.name = row.name or ""
    pb.value = getattr(row, "value", "") or ""
    pb.type = row.type.name if getattr(row, "type", None) else ""
    pb.currency = row.currency.name if getattr(row, "currency", None) else ""
    pb.cost_type = row.cost_type.name if getattr(row, "cost_type", None) else ""
    pb.created_at = row.created_at.isoformat() if row.created_at else ""
    pb.updated_at = row.updated_at.isoformat() if row.updated_at else ""
    pb.deleted_at = row.deleted_at.isoformat() if row.deleted_at else ""
    pb.is_active = bool(row.is_active) if row.is_active is not None else True

    if isinstance(getattr(row, "metadatas", None), dict):
        pb.metadatas.update(row.metadatas)


def _fill_discount_response(row, pb):
    """Fill discount protobuf from Discount ORM."""
    d = {
        "id": str(row.id),
        "account_id": str(row.account_id),
        "code": row.code or "",
        "name": row.name or "",
        "type": row.type.name if row.type else "",
        "value_type": row.value_type.name if row.value_type else "",
        "currency": row.currency.name if row.currency else "",
        "value": float(row.value or 0),
        "discount_rule_id": str(row.discount_rule_id or ""),
        "minimum_subtotal": float(row.minimum_subtotal or 0),
        "maximum_discount_amount": float(row.maximum_discount_amount or 0),
        "count": int(row.count or 0),
        "checkout_only": bool(row.checkout_only),
        "single_use_only": bool(row.single_use_only),
        "apply_type": row.apply_type.name if getattr(row, "apply_type", None) else "",
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
        "deleted_at": row.deleted_at.isoformat() if row.deleted_at else "",
        "is_active": bool(row.is_active) if row.is_active is not None else True,
    }

    # Fill simple fields
    ParseDict(clean_for_proto(d), pb, ignore_unknown_fields=True)

    # -------- metadatas --------
    if isinstance(getattr(row, "metadatas", None), dict):
        pb.metadatas.update(row.metadatas)

    # -------- schedule (map<string, WeekSchedule>) --------
    if isinstance(getattr(row, "schedule", None), dict):
        for key, value in row.schedule.items():
            if isinstance(value, dict):
                schedule_pb = pb.schedule[key]
                schedule_pb.start = value.get("start", "")
                schedule_pb.end = value.get("end", "")

    # -------- validity (Validity message) --------
    if isinstance(getattr(row, "validity", None), dict):
        pb.validity.start = row.validity.get("start", "")
        pb.validity.end = row.validity.get("end", "")



def _fill_custom_attribute_response(row, pb):
    """Fill custom_attribute protobuf from CustomAttribute ORM."""
    d = {
        "id": str(row.id),
        "account_id": str(row.account_id),
        "name": row.name or "",
        "type": row.type.name if row.type else "",
        "value": getattr(row, "value", "") or "",
    }

    ParseDict(clean_for_proto(d), pb, ignore_unknown_fields=True)
    if isinstance(getattr(row, "metadatas", None), dict):
        pb.metadatas.update(row.metadatas)

    if isinstance(getattr(row, "specifications", None), dict):
        pb.specifications.update(row.specifications)

def _fill_product_type_response(row, pb):
    d = {
        "id": str(row.id),
        "name": row.name or "",
        "description": row.description or "",
        "code": row.code or "",
    }

    ParseDict(clean_for_proto(d), pb, ignore_unknown_fields=True)


def _group_variant_options_by_parent(db, variant_options_list):
    """Group Variantoptions by variant_id and fetch parent Variant for each. Returns [(Variant, [Variantoptions]), ...]."""
    if not variant_options_list:
        return []
    by_variant_id = defaultdict(list)
    for vo in variant_options_list:
        if vo and getattr(vo, "variant_id", None):
            by_variant_id[vo.variant_id].append(vo)
    out = []
    for vid, opts in by_variant_id.items():
        parent = db.get(Variant, vid)
        if parent:
            out.append((parent, opts))
    return out


def _group_modifier_options_by_parent(db, modifier_options_list):
    """Group ModifierOptions by modifier_id and fetch parent Modifier for each. Returns [(Modifier, [ModifierOptions]), ...]."""
    if not modifier_options_list:
        return []
    by_modifier_id = defaultdict(list)
    for mo in modifier_options_list:
        if mo and getattr(mo, "modifier_id", None):
            by_modifier_id[mo.modifier_id].append(mo)
    out = []
    for mid, opts in by_modifier_id.items():
        parent = db.get(Modifier, mid)
        if parent:
            out.append((parent, opts))
    return out


def _fill_variant_response_with_options(variant_orm, options_list, pb):
    """Fill variant_pb2.VariantResponse from Variant ORM and list of Variantoptions (nested in options)."""
    pb.id = str(variant_orm.id)
    pb.account_id = str(variant_orm.account_id)
    pb.parent_id = str(variant_orm.parent_id) if getattr(variant_orm, "parent_id", None) else ""
    pb.name = variant_orm.name or ""
    pb.description = getattr(variant_orm, "description", "") or ""
    pb.created_at = variant_orm.created_at.isoformat() if variant_orm.created_at else ""
    pb.updated_at = variant_orm.updated_at.isoformat() if variant_orm.updated_at else ""
    pb.deleted_at = variant_orm.deleted_at.isoformat() if variant_orm.deleted_at else ""
    pb.is_active.CopyFrom(BoolValue(value=variant_orm.is_active if variant_orm.is_active is not None else True))
    if isinstance(getattr(variant_orm, "metadatas", None), dict):
        pb.metadatas.update(variant_orm.metadatas)
    for opt_row in options_list:
        opt_pb = pb.options.add()
        _fill_variant_option_response(opt_row, opt_pb)


def _fill_modifier_response_with_options(modifier_orm, options_list, pb):
    """Fill modifier_pb2.ModifierResponse from Modifier ORM and list of ModifierOptions (nested in options)."""
    pb.id = str(modifier_orm.id)
    pb.account_id = str(modifier_orm.account_id)
    pb.name = modifier_orm.name or ""
    pb.display_name = getattr(modifier_orm, "display_name", "") or ""
    pb.type = modifier_orm.type.name if getattr(modifier_orm, "type", None) else ""
    pb.created_at = modifier_orm.created_at.isoformat() if modifier_orm.created_at else ""
    pb.updated_at = modifier_orm.updated_at.isoformat() if modifier_orm.updated_at else ""
    pb.deleted_at = modifier_orm.deleted_at.isoformat() if modifier_orm.deleted_at else ""
    pb.is_active.CopyFrom(BoolValue(value=modifier_orm.is_active if modifier_orm.is_active is not None else True))
    if isinstance(getattr(modifier_orm, "metadatas", None), dict):
        pb.metadatas.update(modifier_orm.metadatas)
    for opt_row in options_list:
        opt_pb = pb.options.add()
        _fill_modifier_option_response(opt_row, opt_pb)


TYPE_MODEL_MAP = {
    "discount": Discount,
    "variant": Variantoptions,
    "modifier": ModifierOptions,
    "misc": Misc,
    "custom_attribute": CustomAttribute,
    "product_type": ProductType,
}





def fill_variant_node(node, pb):
    """
    Recursively fill VariantResponse proto from tree node
    """

    variant = node["variant"]

    pb.id = str(variant.id)
    pb.account_id = str(variant.account_id)
    pb.parent_id = str(variant.parent_id) if variant.parent_id else ""
    pb.name = variant.name or ""
    pb.description = variant.description or ""

    pb.created_at = variant.created_at.isoformat() if variant.created_at else ""
    pb.updated_at = variant.updated_at.isoformat() if variant.updated_at else ""
    pb.deleted_at = variant.deleted_at.isoformat() if variant.deleted_at else ""

    pb.is_active.CopyFrom(
        BoolValue(value=variant.is_active if variant.is_active is not None else True)
    )

    if isinstance(getattr(variant, "metadatas", None), dict):
        pb.metadatas.update(variant.metadatas)

    # -----------------------------
    # Add options (SKU level)
    # -----------------------------
    for opt in node["options"]:
        opt_pb = pb.options.add()
        _fill_variant_option_response(opt, opt_pb)

    # -----------------------------
    # Add child variants
    # -----------------------------
    for child in node["children"]:
        child_pb = pb.child_variants.add()
        fill_variant_node(child, child_pb)



def build_variant_tree(db, variant_options_list):
    """
    Build full variant hierarchy including parents.
    """

    if not variant_options_list:
        return []

    # -----------------------------
    # Group options by variant_id
    # -----------------------------
    options_by_variant = defaultdict(list)
    variant_ids = set()

    for vo in variant_options_list:
        if vo and getattr(vo, "variant_id", None):
            options_by_variant[vo.variant_id].append(vo)
            variant_ids.add(vo.variant_id)

    if not variant_ids:
        return []

    # -----------------------------
    # Fetch variants WITH OPTIONS
    # -----------------------------
    variants = db.execute(
        select(Variant).where(Variant.id.in_(variant_ids))
    ).scalars().all()

    variant_map = {v.id: v for v in variants}

    # -----------------------------
    # 🔥 IMPORTANT: Fetch ALL PARENTS
    # -----------------------------
    to_process = list(variants)

    while to_process:
        v = to_process.pop()

        if v.parent_id and v.parent_id not in variant_map:
            parent = db.get(Variant, v.parent_id)
            if parent:
                variant_map[parent.id] = parent
                to_process.append(parent)

    all_variants = list(variant_map.values())

    # -----------------------------
    # Build node objects
    # -----------------------------
    nodes = {}

    for v in all_variants:
        nodes[v.id] = {
            "variant": v,
            "children": [],
            "options": options_by_variant.get(v.id, []),
        }

    roots = []

    # -----------------------------
    # Build hierarchy
    # -----------------------------
    for v in all_variants:
        node = nodes[v.id]

        if v.parent_id and v.parent_id in nodes:
            nodes[v.parent_id]["children"].append(node)
        else:
            roots.append(node)

    # -----------------------------
    # Remove empty junk nodes
    # -----------------------------
    def prune(node):
        node["children"] = [
            prune(c) for c in node["children"]
            if c["children"] or c["options"]
        ]
        return node

    return [prune(r) for r in roots if r["children"] or r["options"]]



def _append_resolved_to_response(response, resolved, db):
    """
    Append resolved ORM objects to ItemResponse.
    """

    # -------- Discounts --------
    for row in resolved.get("discount", []):
        pb = response.discounts.add()
        _fill_discount_response(row, pb)

    # -------- Variants (parent with options array) --------
    # for variant_orm, options_list in _group_variant_options_by_parent(db, resolved.get("variant", [])):
    #     pb = response.variants.add()
    #     _fill_variant_response_with_options(variant_orm, options_list, pb)
    variant_nodes = build_variant_tree(db, resolved.get("variant", []))
    for node in variant_nodes:
        pb = response.variants.add()
        fill_variant_node(node, pb)

    # -------- Modifiers (parent with options array) --------
    for modifier_orm, options_list in _group_modifier_options_by_parent(db, resolved.get("modifier", [])):
        pb = response.modifiers.add()
        _fill_modifier_response_with_options(modifier_orm, options_list, pb)

    # -------- Miscs --------
    miscs_field = getattr(response, "miscs", None)
    if miscs_field is not None:
        for row in resolved.get("misc", []):
            pb = miscs_field.add()
            _fill_misc_response(row, pb)

    # -------- Custom Attributes --------
    for row in resolved.get("custom_attribute", []):
        pb = response.custom_attribute.add()
        _fill_custom_attribute_response(row, pb)


class ItemService(item_pb2_grpc.ItemServiceServicer):

    async def CreateItem(self, request, context):
        try:
            with get_sync_db_session() as db:

                # ------------------ Currency ------------------
                try:
                    currency_str = request.currency.upper() if request.currency else "GHS"
                    db_enum_currency = CurrencyType[currency_str]
                except KeyError:
                    await context.abort(
                        grpc.StatusCode.INVALID_ARGUMENT,
                        f"Invalid currency: {request.currency}"
                    )

                # ------------------ Structs ------------------
                asset_paths_dict = struct_to_dict(request.asset_paths)
                dimension_dict = struct_to_dict(request.dimension)
                metadatas_dict = struct_to_dict(request.metadatas)

                logger.info(f"mrp: {request.mrp}, price: {request.price}, sku: {request.sku}, gtin: {request.gtin}, stock: {request.stock}, weight: {request.weight}, expiry_date: {request.expiry_date}, manufacturing_date: {request.manufacturing_date}, duration: {request.duration}, plan_type: {request.plan_type}")

                # ------------------ Create Item ------------------
                # Parse enums
                status_enum = None
                if getattr(request, "status", None):
                    try:
                        status_enum = InventoryStatus[request.status.upper()]
                    except KeyError:
                        logger.warning(f"Invalid status: {request.status}")
                
                stock_status_enum = None
                if getattr(request, "stock_status", None):
                    try:
                        stock_status_enum = StockStatus[request.stock_status.upper()]
                    except KeyError:
                        logger.warning(f"Invalid stock_status: {request.stock_status}")
                
                refund_mode_enum = None
                if getattr(request, "refund_mode", None):
                    try:
                        refund_mode_enum = RefundMode[request.refund_mode.upper()]
                    except KeyError:
                        logger.warning(f"Invalid refund_mode: {request.refund_mode}")

                new_item = Item(
                    category_id=uuid.UUID(request.category_id),
                    brand_id=uuid.UUID(request.brand_id) if getattr(request, "brand_id", None) else None,
                    account_id=uuid.UUID(request.account_id),
                    address_id=uuid.UUID(request.address_id),
                    policy_id=uuid.UUID(request.policy_id) if request.policy_id else None,
                    unit_id=uuid.UUID(request.unit_id),

                    name=request.name,
                    description=request.description,

                    asset_paths=asset_paths_dict or None,
                    dimension=dimension_dict or None,
                    metadatas=metadatas_dict or {},

                    currency=db_enum_currency,
                    mrp=request.mrp,
                    price=request.price,
                    cost_price=getattr(request, "cost_price", None),
                    minimum_floor_price=getattr(request, "minimum_floor_price", None),
                    sku=request.sku,
                    gtin=request.gtin,
                    stock=request.stock,
                    low_stock_threshold=getattr(request, "low_stock_threshold", None),
                    stock_status=stock_status_enum, 
                    weight=request.weight,
                    volumetric_weight=getattr(request, "volumetric_weight", None),

                    expiry_date=parse_iso_datetime(request.expiry_date) if request.expiry_date else None,
                    manufacturing_date=parse_iso_datetime(request.manufacturing_date) if request.manufacturing_date else None,
                    duration=request.duration or None,
                    plan_type=request.plan_type or None,
                    status=status_enum if status_enum else "DRAFT",
                    delivery_sla=getattr(request, "delivery_sla", None),
                    returnable=getattr(request, "returnable", False),
                    replaceable=getattr(request, "replaceable", False),
                    qc_required=getattr(request, "qc_required", False),
                    return_window=getattr(request, "return_window", None),
                    refund_mode=refund_mode_enum,
                    free_shipping=getattr(request, "free_shipping", False),
                    cod_available=getattr(request, "cod_available", False),
                    is_subscription=getattr(request, "is_subscription", False)
                )

                db.add(new_item)
                db.flush()
                logger.info(f"New item created: {new_item.id}")

                # ------------------ Mapper ------------------
                mapper_pairs = [
                    (request.variant_ids, "variant"),
                    (request.modifier_ids, "modifier"),
                    (request.discount_ids, "discount"),
                    (request.misc_ids, "misc"),
                    (request.custom_attribute_ids, "custom_attribute"),
                    (request.product_ids or [], "product_type"),
                ]

                for ids, to_type in mapper_pairs:
                    for to_id in ids:
                        try:
                            db.add(
                                Mapper(
                                    from_id=new_item.id,
                                    from_type="item",
                                    to_id=uuid.UUID(to_id),
                                    to_type=to_type,
                                )
                            )
                        except Exception:
                            logger.warning("Invalid mapper id %s (%s)", to_id, to_type)

                db.commit()
                logger.info(f"New item with mappers created: {new_item.id}")
                db.refresh(new_item)

                # logger.info(f"newitem: {new_item.id}, mrp: {new_item.mrp}, price: {new_item.price}, sku: {new_item.sku}, gtin: {new_item.gtin}, stock: {new_item.stock}, weight: {new_item.weight}, expiry_date: {new_item.expiry_date}, manufacturing_date: {new_item.manufacturing_date}, duration: {new_item.duration}, plan_type: {new_item.plan_type}")

                # ------------------ Response ------------------
                response = item_pb2.ItemResponse(
                    id=str(new_item.id),
                    account_id=str(new_item.account_id),
                    category_id=str(new_item.category_id),
                    brand_id=str(new_item.brand_id) if new_item.brand_id else "",
                    address_id=str(new_item.address_id),
                    policy_id=str(new_item.policy_id) if new_item.policy_id else "",
                    unit_id=str(new_item.unit_id),
                    name=new_item.name,
                    description=new_item.description,
                    currency=new_item.currency.name,
                    mrp=new_item.mrp,
                    price=new_item.price,
                    cost_price=new_item.cost_price or 0.0,
                    minimum_floor_price=new_item.minimum_floor_price or 0.0,
                    sku=new_item.sku,
                    gtin=new_item.gtin,
                    stock=new_item.stock,
                    low_stock_threshold=new_item.low_stock_threshold or 0,
                    stock_status=new_item.stock_status.name if new_item.stock_status else "",
                    weight=new_item.weight,
                    volumetric_weight=new_item.volumetric_weight or 0.0,
                    expiry_date=new_item.expiry_date.isoformat() if new_item.expiry_date else "",
                    manufacturing_date=new_item.manufacturing_date.isoformat() if new_item.manufacturing_date else "",
                    duration=new_item.duration or 0,
                    plan_type=new_item.plan_type or "",
                    status=new_item.status.name if new_item.status else "",
                    delivery_sla=new_item.delivery_sla or 0,
                    returnable=new_item.returnable if new_item.returnable is not None else False,
                    replaceable=new_item.replaceable if new_item.replaceable is not None else False,
                    qc_required=new_item.qc_required if new_item.qc_required is not None else False,
                    return_window=new_item.return_window or 0,
                    refund_mode=new_item.refund_mode.name if new_item.refund_mode else "",
                    free_shipping=new_item.free_shipping if new_item.free_shipping is not None else False,
                    cod_available=new_item.cod_available if new_item.cod_available is not None else False,
                    is_subscription=new_item.is_subscription if new_item.is_subscription is not None else False,
                    created_at=new_item.created_at.isoformat() if new_item.created_at else "",
                    updated_at=new_item.updated_at.isoformat() if new_item.updated_at else "",
                    deleted_at=new_item.deleted_at.isoformat() if new_item.deleted_at else "",
                )
                response.is_active.CopyFrom(
                    BoolValue(value=new_item.is_active if new_item.is_active is not None else True)
                )

                if new_item.asset_paths:
                    response.asset_paths.update(new_item.asset_paths)

                if new_item.dimension:
                    response.dimension.update(new_item.dimension)

                if new_item.metadatas:
                    response.metadatas.update(new_item.metadatas)

                # CreateItem response: item data only (no discounts, variants, modifiers, miscs, custom_attribute)
                return response

        except Exception as e:
            logger.exception("Item creation failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))


    async def GetItem(self, request, context):
        """GetItem(GetItemRequest) returns ItemResponse — proto RPC name."""
        try:
            with get_sync_db_session() as db:
                item_id = uuid.UUID(request.id) if isinstance(request.id, str) else request.id

                # -----------------------------------
                # 1. Fetch Item
                # -----------------------------------
                item_obj = db.execute(select(Item).where(Item.id == item_id)).scalar_one_or_none()
                if not item_obj:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Item not found")

                # -----------------------------------
                # 2. Fetch Mappers for this item
                # -----------------------------------
                mapper_rows = db.execute(
                    select(Mapper).where(
                        Mapper.from_id == item_id,
                        Mapper.from_type.ilike("item"),
                    )
                ).scalars().all()

                mapper_group = {}
                for m in mapper_rows:
                    mapper_group.setdefault((m.to_type or "").lower(), set()).add(m.to_id)

                # -----------------------------------
                # 3. Base Item → response (ItemResponse proto order 1–47)
                # -----------------------------------
                response = item_pb2.ItemResponse()
                response.id = str(item_obj.id)
                response.account_id = str(item_obj.account_id)
                response.category_id = str(item_obj.category_id)
                response.brand_id = str(item_obj.brand_id) if item_obj.brand_id else ""
                response.address_id = str(item_obj.address_id)
                response.policy_id = str(item_obj.policy_id) if item_obj.policy_id else ""
                response.name = item_obj.name or ""
                response.description = item_obj.description or ""
                response.unit_id = str(item_obj.unit_id)
                response.currency = item_obj.currency.name if item_obj.currency else "GHS"
                response.mrp = item_obj.mrp or 0
                response.price = item_obj.price or 0
                response.cost_price = item_obj.cost_price or 0.0
                response.minimum_floor_price = item_obj.minimum_floor_price or 0.0
                response.sku = item_obj.sku or ""
                response.gtin = item_obj.gtin or ""
                response.stock = item_obj.stock or 0
                response.low_stock_threshold = item_obj.low_stock_threshold or 0
                response.stock_status = item_obj.stock_status.name if item_obj.stock_status else ""
                response.weight = item_obj.weight or 0
                response.volumetric_weight = item_obj.volumetric_weight or 0.0
                response.expiry_date = item_obj.expiry_date.isoformat() if item_obj.expiry_date else ""
                response.manufacturing_date = item_obj.manufacturing_date.isoformat() if item_obj.manufacturing_date else ""
                response.duration = item_obj.duration or 0
                response.plan_type = item_obj.plan_type or ""
                response.status = item_obj.status.name if item_obj.status else ""
                response.delivery_sla = item_obj.delivery_sla or 0
                response.returnable = item_obj.returnable if item_obj.returnable is not None else False
                response.replaceable = item_obj.replaceable if item_obj.replaceable is not None else False
                response.qc_required = item_obj.qc_required if item_obj.qc_required is not None else False
                response.return_window = item_obj.return_window or 0
                response.refund_mode = item_obj.refund_mode.name if item_obj.refund_mode else ""
                response.free_shipping = item_obj.free_shipping if item_obj.free_shipping is not None else False
                response.cod_available = item_obj.cod_available if item_obj.cod_available is not None else False
                response.is_subscription = item_obj.is_subscription if item_obj.is_subscription is not None else False
                response.created_at = item_obj.created_at.isoformat() if item_obj.created_at else ""
                response.updated_at = item_obj.updated_at.isoformat() if item_obj.updated_at else ""
                response.deleted_at = item_obj.deleted_at.isoformat() if item_obj.deleted_at else ""
                response.is_active.CopyFrom(
                    BoolValue(value=item_obj.is_active if item_obj.is_active is not None else True)
                )
                if item_obj.dimension:
                    response.dimension.update(item_obj.dimension)
                if item_obj.asset_paths:
                    response.asset_paths.update(item_obj.asset_paths)
                if item_obj.metadatas:
                    response.metadatas.update(item_obj.metadatas)

                # -----------------------------------
                # 4. Resolve mapper → actual tables and fill response (variants/modifiers as parent + options)
                # -----------------------------------
                for to_type, ids in mapper_group.items():
                    model = TYPE_MODEL_MAP.get(to_type)
                    if not model or not ids:
                        continue
                    rows = db.execute(select(model).where(model.id.in_(ids))).scalars().all()

                    if to_type == "discount":
                        for row in rows:
                            pb = response.discounts.add()
                            _fill_discount_response(row, pb)

                    elif to_type == "variant":
                        variant_nodes = build_variant_tree(db, rows)
                        for node in variant_nodes:
                            pb = response.variants.add()
                            fill_variant_node(node, pb)

                    # elif to_type == "variant":
                    #     for variant_orm, options_list in _group_variant_options_by_parent(db, rows):
                    #         pb = response.variants.add()
                    #         _fill_variant_response_with_options(variant_orm, options_list, pb)
                    elif to_type == "modifier":
                        for modifier_orm, options_list in _group_modifier_options_by_parent(db, rows):
                            pb = response.modifiers.add()
                            _fill_modifier_response_with_options(modifier_orm, options_list, pb)
                    elif to_type == "misc":
                        for row in rows:
                            pb = response.miscs.add()
                            _fill_misc_response(row, pb)
                    elif to_type == "custom_attribute":
                        for row in rows:
                            pb = response.custom_attribute.add()
                            _fill_custom_attribute_response(row, pb)
                    elif to_type == "product_type":
                        for row in rows:
                            pb = response.product_types.add()
                            _fill_product_type_response(row, pb)

                return response

        except Exception as e:
            logger.exception("GetItem failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))

    async def UpdateItem(self, request, context):
        try:
            with get_sync_db_session() as db:
                item_id = uuid.UUID(request.id) if isinstance(request.id, str) else request.id
                item: Item = db.get(Item, item_id)

                if not item:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Item not found")

                # --------------------------------------------------
                # 1. UPDATE ITEM FIELDS (proto order: 2–43)
                # --------------------------------------------------

                if request.category_id:
                    item.category_id = uuid.UUID(request.category_id)

                if getattr(request, "brand_id", None):
                    item.brand_id = uuid.UUID(request.brand_id) if request.brand_id else None

                if request.address_id:
                    item.address_id = uuid.UUID(request.address_id)

                if request.policy_id:
                    item.policy_id = uuid.UUID(request.policy_id) if request.policy_id else None

                if request.name:
                    item.name = request.name

                if request.description:
                    item.description = request.description

                if request.unit_id:
                    item.unit_id = uuid.UUID(request.unit_id)

                if request.currency:
                    item.currency = CurrencyType[request.currency.upper()]

                if request.mrp is not None:
                    item.mrp = request.mrp

                if request.price is not None:
                    item.price = request.price

                if getattr(request, "cost_price", None) is not None:
                    item.cost_price = request.cost_price

                if getattr(request, "minimum_floor_price", None) is not None:
                    item.minimum_floor_price = request.minimum_floor_price

                if request.sku:
                    item.sku = request.sku

                if request.gtin:
                    item.gtin = request.gtin

                if request.stock is not None:
                    item.stock = request.stock

                if getattr(request, "low_stock_threshold", None) is not None:
                    item.low_stock_threshold = request.low_stock_threshold

                if getattr(request, "stock_status", None):
                    try:
                        item.stock_status = StockStatus[request.stock_status.upper()]
                    except KeyError:
                        logger.warning(f"Invalid stock_status: {request.stock_status}")

                if request.weight is not None:
                    item.weight = request.weight

                if getattr(request, "volumetric_weight", None) is not None:
                    item.volumetric_weight = request.volumetric_weight

                if request.dimension:
                    item.dimension = struct_to_dict(request.dimension)

                if request.expiry_date:
                    item.expiry_date = parse_iso_datetime(request.expiry_date)

                if request.manufacturing_date:
                    item.manufacturing_date = parse_iso_datetime(request.manufacturing_date)

                if request.duration is not None:
                    item.duration = request.duration

                if request.plan_type:
                    item.plan_type = request.plan_type

                if getattr(request, "status", None):
                    try:
                        item.status = InventoryStatus[request.status.upper()]
                    except KeyError:
                        logger.warning(f"Invalid status: {request.status}")

                if getattr(request, "delivery_sla", None) is not None:
                    item.delivery_sla = request.delivery_sla

                if getattr(request, "returnable", None) is not None:
                    item.returnable = request.returnable

                if getattr(request, "replaceable", None) is not None:
                    item.replaceable = request.replaceable

                if getattr(request, "qc_required", None) is not None:
                    item.qc_required = request.qc_required

                if getattr(request, "return_window", None) is not None:
                    item.return_window = request.return_window

                if getattr(request, "refund_mode", None):
                    try:
                        item.refund_mode = RefundMode[request.refund_mode.upper()]
                    except KeyError:
                        logger.warning(f"Invalid refund_mode: {request.refund_mode}")

                if getattr(request, "free_shipping", None) is not None:
                    item.free_shipping = request.free_shipping

                if getattr(request, "cod_available", None) is not None:
                    item.cod_available = request.cod_available

                if getattr(request, "is_subscription", None) is not None:
                    item.is_subscription = request.is_subscription

                if request.metadatas:
                    item.metadatas = struct_to_dict(request.metadatas)

                if request.asset_paths:
                    item.asset_paths = struct_to_dict(request.asset_paths)

                if request.HasField("is_active"):
                    item.is_active = request.is_active.value

                db.flush()

                # --------------------------------------------------
                # 2. GENERIC MAPPER UPDATE (proto order: 23–27)
                # --------------------------------------------------

                def replace_mappings(to_type: str, ids: list):
                    db.execute(delete(Mapper).where(
                        Mapper.from_id == item.id,
                        Mapper.from_type == "item",
                        Mapper.to_type == to_type,
                    ))

                    for _id in ids:
                        to_uuid = uuid.UUID(_id) if not isinstance(_id, uuid.UUID) else _id
                        db.add(
                            Mapper(
                                from_id=item.id,
                                from_type="item",
                                to_id=to_uuid,
                                to_type=to_type,
                            )
                        )

                if request.variant_ids:
                    replace_mappings("variant", request.variant_ids)

                if request.modifier_ids:
                    replace_mappings("modifier", request.modifier_ids)

                if request.discount_ids:
                    replace_mappings("discount", request.discount_ids)

                if request.misc_ids:
                    replace_mappings("misc", request.misc_ids)

                if request.custom_attribute_ids:
                    replace_mappings("custom_attribute", request.custom_attribute_ids)

                db.commit()
                db.refresh(item)

                # --------------------------------------------------
                # 4. FULL RESPONSE (NO FILTERING)
                # --------------------------------------------------

                response = orm_to_proto(item, item_pb2.ItemResponse)
                _fill_item_response_related(db, item.id, response)

                return response

        except Exception as e:
            logger.exception("Item update failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))

    async def ListItem(self, request, context):
        try:
            with get_sync_db_session() as db:

                # -------------------------
                # Base query
                # -------------------------
                query = select(Item)

                # -------------------------
                # Search: fields (map<string, string>)
                # -------------------------
                if request.search_key and request.search_key.fields:
                    for key, value in request.search_key.fields.items():
                        column = getattr(Item, key, None)
                        if not column:
                            continue
                        query = query.where(cast(column, String).ilike(f"%{value}%"))

                # -------------------------
                # Search: metadatas (Struct)
                # -------------------------
                if request.search_key and request.search_key.metadatas:
                    metas = struct_to_dict(request.search_key.metadatas)
                    for k, v in metas.items():
                        query = query.where(
                            Item.metadatas.has_key(k),
                            cast(Item.metadatas[k].astext, String).ilike(f"%{v}%")
                        )

                # -------------------------
                # Filter: fields
                # -------------------------
                if request.filter and request.filter.fields:
                    for key, value in request.filter.fields.items():
                        column = getattr(Item, key, None)
                        if not column:
                            continue

                        # UUID fields
                        if key.endswith("_id") or key == "id":
                            try:
                                query = query.where(column == uuid.UUID(value))
                            except Exception:
                                continue

                        # Boolean
                        elif isinstance(column.type, Boolean):
                            query = query.where(column == (str(value).lower() == "true"))

                        # Numeric
                        elif isinstance(column.type, (Integer, Float)):
                            try:
                                query = query.where(column == column.type.python_type(value))
                            except Exception:
                                continue

                        # Datetime
                        elif hasattr(column.type, "python_type") and column.type.python_type.__name__ == "datetime":
                            query = query.where(cast(column, String) == value)

                        # Enum
                        elif isinstance(column.type, ENUM):
                            query = query.where(cast(column, String) == value)

                        else:
                            query = query.where(column == value)

                # -------------------------
                # Filter: metadatas
                # -------------------------
                if request.filter and request.filter.metadatas:
                    metas = struct_to_dict(request.filter.metadatas)
                    for k, v in metas.items():
                        query = query.where(
                            Item.metadatas.has_key(k),
                            Item.metadatas[k].astext == str(v)
                        )

                # -------------------------
                # Order: newest first (desc)
                # -------------------------
                query = query.order_by(Item.created_at.desc().nullslast())

                # -------------------------
                # Pagination
                # -------------------------
                page = request.page if request.page > 0 else 1
                page_size = request.page_size if request.page_size > 0 else 10
                offset = (page - 1) * page_size

                total = db.execute(
                    select(func.count()).select_from(query.subquery())
                ).scalar() or 0

                items = db.execute(
                    query.offset(offset).limit(page_size)
                ).scalars().all()

                # -------------------------
                # Mapper resolution (account-style)
                # -------------------------
                item_ids = [i.id for i in items]
                mapper_group = {}

                if item_ids:
                    rows = db.execute(
                        select(Mapper)
                        .where(
                            Mapper.from_id.in_(item_ids),
                            Mapper.from_type.ilike("item")
                        )
                    ).scalars().all()

                    for m in rows:
                        mapper_group.setdefault(m.from_id, {}).setdefault(
                            m.to_type.lower(), set()
                        ).add(m.to_id)

                # Resolve all mapped IDs
                resolved_all = {k: {} for k in TYPE_MODEL_MAP.keys()}

                # 1. Collect IDs per type (NO shadowing)
                ids_by_type = {}

                for item_map in mapper_group.values():
                    for to_type, id_set in item_map.items():
                        ids_by_type.setdefault(to_type, set()).update(id_set)

                # 2. Bulk fetch per type
                for to_type, ids in ids_by_type.items():
                    model = TYPE_MODEL_MAP.get(to_type)
                    if not model or not ids:
                        continue

                    rows = db.execute(
                        select(model).where(model.id.in_(ids))
                    ).scalars().all()

                    resolved_all[to_type] = {row.id: row for row in rows}


                # -------------------------
                # Build response
                # -------------------------
                response = item_pb2.ListItemResponse(
                    total=total,
                    page=page,
                    page_size=page_size,
                    total_pages=(total + page_size - 1) // page_size
                )

                for it in items:
                    pb = response.items.add()

                    # ItemResponse proto order 1–47
                    pb.id = str(it.id)
                    pb.account_id = str(it.account_id)
                    pb.category_id = str(it.category_id)
                    pb.brand_id = str(it.brand_id) if it.brand_id else ""
                    pb.address_id = str(it.address_id)
                    pb.policy_id = str(it.policy_id) if it.policy_id else ""
                    pb.name = it.name or ""
                    pb.description = it.description or ""
                    pb.unit_id = str(it.unit_id)
                    pb.currency = it.currency.name if it.currency else "GHS"
                    pb.mrp = float(it.mrp or 0)
                    pb.price = float(it.price or 0)
                    pb.cost_price = float(it.cost_price or 0.0)
                    pb.minimum_floor_price = float(it.minimum_floor_price or 0.0)
                    pb.sku = it.sku or ""
                    pb.gtin = it.gtin or ""
                    pb.stock = int(it.stock or 0)
                    pb.low_stock_threshold = int(it.low_stock_threshold or 0)
                    pb.stock_status = it.stock_status.name if it.stock_status else ""
                    pb.weight = float(it.weight or 0)
                    pb.volumetric_weight = float(it.volumetric_weight or 0.0)
                    pb.expiry_date = it.expiry_date.isoformat() if it.expiry_date else ""
                    pb.manufacturing_date = it.manufacturing_date.isoformat() if it.manufacturing_date else ""
                    pb.duration = int(it.duration or 0)
                    pb.plan_type = it.plan_type or ""
                    pb.status = it.status.name if it.status else ""
                    pb.delivery_sla = int(it.delivery_sla or 0)
                    pb.returnable = it.returnable if it.returnable is not None else False
                    pb.replaceable = it.replaceable if it.replaceable is not None else False
                    pb.qc_required = it.qc_required if it.qc_required is not None else False
                    pb.return_window = int(it.return_window or 0)
                    pb.refund_mode = it.refund_mode.name if it.refund_mode else ""
                    pb.free_shipping = it.free_shipping if it.free_shipping is not None else False
                    pb.cod_available = it.cod_available if it.cod_available is not None else False
                    pb.is_subscription = it.is_subscription if it.is_subscription is not None else False
                    pb.created_at = it.created_at.isoformat() if it.created_at else ""
                    pb.updated_at = it.updated_at.isoformat() if it.updated_at else ""
                    pb.deleted_at = it.deleted_at.isoformat() if it.deleted_at else ""
                    pb.is_active.CopyFrom(
                        BoolValue(value=it.is_active if it.is_active is not None else True)
                    )
                    if it.dimension:
                        pb.dimension.update(it.dimension)
                    if it.asset_paths:
                        pb.asset_paths.update(it.asset_paths)
                    if it.metadatas:
                        pb.metadatas.update(it.metadatas)

                    resolved = {}
                    for to_type, ids in mapper_group.get(it.id, {}).items():
                        by_id = resolved_all.get(to_type, {})
                        resolved[to_type] = [by_id[i] for i in ids if i in by_id]

                    _append_resolved_to_response(pb, resolved, db)

                return response

        except Exception as e:
            logger.exception("ListItem failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))


    async def DeleteItem(self, request, context):
        try:
            with get_sync_db_session() as db:
                item_id = uuid.UUID(request.id) if isinstance(request.id, str) else request.id
                item = db.get(Item, item_id)

                if not item:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Item not found")
                    return item_pb2.DeleteItemResponse(success=False)

                item.is_active = False
                item.deleted_at = datetime.now(timezone.utc) 

                db.commit()
                db.refresh(item)

                return item_pb2.DeleteItemResponse(success=True)

        except Exception as e:
            logger.exception("Item deletion failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return item_pb2.DeleteItemResponse(success=False)

    
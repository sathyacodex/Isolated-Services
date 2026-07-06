import json
import grpc
from generated import variant_pb2, variant_pb2_grpc, variant_options_pb2
from database import get_sync_db_session
from models import Variant, Variantoptions
from models_enum import CurrencyType, InventoryStatus, StockStatus, RefundMode
import logging
from helper import orm_to_proto
from uuid import UUID
from sqlalchemy import select, cast, String, and_, or_, func
from sqlalchemy.orm import joinedload
from google.protobuf.struct_pb2 import Struct
from google.protobuf.json_format import MessageToDict
from google.protobuf.wrappers_pb2 import BoolValue
from datetime import datetime, timezone

from sqlalchemy import select, func, cast, String, or_
from sqlalchemy.orm import joinedload



logger = logging.getLogger(__name__)


def struct_to_dict(struct_obj):
    """Convert protobuf Struct to dict safely."""
    if struct_obj and struct_obj.ListFields():
        return MessageToDict(struct_obj)
    return {}


def parse_date_string(date_str):
    """Parse ISO format date string to timezone-aware datetime."""
    if not date_str or date_str.lower() in ["null", ""]:
        return None
    try:
        dt_str = date_str.replace('Z', '+00:00')
        dt = datetime.fromisoformat(dt_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, AttributeError) as e:
        logger.warning(f"Invalid date format: {date_str}, error: {e}")
        return None


def _orm_variant_to_proto(variant_orm):
    """Build VariantResponse from a Variant ORM instance (without children)."""
    response = variant_pb2.VariantResponse(
        id=str(variant_orm.id),
        account_id=str(variant_orm.account_id) if variant_orm.account_id else "",
        parent_id=str(variant_orm.parent_id) if variant_orm.parent_id else "",
        name=str(variant_orm.name) if variant_orm.name else "",
        description=str(variant_orm.description) if variant_orm.description else "",
        created_at=variant_orm.created_at.isoformat() if variant_orm.created_at else "",
        updated_at=variant_orm.updated_at.isoformat() if variant_orm.updated_at else "",
        deleted_at=variant_orm.deleted_at.isoformat() if variant_orm.deleted_at else "",
    )
    
    if variant_orm.is_active is not None:
        response.is_active.CopyFrom(BoolValue(value=variant_orm.is_active))
    
    # Convert metadatas dict → Struct
    if variant_orm.metadatas:
        meta_struct = Struct()
        meta_struct.update(variant_orm.metadatas)
        response.metadatas.CopyFrom(meta_struct)
    
    # Include options array
    options_field = getattr(response, "options", None)
    if options_field is not None and variant_orm.options:
        for opt in variant_orm.options:
            options_field.append(_orm_option_to_proto(opt))
    
    return response


def _orm_option_to_proto(opt):
    """Build VariantoptionsResponse from a Variantoptions ORM instance."""
    dim = opt.dimension
    if isinstance(dim, str):
        try:
            dim = json.loads(dim) if dim else {}
        except (json.JSONDecodeError, ValueError):
            dim = {}
    elif dim is None:
        dim = {}
    elif not isinstance(dim, dict):
        dim = {}

    ap = opt.asset_paths
    if isinstance(ap, str):
        try:
            ap = json.loads(ap) if ap else {}
        except (json.JSONDecodeError, ValueError):
            ap = {}
    elif ap is None:
        ap = {}
    elif not isinstance(ap, dict):
        ap = {}

    resp = variant_options_pb2.VariantoptionsResponse(
        id=str(opt.id),
        variant_id=str(opt.variant_id),
        account_id=str(opt.account_id),
        name=str(opt.name) if opt.name is not None else "",
        description=str(opt.description) if opt.description is not None else "",
        unit_id=str(opt.unit_id) if opt.unit_id else "",
        currency=opt.currency.value if opt.currency is not None else "",
        price=float(opt.price) if opt.price is not None else 0.0,
        mrp=float(opt.mrp) if opt.mrp is not None else 0.0,
        sku=str(opt.sku) if opt.sku is not None else "",
        gtin=str(opt.gtin) if opt.gtin is not None else "",
        stock=int(opt.stock) if opt.stock is not None else 0,
        weight=float(opt.weight) if opt.weight is not None else 0.0,
        created_at=opt.created_at.isoformat() if opt.created_at else "",
        updated_at=opt.updated_at.isoformat() if opt.updated_at else "",
        deleted_at=opt.deleted_at.isoformat() if opt.deleted_at else "",
        expiry_date=opt.expiry_date.isoformat() if opt.expiry_date else "",
        manufacturing_date=opt.manufacturing_date.isoformat() if opt.manufacturing_date else "",
        duration=int(opt.duration) if opt.duration is not None else 0,
        status=opt.status.name if getattr(opt, "status", None) else "",
        low_stock_threshold=int(opt.low_stock_threshold) if getattr(opt, "low_stock_threshold", None) is not None else 0,
        stock_status=opt.stock_status.name if getattr(opt, "stock_status", None) else "",
        volumetric_weight=float(opt.volumetric_weight) if getattr(opt, "volumetric_weight", None) is not None else 0.0,
        delivery_sla=int(opt.delivery_sla) if getattr(opt, "delivery_sla", None) is not None else 0,
        returnable=bool(opt.returnable) if opt.returnable is not None else False,
        replaceable=bool(opt.replaceable) if opt.replaceable is not None else False,
        qc_required=bool(opt.qc_required) if opt.qc_required is not None else False,
        return_window=int(opt.return_window) if getattr(opt, "return_window", None) is not None else 0,
        refund_mode=opt.refund_mode.name if getattr(opt, "refund_mode", None) else "",
        free_shipping=bool(opt.free_shipping) if opt.free_shipping is not None else False,
        cod_available=bool(opt.cod_available) if opt.cod_available is not None else False,
        is_subscription=bool(opt.is_subscription) if opt.is_subscription is not None else False,
        cost_price=float(opt.cost_price) if getattr(opt, "cost_price", None) is not None else 0.0,
        minimum_floor_price=float(opt.minimum_floor_price) if getattr(opt, "minimum_floor_price", None) is not None else 0.0,
    )
    if opt.is_active is not None:
        resp.is_active.CopyFrom(BoolValue(value=opt.is_active))
    if dim:
        s = Struct()
        s.update(dim)
        resp.dimension.CopyFrom(s)
    if ap:
        s = Struct()
        s.update(ap)
        resp.asset_paths.CopyFrom(s)
    if opt.metadatas:
        s = Struct()
        s.update(opt.metadatas)
        resp.metadatas.CopyFrom(s)
    return resp


def _apply_option_update(existing, opt):
    """Apply UpdateVariantoptionsRequest fields to an existing Variantoptions ORM."""
    if getattr(opt, "name", None):
        existing.name = opt.name
    if getattr(opt, "description", None):
        existing.description = opt.description
    if getattr(opt, "account_id", None):
        existing.account_id = UUID(opt.account_id)
    if getattr(opt, "unit_id", None):
        existing.unit_id = UUID(opt.unit_id)
    if getattr(opt, "currency", None):
        currency_str = (opt.currency or "").strip().upper()
        if currency_str and currency_str in CurrencyType.__members__:
            existing.currency = CurrencyType[currency_str]
    if getattr(opt, "price", 0.0) != 0.0:
        existing.price = float(opt.price)
    if getattr(opt, "mrp", 0.0) != 0.0:
        existing.mrp = float(opt.mrp)
    if getattr(opt, "sku", None) is not None:
        existing.sku = opt.sku or None
    if getattr(opt, "gtin", None) is not None:
        existing.gtin = opt.gtin or None
    if getattr(opt, "stock", 0) != 0:
        existing.stock = int(opt.stock)
    if getattr(opt, "weight", 0.0) != 0.0:
        existing.weight = float(opt.weight)
    if getattr(opt, "duration", 0) != 0:
        existing.duration = int(opt.duration)
    if getattr(opt, "HasField", lambda _: False)("is_active"):
        existing.is_active = opt.is_active.value
    deleted_at_val = getattr(opt, "deleted_at", None)
    if deleted_at_val:
        if deleted_at_val.lower() in ["null", ""]:
            existing.deleted_at = None
        else:
            try:
                dt_str = opt.deleted_at.replace("Z", "+00:00")
                dt = datetime.fromisoformat(dt_str)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                existing.deleted_at = dt
            except (ValueError, AttributeError):
                pass
    expiry_val = getattr(opt, "expiry_date", None)
    if expiry_val:
        if expiry_val.lower() in ["null", ""]:
            existing.expiry_date = None
        else:
            existing.expiry_date = parse_date_string(expiry_val)
    mfg_val = getattr(opt, "manufacturing_date", None)
    if mfg_val:
        if mfg_val.lower() in ["null", ""]:
            existing.manufacturing_date = None
        else:
            existing.manufacturing_date = parse_date_string(mfg_val)
    if getattr(opt, "dimension", None) is not None:
        existing.dimension = struct_to_dict(opt.dimension) or None
    if getattr(opt, "asset_paths", None) is not None:
        existing.asset_paths = struct_to_dict(opt.asset_paths) or None
    if getattr(opt, "metadatas", None) is not None:
        new_meta = struct_to_dict(opt.metadatas)
        if new_meta:
            current = existing.metadatas or {}
            current.update(new_meta)
            existing.metadatas = current
    if getattr(opt, "status", None):
        try:
            existing.status = InventoryStatus[opt.status.upper()]
        except KeyError:
            logger.warning("Invalid status: %s", opt.status)
    if getattr(opt, "low_stock_threshold", None) is not None:
        existing.low_stock_threshold = opt.low_stock_threshold
    if getattr(opt, "stock_status", None):
        try:
            existing.stock_status = StockStatus[opt.stock_status.upper()]
        except KeyError:
            logger.warning("Invalid stock_status: %s", opt.stock_status)
    if getattr(opt, "volumetric_weight", None) is not None:
        existing.volumetric_weight = float(opt.volumetric_weight)
    if getattr(opt, "delivery_sla", None) is not None:
        existing.delivery_sla = opt.delivery_sla
    if getattr(opt, "returnable", None) is not None:
        existing.returnable = opt.returnable
    if getattr(opt, "replaceable", None) is not None:
        existing.replaceable = opt.replaceable
    if getattr(opt, "qc_required", None) is not None:
        existing.qc_required = opt.qc_required
    if getattr(opt, "return_window", None) is not None:
        existing.return_window = opt.return_window
    if getattr(opt, "refund_mode", None):
        try:
            existing.refund_mode = RefundMode[opt.refund_mode.upper()]
        except KeyError:
            logger.warning("Invalid refund_mode: %s", opt.refund_mode)
    if getattr(opt, "free_shipping", None) is not None:
        existing.free_shipping = opt.free_shipping
    if getattr(opt, "cod_available", None) is not None:
        existing.cod_available = opt.cod_available
    if getattr(opt, "is_subscription", None) is not None:
        existing.is_subscription = opt.is_subscription
    if getattr(opt, "cost_price", None) is not None:
        existing.cost_price = float(opt.cost_price)
    if getattr(opt, "minimum_floor_price", None) is not None:
        existing.minimum_floor_price = float(opt.minimum_floor_price)


def _build_variant_option_data(opt, variant_id, account_id):
    """Build attribute_data for a Variantoptions row from CreateVariantOptionInput or similar."""

    metadatas_dict = struct_to_dict(opt.metadatas) if opt.metadatas else {}
    asset_paths_dict = struct_to_dict(opt.asset_paths) if opt.asset_paths else {}
    dimension_dict = struct_to_dict(opt.dimension) if opt.dimension else {}
    currency_str = (opt.currency or "").strip().upper()
    currency = CurrencyType[currency_str] if currency_str and currency_str in CurrencyType.__members__ else None
    status_enum = None
    if getattr(opt, "status", None):
        try:
            status_enum = InventoryStatus[opt.status.upper()]
        except KeyError:
            pass
    stock_status_enum = None
    if getattr(opt, "stock_status", None):
        try:
            stock_status_enum = StockStatus[opt.stock_status.upper()]
        except KeyError:
            pass
    refund_mode_enum = None
    if getattr(opt, "refund_mode", None):
        try:
            refund_mode_enum = RefundMode[opt.refund_mode.upper()]
        except KeyError:
            pass
    return {
        "variant_id": variant_id,
        "account_id": account_id,
        "name": opt.name or None,
        "description": getattr(opt, "description", None) or "",
        "unit_id": UUID(opt.unit_id) if opt.unit_id else None,
        "currency": currency,
        "price": float(getattr(opt, "price", 0.0)) if getattr(opt, "price", 0.0) != 0.0 else None,
        "mrp": float(getattr(opt, "mrp", 0.0)),
        "sku": getattr(opt, "sku", None),
        "gtin": getattr(opt, "gtin", None),
        "stock": int(getattr(opt, "stock", 0)) if getattr(opt, "stock", 0) != 0 else None,
        "weight": float(getattr(opt, "weight", 0.0)) if getattr(opt, "weight", 0.0) != 0.0 else None,
        "dimension": dimension_dict,
        "asset_paths": asset_paths_dict,
        "metadatas": metadatas_dict,
        "expiry_date": parse_date_string(getattr(opt, "expiry_date", None)),
        "manufacturing_date": parse_date_string(getattr(opt, "manufacturing_date", None)),
        "duration": int(getattr(opt, "duration", 0)) if getattr(opt, "duration", 0) != 0 else None,
        "status": status_enum,
        "low_stock_threshold": getattr(opt, "low_stock_threshold", None),
        "stock_status": stock_status_enum,
        "volumetric_weight": float(getattr(opt, "volumetric_weight", 0)) or None,
        "delivery_sla": getattr(opt, "delivery_sla", None),
        "returnable": getattr(opt, "returnable", False),
        "replaceable": getattr(opt, "replaceable", False),
        "qc_required": getattr(opt, "qc_required", False),
        "return_window": getattr(opt, "return_window", None),
        "refund_mode": refund_mode_enum,
        "free_shipping": getattr(opt, "free_shipping", False),
        "cod_available": getattr(opt, "cod_available", False),
        "is_subscription": getattr(opt, "is_subscription", False),
        "cost_price": float(getattr(opt, "cost_price", 0)) or None,
        "minimum_floor_price": float(getattr(opt, "minimum_floor_price", 0)) or None,
    }


class VariantService(variant_pb2_grpc.VariantServiceServicer):

         
    async def CreateVariant(self, request, context):
        """Create variant with optional variant_options in one request."""
        try:
            # --- Convert Struct → dict ---
            metadatas_dict = struct_to_dict(request.metadatas) if request.metadatas else {}
            account_id = UUID(request.account_id) if request.account_id else None

            variant_options_request = getattr(request, "variant_options", []) or []

            attribute_data = {
                "account_id": UUID(request.account_id) if request.account_id else None,
                "parent_id": UUID(request.parent_id) if getattr(request, "parent_id", None) else None,
                "name": request.name,
                "description": request.description,
                "metadatas": metadatas_dict if metadatas_dict else None
            }

            with get_sync_db_session() as db:
                variant = Variant(**attribute_data)
                db.add(variant)
                db.flush()

                logger.info(f"variant id_______________________: {variant.id}")

                variant_options = variant_options_request
                for opt in variant_options:
                    try:
                        option_data = _build_variant_option_data(opt, variant.id, account_id)
                        # Skip if required fields missing (name, unit_id, currency, mrp per model)
                        if not option_data.get("name") or option_data.get("unit_id") is None or option_data.get("currency") is None:
                            logger.warning(f"CreateVariant: skipping option missing required name/unit_id/currency: {option_data}")
                            continue

                        db.add(Variantoptions(**option_data))

                    except Exception as opt_e:
                        logger.warning("CreateVariant: skip one variant option: %s", opt_e)

                db.commit()
                db.refresh(variant)

                response = variant_pb2.VariantResponse(
                    id=str(variant.id),
                    account_id=str(variant.account_id) if variant.account_id else None,
                    parent_id=str(variant.parent_id) if variant.parent_id else None,
                    name=str(variant.name) if variant.name else None,
                    description=str(variant.description) if variant.description else None,
                    created_at=variant.created_at.isoformat() if variant.created_at else None,
                    updated_at=variant.updated_at.isoformat() if variant.updated_at else None,
                )

                if variant.is_active is not None:
                    response.is_active.CopyFrom(BoolValue(value=variant.is_active))

                if variant.metadatas:
                    struct_obj = Struct()
                    struct_obj.update(variant.metadatas)
                    response.metadatas.CopyFrom(struct_obj)

                options_field = getattr(response, "options", None)
                # if options_field is None:
                #     options_field = getattr(response, "variant_options", None)

                if options_field is not None:
                    created_opts = db.query(Variantoptions).filter(Variantoptions.variant_id == variant.id).all()
                    
                    for opt in created_opts:
                        options_field.append(_orm_option_to_proto(opt))

            return response

        except Exception as e:
            logger.exception("Variant creation failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return variant_pb2.VariantResponse()
        
    async def GetVarinat(self, request, context):
        """Get a single variant by ID with its variant_options."""
        try:
            if not request.id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required")
                return variant_pb2.VariantResponse()

            with get_sync_db_session() as db:
                variant = (
                    db.query(Variant)
                    .options(joinedload(Variant.options))
                    .filter(Variant.id == UUID(request.id))
                    .first()
                )

                if not variant:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("Variant not found")
                    return variant_pb2.VariantResponse()

                # Build response
                response = variant_pb2.VariantResponse(
                    id=str(variant.id),
                    account_id=str(variant.account_id) if variant.account_id else None,
                    parent_id=str(variant.parent_id) if variant.parent_id else None,
                    name=str(variant.name) if variant.name else None,
                    description=str(variant.description) if variant.description else None,
                    created_at=variant.created_at.isoformat() if variant.created_at else None,
                    updated_at=variant.updated_at.isoformat() if variant.updated_at else None,
                    deleted_at=variant.deleted_at.isoformat() if variant.deleted_at else None,
                )

                if variant.is_active is not None:
                    response.is_active.CopyFrom(
                        BoolValue(value=variant.is_active))

                # Convert metadatas dict → Struct
                if variant.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(variant.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

                options_field = getattr(response, "options", None)

                if options_field is not None:
                    # Use relationship if loaded; otherwise query variant_options by variant_id
                    opts = list(variant.options) if variant.options else []
                    if not opts:
                        opts = db.query(Variantoptions).filter(Variantoptions.variant_id == variant.id).all()
                    for opt in opts:
                        options_field.append(_orm_option_to_proto(opt))

                return response

        except Exception as e:
            logger.exception("Get variant failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return variant_pb2.VariantResponse()
        
    
    async def UpdateVariant(self, request, context):
        """Update Variant with full metadata support."""
        try:
            variant_id = request.id
            if not variant_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required for update")
                return variant_pb2.VariantResponse()


            with get_sync_db_session() as db:
                # Fetch object with options for response
                variant = (
                    db.query(Variant)
                    .options(joinedload(Variant.options))
                    .filter(Variant.id == UUID(variant_id))
                    .first()
                )

                if not variant:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("variant not found")
                    return variant_pb2.VariantResponse()

                # ---------------------------
                # Update scalar fields
                # ---------------------------
                if request.account_id:
                    variant.account_id = UUID(request.account_id)

                if getattr(request, "parent_id", None) is not None:
                    # Handle both UUID string and null/empty string
                    if request.parent_id and request.parent_id.strip():
                        variant.parent_id = UUID(request.parent_id)
                    else:
                        variant.parent_id = None

                if request.name:
                    variant.name = request.name

                if request.description:
                    variant.description = request.description

                if request.HasField("is_active"):
                    variant.is_active = request.is_active.value

                # ---------------------------
                # Deleted At (for soft delete/restore)
                # ---------------------------
                if request.deleted_at:
                    if request.deleted_at.lower() in ["null", ""]:
                        variant.deleted_at = None
                    else:
                        try:
                            # Parse ISO format string and ensure timezone-aware datetime
                            dt_str = request.deleted_at.replace('Z', '+00:00')
                            dt = datetime.fromisoformat(dt_str)
                            # Ensure timezone-aware (if naive, assume UTC)
                            if dt.tzinfo is None:
                                dt = dt.replace(tzinfo=timezone.utc)
                            variant.deleted_at = dt
                        except (ValueError, AttributeError) as e:
                            logger.warning(f"Invalid deleted_at format: {request.deleted_at}, error: {e}")

                # ---------------------------
                # Metadatas (merge allowed)
                # ---------------------------
                if request.metadatas is not None:
                    new_meta = struct_to_dict(request.metadatas)
                    if new_meta:
                        current_meta = variant.metadatas or {}
                        current_meta.update(new_meta)
                        variant.metadatas = current_meta

                # ---------------------------
                # Variant options: id present = update existing; no id = create new
                # ---------------------------
                variant_options_request = getattr(request, "variant_options", []) or []
                fallback_account_id = request.account_id or ""
                for opt in variant_options_request:
                    opt_id = (getattr(opt, "id", None) or "").strip()
                    if opt_id:
                        try:
                            existing_opt = (
                                db.query(Variantoptions)
                                .filter(
                                    Variantoptions.id == UUID(opt_id),
                                    Variantoptions.variant_id == variant.id,
                                )
                                .first()
                            )
                            if existing_opt:
                                _apply_option_update(existing_opt, opt)

                        except (ValueError, TypeError):
                            logger.warning("UpdateVariant: invalid option id=%s", opt_id)
                    else:
                        # No id: create new option for this variant
                        try:
                            option_data = _build_variant_option_data(opt, variant.id, fallback_account_id)

                            if not option_data.get("name") or option_data.get("unit_id") is None or option_data.get("currency") is None:
                                logger.warning("UpdateVariant: skipping new option missing required name/unit_id/currency")
                                continue

                            db.add(Variantoptions(**option_data))
                        except Exception as opt_e:
                            logger.warning("UpdateVariant: skip creating option: %s", opt_e)

                db.commit()
                db.refresh(variant)

                # ---------------------------
                # ORM → Proto
                # ---------------------------
                response = variant_pb2.VariantResponse(
                    id=str(variant.id),
                    account_id=str(variant.account_id) if variant.account_id else None,
                    parent_id=str(variant.parent_id) if variant.parent_id else None,
                    name=str(variant.name) if variant.name else "",
                    description=str(variant.description) if variant.description else None,
                    created_at=variant.created_at.isoformat() if variant.created_at else None,
                    updated_at=variant.updated_at.isoformat() if variant.updated_at else None,
                    deleted_at=variant.deleted_at.isoformat() if variant.deleted_at else None,
                )

                if variant.is_active is not None:
                    response.is_active.CopyFrom(
                        BoolValue(value=variant.is_active))
                    
                # Convert metadatas dict → Struct
                if variant.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(variant.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

                # Include options array (same shape as Get/Create)
                options_field = getattr(response, "options", None)

                if options_field is not None:
                    opts = list(variant.options) if variant.options else []
                    if not opts:
                        opts = db.query(Variantoptions).filter(Variantoptions.variant_id == variant.id).all()
                    for opt in opts:
                        options_field.append(_orm_option_to_proto(opt))

                return response

        except Exception as e:
            logger.exception("Variant update failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return variant_pb2.VariantResponse()



    async def ListVariant(self, request, context):
        try:
            page = max(request.page, 1)
            limit = max(request.page_size, 20)
            offset = (page - 1) * limit

            with get_sync_db_session() as db:

                # --------------------------------------------
                # 1️⃣ BASE QUERY (Parent Variants Only)
                # --------------------------------------------
                query = (
                    select(Variant)
                    .options(joinedload(Variant.options))
                    .where(Variant.parent_id.is_(None))
                    .order_by(Variant.created_at.desc())
                )

                # --------------------------------------------
                # 2️⃣ SEARCH (ILIKE)
                # --------------------------------------------
                if request.search_key and request.search_key.fields:
                    search_filters = []

                    for key, value in request.search_key.fields.items():
                        if not hasattr(Variant, key):
                            continue

                        column = getattr(Variant, key)

                        if key in ["id", "account_id"]:
                            try:
                                search_filters.append(column == UUID(value))
                            except Exception:
                                continue
                        else:
                            search_filters.append(
                                cast(column, String).ilike(f"%{value}%")
                            )

                    if search_filters:
                        query = query.where(or_(*search_filters))

                # --------------------------------------------
                # 3️⃣ EXACT FILTERS
                # --------------------------------------------
                if request.filter and request.filter.fields:
                    for key, value in request.filter.fields.items():
                        if not hasattr(Variant, key):
                            continue

                        column = getattr(Variant, key)

                        if key in ["id", "account_id"]:
                            try:
                                query = query.where(column == UUID(value))
                            except Exception:
                                continue
                        else:
                            query = query.where(column == value)

                # --------------------------------------------
                # 4️⃣ TOTAL COUNT
                # --------------------------------------------
                total_count = db.scalar(
                    select(func.count()).select_from(query.subquery())
                )

                # --------------------------------------------
                # 5️⃣ PAGINATION
                # --------------------------------------------
                query = query.offset(offset).limit(limit)

                result = db.execute(query)
                parents = result.scalars().unique().all()

                parent_ids = [p.id for p in parents]

                # --------------------------------------------
                # 6️⃣ FETCH CHILD VARIANTS
                # --------------------------------------------
                children = []
                if parent_ids:
                    child_query = (
                        select(Variant)
                        .options(joinedload(Variant.options))
                        .where(Variant.parent_id.in_(parent_ids))
                        .order_by(Variant.created_at.desc())
                    )

                    child_result = db.execute(child_query)
                    children = child_result.unique().scalars().all()

                # Group children (already sorted by created_at desc from query)
                children_map = {}
                for child in children:
                    children_map.setdefault(child.parent_id, []).append(child)

                # --------------------------------------------
                # 7️⃣ BUILD RESPONSE
                # --------------------------------------------
                variant_list = []

                # Parents are already sorted by created_at desc from query
                for parent in parents:
                    parent_proto = _orm_variant_to_proto(parent)

                    # Children are already sorted by created_at desc from query
                    for child in children_map.get(parent.id, []):
                        child_proto = _orm_variant_to_proto(child)
                        parent_proto.child_variants.append(child_proto)

                    variant_list.append(parent_proto)

                # --------------------------------------------
                # 8️⃣ RETURN
                # --------------------------------------------
                total_pages = (total_count + limit - 1) // limit if limit > 0 else 0
                
                response = variant_pb2.ListVariantResponse()
                response.total = total_count
                response.page = page
                response.page_size = limit
                response.total_pages = total_pages
                
                for variant_proto in variant_list:
                    response.items.append(variant_proto)
                
                return response

        except Exception as e:
            logger.error(f"Error in ListVariant: {str(e)}")
            import traceback
            traceback.print_exc()
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            error_page = getattr(request, "page", 1) if getattr(request, "page", 0) > 0 else 1
            error_page_size = getattr(request, "page_size", 10) if getattr(request, "page_size", 0) > 0 else 10
            return variant_pb2.ListVariantResponse(
                items=[],
                total=0,
                page=error_page,
                page_size=error_page_size,
                total_pages=0,
            )

    
    async def DeleteVariant(self, request, context):
        """Delete a variant by ID."""
        try:
            variant_id = request.id

            if not variant_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("id is required")
                return variant_pb2.DeleteVariantResponse(success=False)

            # DB Operations
            with get_sync_db_session() as db:
                variant = (
                    db.query(Variant)
                    .filter(Variant.id == UUID(variant_id))
                    .first()
                )

                if not variant:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("variant id not found")
                    return variant_pb2.DeleteVariantResponse(success=False)

                
                db.delete(variant)
                db.commit()

            # Success response
            return variant_pb2.DeleteVariantResponse(success=True)

        except Exception as e:
            logger.exception("Variant deletion failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return variant_pb2.DeleteVariantResponse(success=False)

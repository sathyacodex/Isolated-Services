import json
import grpc
from generated import variant_options_pb2, variant_options_pb2_grpc
from database import get_sync_db_session
from models import Variantoptions
from models_enum import InventoryStatus, StockStatus, RefundMode
import logging
from helper import orm_to_proto
from uuid import UUID
import math
from sqlalchemy import select, cast, String, and_, or_, func, Boolean
from google.protobuf.struct_pb2 import Struct
from google.protobuf.json_format import MessageToDict
from google.protobuf.wrappers_pb2 import BoolValue
from datetime import datetime, timezone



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


class VariantoptionsService(variant_options_pb2_grpc.VariantoptionsServiceServicer):

         
    async def CreateVariantoptions(self, request, context):
        """Create variant_options with metadatas, asset_paths, and dimension (JSONB) support."""
        try:
            print("Request received:", request)

            # --- Convert Struct → dict for metadatas ---
            metadatas_dict = struct_to_dict(request.metadatas) if request.metadatas else {}
            
            # --- Convert Struct → dict for asset_paths ---
            asset_paths_dict = struct_to_dict(request.asset_paths) if request.asset_paths else {}
            
            # --- Convert Struct → dict for dimension ---
            dimension_dict = struct_to_dict(request.dimension) if request.dimension else {}

            status_enum = None
            if getattr(request, "status", None):
                try:
                    status_enum = InventoryStatus[request.status.upper()]
                except KeyError:
                    logger.warning("Invalid status: %s", request.status)
            stock_status_enum = None
            if getattr(request, "stock_status", None):
                try:
                    stock_status_enum = StockStatus[request.stock_status.upper()]
                except KeyError:
                    logger.warning("Invalid stock_status: %s", request.stock_status)
            refund_mode_enum = None
            if getattr(request, "refund_mode", None):
                try:
                    refund_mode_enum = RefundMode[request.refund_mode.upper()]
                except KeyError:
                    logger.warning("Invalid refund_mode: %s", request.refund_mode)

            attribute_data = {
                "variant_id": UUID(request.variant_id) if request.variant_id else None,
                "account_id": UUID(request.account_id) if request.account_id else None,
                "name": request.name,
                "description": request.description if request.description else "",
                "unit_id": UUID(request.unit_id) if request.unit_id else None,
                "currency": request.currency if request.currency else None,
                "price": float(request.price) if request.price != 0.0 else None,
                "mrp": float(request.mrp),
                "sku": request.sku if request.sku else None,
                "gtin": request.gtin if request.gtin else None,
                "stock": int(request.stock) if request.stock != 0 else None,
                "weight": float(request.weight) if request.weight != 0.0 else None,
                "dimension": dimension_dict if dimension_dict else None,
                "asset_paths": asset_paths_dict if asset_paths_dict else None,
                "metadatas": metadatas_dict if metadatas_dict else None,
                "expiry_date": parse_date_string(request.expiry_date) if request.expiry_date else None,
                "manufacturing_date": parse_date_string(request.manufacturing_date) if request.manufacturing_date else None,
                "duration": int(request.duration) if request.duration != 0 else None,
                "status": status_enum,
                "low_stock_threshold": getattr(request, "low_stock_threshold", None),
                "stock_status": stock_status_enum,
                "volumetric_weight": float(getattr(request, "volumetric_weight", 0)) or None,
                "delivery_sla": getattr(request, "delivery_sla", None),
                "returnable": getattr(request, "returnable", False),
                "replaceable": getattr(request, "replaceable", False),
                "qc_required": getattr(request, "qc_required", False),
                "return_window": getattr(request, "return_window", None),
                "refund_mode": refund_mode_enum,
                "free_shipping": getattr(request, "free_shipping", False),
                "cod_available": getattr(request, "cod_available", False),
                "is_subscription": getattr(request, "is_subscription", False),
                "cost_price": float(getattr(request, "cost_price", 0)) or None,
                "minimum_floor_price": float(getattr(request, "minimum_floor_price", 0)) or None,
            }

            with get_sync_db_session() as db:
                new_attr = Variantoptions(**attribute_data)

                db.add(new_attr)
                db.commit()
                db.refresh(new_attr)

                # ---- Build minimal response for create (only essential fields) ----
                # response = variant_options_pb2.CreateVariantoptionsResponse(
                #     id=str(new_attr.id),
                #     variant_id=str(new_attr.variant_id),
                #     name=str(new_attr.name) if new_attr.name else "",
                #     created_at=new_attr.created_at.isoformat() if new_attr.created_at else ""
                # )
  
                response = variant_options_pb2.VariantoptionsResponse(
                    id=str(new_attr.id),
                    variant_id=str(new_attr.variant_id),
                    account_id=str(new_attr.account_id) if new_attr.account_id else "",
                    name=str(new_attr.name) if new_attr.name else "",
                    description=str(new_attr.description) if new_attr.description else "",
                    unit_id=str(new_attr.unit_id) if new_attr.unit_id else "",
                    currency=new_attr.currency.value if new_attr.currency else "",
                    price=float(new_attr.price) if new_attr.price is not None else 0.0,
                    mrp=float(new_attr.mrp) if new_attr.mrp is not None else 0.0,
                    sku=str(new_attr.sku) if new_attr.sku else "",
                    gtin=str(new_attr.gtin) if new_attr.gtin else "",
                    stock=int(new_attr.stock) if new_attr.stock is not None else 0,
                    weight=float(new_attr.weight) if new_attr.weight is not None else 0.0,
                    created_at=new_attr.created_at.isoformat() if new_attr.created_at else "",
                    updated_at=new_attr.updated_at.isoformat() if new_attr.updated_at else "",
                    deleted_at=new_attr.deleted_at.isoformat() if new_attr.deleted_at else "",
                    expiry_date=new_attr.expiry_date.isoformat() if new_attr.expiry_date else "",
                    manufacturing_date=new_attr.manufacturing_date.isoformat() if new_attr.manufacturing_date else "",
                    duration=int(new_attr.duration) if new_attr.duration is not None else 0,
                    status=new_attr.status.name if getattr(new_attr, "status", None) else "",
                    low_stock_threshold=int(new_attr.low_stock_threshold) if getattr(new_attr, "low_stock_threshold", None) is not None else 0,
                    stock_status=new_attr.stock_status.name if getattr(new_attr, "stock_status", None) else "",
                    volumetric_weight=float(new_attr.volumetric_weight) if getattr(new_attr, "volumetric_weight", None) is not None else 0.0,
                    delivery_sla=int(new_attr.delivery_sla) if getattr(new_attr, "delivery_sla", None) is not None else 0,
                    returnable=bool(new_attr.returnable) if new_attr.returnable is not None else False,
                    replaceable=bool(new_attr.replaceable) if new_attr.replaceable is not None else False,
                    qc_required=bool(new_attr.qc_required) if new_attr.qc_required is not None else False,
                    return_window=int(new_attr.return_window) if getattr(new_attr, "return_window", None) is not None else 0,
                    refund_mode=new_attr.refund_mode.name if getattr(new_attr, "refund_mode", None) else "",
                    free_shipping=bool(new_attr.free_shipping) if new_attr.free_shipping is not None else False,
                    cod_available=bool(new_attr.cod_available) if new_attr.cod_available is not None else False,
                    is_subscription=bool(new_attr.is_subscription) if new_attr.is_subscription is not None else False,
                    cost_price=float(new_attr.cost_price) if getattr(new_attr, "cost_price", None) is not None else 0.0,
                    minimum_floor_price=float(new_attr.minimum_floor_price) if getattr(new_attr, "minimum_floor_price", None) is not None else 0.0,
                )
                
                if new_attr.is_active is not None:
                    response.is_active.CopyFrom(
                        BoolValue(value=new_attr.is_active))

                # Convert dimension dict → Struct
                if new_attr.dimension:
                    dimension_struct = Struct()
                    dimension_struct.update(new_attr.dimension)
                    response.dimension.CopyFrom(dimension_struct)

                # Convert asset_paths dict → Struct
                if new_attr.asset_paths:
                    asset_struct = Struct()
                    asset_struct.update(new_attr.asset_paths)
                    response.asset_paths.CopyFrom(asset_struct)

                # Convert metadatas dict → Struct
                if new_attr.metadatas:
                    struct_obj = Struct()
                    struct_obj.update(new_attr.metadatas)
                    response.metadatas.CopyFrom(struct_obj)
        
            return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            import traceback
            traceback.print_exc()
            return variant_options_pb2.CreateVariantoptionsResponse()     
        
    async def UpdateVariantoptions(self, request, context):
        """Update Variant Option (router already merged asset_path)."""
        try:

            attr_id = request.id
            if not attr_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required for update")
                return variant_options_pb2.VariantoptionsResponse()

            logger.info(f"Update request received for variant_option id: {attr_id}")

            with get_sync_db_session() as db:
                custom_attr = (
                    db.query(Variantoptions)
                    .filter(Variantoptions.id == UUID(attr_id))
                    .first()
                )

                if not custom_attr:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("variant_options not found")
                    return variant_options_pb2.VariantoptionsResponse()

                # ---------------------------
                # Update scalar fields
                # ---------------------------
                if request.name:
                    custom_attr.name = request.name

                if request.description:
                    custom_attr.description = request.description

                if request.variant_id:
                    custom_attr.variant_id = UUID(request.variant_id)

                if request.account_id:
                    custom_attr.account_id = UUID(request.account_id)

                if request.unit_id:
                    custom_attr.unit_id = UUID(request.unit_id)

                if request.currency:
                    custom_attr.currency = request.currency

                if request.price != 0.0:
                    custom_attr.price = float(request.price)

                if request.mrp != 0.0:
                    custom_attr.mrp = float(request.mrp)

                if request.sku:
                    custom_attr.sku = request.sku

                if request.gtin:
                    custom_attr.gtin = request.gtin

                if request.stock != 0:
                    custom_attr.stock = int(request.stock)

                if request.weight != 0.0:
                    custom_attr.weight = float(request.weight)

                if request.duration != 0:
                    custom_attr.duration = int(request.duration)

                if getattr(request, "status", None):
                    try:
                        custom_attr.status = InventoryStatus[request.status.upper()]
                    except KeyError:
                        logger.warning("Invalid status: %s", request.status)
                if getattr(request, "low_stock_threshold", None) is not None:
                    custom_attr.low_stock_threshold = request.low_stock_threshold
                if getattr(request, "stock_status", None):
                    try:
                        custom_attr.stock_status = StockStatus[request.stock_status.upper()]
                    except KeyError:
                        logger.warning("Invalid stock_status: %s", request.stock_status)
                if getattr(request, "volumetric_weight", None) is not None:
                    custom_attr.volumetric_weight = float(request.volumetric_weight)
                if getattr(request, "delivery_sla", None) is not None:
                    custom_attr.delivery_sla = request.delivery_sla
                if getattr(request, "returnable", None) is not None:
                    custom_attr.returnable = request.returnable
                if getattr(request, "replaceable", None) is not None:
                    custom_attr.replaceable = request.replaceable
                if getattr(request, "qc_required", None) is not None:
                    custom_attr.qc_required = request.qc_required
                if getattr(request, "return_window", None) is not None:
                    custom_attr.return_window = request.return_window
                if getattr(request, "refund_mode", None):
                    try:
                        custom_attr.refund_mode = RefundMode[request.refund_mode.upper()]
                    except KeyError:
                        logger.warning("Invalid refund_mode: %s", request.refund_mode)
                if getattr(request, "free_shipping", None) is not None:
                    custom_attr.free_shipping = request.free_shipping
                if getattr(request, "cod_available", None) is not None:
                    custom_attr.cod_available = request.cod_available
                if getattr(request, "is_subscription", None) is not None:
                    custom_attr.is_subscription = request.is_subscription
                if getattr(request, "cost_price", None) is not None:
                    custom_attr.cost_price = float(request.cost_price)
                if getattr(request, "minimum_floor_price", None) is not None:
                    custom_attr.minimum_floor_price = float(request.minimum_floor_price)

                # ---------------------------
                # Expiry Date
                # ---------------------------
                if request.expiry_date:
                    if request.expiry_date.lower() in ["null", ""]:
                        custom_attr.expiry_date = None
                    else:
                        parsed_date = parse_date_string(request.expiry_date)
                        custom_attr.expiry_date = parsed_date

                # ---------------------------
                # Manufacturing Date
                # ---------------------------
                if request.manufacturing_date:
                    if request.manufacturing_date.lower() in ["null", ""]:
                        custom_attr.manufacturing_date = None
                    else:
                        parsed_date = parse_date_string(request.manufacturing_date)
                        custom_attr.manufacturing_date = parsed_date

                if request.HasField("is_active"):
                    custom_attr.is_active = request.is_active.value

                # ---------------------------
                # Deleted At (for soft delete/restore)
                # ---------------------------
                if request.deleted_at:
                    if request.deleted_at.lower() in ["null", ""]:
                        custom_attr.deleted_at = None
                    else:
                        try:
                            # Parse ISO format string and ensure timezone-aware datetime
                            dt_str = request.deleted_at.replace('Z', '+00:00')
                            dt = datetime.fromisoformat(dt_str)
                            # Ensure timezone-aware (if naive, assume UTC)
                            if dt.tzinfo is None:
                                dt = dt.replace(tzinfo=timezone.utc)
                            custom_attr.deleted_at = dt
                        except (ValueError, AttributeError) as e:
                            logger.warning(f"Invalid deleted_at format: {request.deleted_at}, error: {e}")

                # ---------------------------
                # Dimension (REPLACE ONLY)
                # ---------------------------
                if request.dimension is not None:
                    new_dimension = struct_to_dict(request.dimension)
                    custom_attr.dimension = new_dimension or None
                    logger.info(f"Replaced dimension in DB: {custom_attr.dimension}")

                # ---------------------------
                # Asset Paths (REPLACE ONLY)
                # ---------------------------
                if request.asset_paths is not None:
                    new_asset_paths = struct_to_dict(request.asset_paths)
                    custom_attr.asset_paths = new_asset_paths or None
                    logger.info(f"Replaced asset_paths in DB: {custom_attr.asset_paths}")

                # ---------------------------
                # Metadatas (merge allowed)
                # ---------------------------
                if request.metadatas is not None:
                    new_meta = struct_to_dict(request.metadatas)
                    if new_meta:
                        current_meta = custom_attr.metadatas or {}
                        current_meta.update(new_meta)
                        custom_attr.metadatas = current_meta

                db.commit()
                db.refresh(custom_attr)

                # ---------------------------
                # ORM → Proto
                # ---------------------------
                response = variant_options_pb2.VariantoptionsResponse(
                    id=str(custom_attr.id),
                    variant_id=str(custom_attr.variant_id) if custom_attr.variant_id else "",
                    account_id=str(custom_attr.account_id) if custom_attr.account_id else "",
                    name=str(custom_attr.name) if custom_attr.name else "",
                    description=str(custom_attr.description) if custom_attr.description else "",
                    unit_id=str(custom_attr.unit_id) if custom_attr.unit_id else "",
                    currency=custom_attr.currency.value if custom_attr.currency else "",
                    price=float(custom_attr.price) if custom_attr.price is not None else 0.0,
                    mrp=float(custom_attr.mrp) if custom_attr.mrp is not None else 0.0,
                    sku=str(custom_attr.sku) if custom_attr.sku else "",
                    gtin=str(custom_attr.gtin) if custom_attr.gtin else "",
                    stock=int(custom_attr.stock) if custom_attr.stock is not None else 0,
                    weight=float(custom_attr.weight) if custom_attr.weight is not None else 0.0,
                    created_at=custom_attr.created_at.isoformat() if custom_attr.created_at else "",
                    updated_at=custom_attr.updated_at.isoformat() if custom_attr.updated_at else "",
                    deleted_at=custom_attr.deleted_at.isoformat() if custom_attr.deleted_at else "",
                    expiry_date=custom_attr.expiry_date.isoformat() if custom_attr.expiry_date else "",
                    manufacturing_date=custom_attr.manufacturing_date.isoformat() if custom_attr.manufacturing_date else "",
                    duration=int(custom_attr.duration) if custom_attr.duration is not None else 0,
                    status=custom_attr.status.name if getattr(custom_attr, "status", None) else "",
                    low_stock_threshold=int(custom_attr.low_stock_threshold) if getattr(custom_attr, "low_stock_threshold", None) is not None else 0,
                    stock_status=custom_attr.stock_status.name if getattr(custom_attr, "stock_status", None) else "",
                    volumetric_weight=float(custom_attr.volumetric_weight) if getattr(custom_attr, "volumetric_weight", None) is not None else 0.0,
                    delivery_sla=int(custom_attr.delivery_sla) if getattr(custom_attr, "delivery_sla", None) is not None else 0,
                    returnable=bool(custom_attr.returnable) if custom_attr.returnable is not None else False,
                    replaceable=bool(custom_attr.replaceable) if custom_attr.replaceable is not None else False,
                    qc_required=bool(custom_attr.qc_required) if custom_attr.qc_required is not None else False,
                    return_window=int(custom_attr.return_window) if getattr(custom_attr, "return_window", None) is not None else 0,
                    refund_mode=custom_attr.refund_mode.name if getattr(custom_attr, "refund_mode", None) else "",
                    free_shipping=bool(custom_attr.free_shipping) if custom_attr.free_shipping is not None else False,
                    cod_available=bool(custom_attr.cod_available) if custom_attr.cod_available is not None else False,
                    is_subscription=bool(custom_attr.is_subscription) if custom_attr.is_subscription is not None else False,
                    cost_price=float(custom_attr.cost_price) if getattr(custom_attr, "cost_price", None) is not None else 0.0,
                    minimum_floor_price=float(custom_attr.minimum_floor_price) if getattr(custom_attr, "minimum_floor_price", None) is not None else 0.0,
                )
                
                if custom_attr.is_active is not None:
                    response.is_active.CopyFrom(
                        BoolValue(value=custom_attr.is_active))

                # Convert dimension dict → Struct
                if custom_attr.dimension:
                    dimension_struct = Struct()
                    dimension_struct.update(custom_attr.dimension)
                    response.dimension.CopyFrom(dimension_struct)

                # Convert asset_paths dict → Struct
                if custom_attr.asset_paths:
                    asset_struct = Struct()
                    asset_struct.update(custom_attr.asset_paths)
                    response.asset_paths.CopyFrom(asset_struct)

                # Convert metadatas dict → Struct
                if custom_attr.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(custom_attr.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

                return response

        except Exception as e:
            logger.exception("Variant option update failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            logger.exception("Variant option update failed", str(e))
            return variant_options_pb2.VariantoptionsResponse()
    
    async def GetVariantoptions(self, request, context):
        """Get a single variant option by ID."""
        try:
            if not request.id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required")
                return variant_options_pb2.VariantoptionsResponse()

            with get_sync_db_session() as db:
                custom_attr = (
                    db.query(Variantoptions)
                    .filter(Variantoptions.id == UUID(request.id))
                    .first()
                )

                if not custom_attr:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("variant_options not found")
                    return variant_options_pb2.VariantoptionsResponse()

                # Build response
                response = variant_options_pb2.VariantoptionsResponse(
                    id=str(custom_attr.id),
                    variant_id=str(custom_attr.variant_id) if custom_attr.variant_id else "",
                    account_id=str(custom_attr.account_id) if custom_attr.account_id else "",
                    name=str(custom_attr.name) if custom_attr.name else "",
                    description=str(custom_attr.description) if custom_attr.description else "",
                    unit_id=str(custom_attr.unit_id) if custom_attr.unit_id else "",
                    currency=custom_attr.currency.value if custom_attr.currency else "",
                    price=float(custom_attr.price) if custom_attr.price is not None else 0.0,
                    mrp=float(custom_attr.mrp) if custom_attr.mrp is not None else 0.0,
                    sku=str(custom_attr.sku) if custom_attr.sku else "",
                    gtin=str(custom_attr.gtin) if custom_attr.gtin else "",
                    stock=int(custom_attr.stock) if custom_attr.stock is not None else 0,
                    weight=float(custom_attr.weight) if custom_attr.weight is not None else 0.0,
                    created_at=custom_attr.created_at.isoformat() if custom_attr.created_at else "",
                    updated_at=custom_attr.updated_at.isoformat() if custom_attr.updated_at else "",
                    deleted_at=custom_attr.deleted_at.isoformat() if custom_attr.deleted_at else "",
                    expiry_date=custom_attr.expiry_date.isoformat() if custom_attr.expiry_date else "",
                    manufacturing_date=custom_attr.manufacturing_date.isoformat() if custom_attr.manufacturing_date else "",
                    duration=int(custom_attr.duration) if custom_attr.duration is not None else 0,
                    status=custom_attr.status.name if getattr(custom_attr, "status", None) else "",
                    low_stock_threshold=int(custom_attr.low_stock_threshold) if getattr(custom_attr, "low_stock_threshold", None) is not None else 0,
                    stock_status=custom_attr.stock_status.name if getattr(custom_attr, "stock_status", None) else "",
                    volumetric_weight=float(custom_attr.volumetric_weight) if getattr(custom_attr, "volumetric_weight", None) is not None else 0.0,
                    delivery_sla=int(custom_attr.delivery_sla) if getattr(custom_attr, "delivery_sla", None) is not None else 0,
                    returnable=bool(custom_attr.returnable) if custom_attr.returnable is not None else False,
                    replaceable=bool(custom_attr.replaceable) if custom_attr.replaceable is not None else False,
                    qc_required=bool(custom_attr.qc_required) if custom_attr.qc_required is not None else False,
                    return_window=int(custom_attr.return_window) if getattr(custom_attr, "return_window", None) is not None else 0,
                    refund_mode=custom_attr.refund_mode.name if getattr(custom_attr, "refund_mode", None) else "",
                    free_shipping=bool(custom_attr.free_shipping) if custom_attr.free_shipping is not None else False,
                    cod_available=bool(custom_attr.cod_available) if custom_attr.cod_available is not None else False,
                    is_subscription=bool(custom_attr.is_subscription) if custom_attr.is_subscription is not None else False,
                    cost_price=float(custom_attr.cost_price) if getattr(custom_attr, "cost_price", None) is not None else 0.0,
                    minimum_floor_price=float(custom_attr.minimum_floor_price) if getattr(custom_attr, "minimum_floor_price", None) is not None else 0.0,
                )
                
                if custom_attr.is_active is not None:
                    response.is_active.CopyFrom(
                        BoolValue(value=custom_attr.is_active))

                # Convert dimension dict → Struct
                if custom_attr.dimension:
                    dimension_struct = Struct()
                    dimension_struct.update(custom_attr.dimension)
                    response.dimension.CopyFrom(dimension_struct)

                # Convert asset_paths dict → Struct
                if custom_attr.asset_paths:
                    asset_struct = Struct()
                    asset_struct.update(custom_attr.asset_paths)
                    response.asset_paths.CopyFrom(asset_struct)

                # Convert metadatas dict → Struct
                if custom_attr.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(custom_attr.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

                return response

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            logger.exception("Variant option get failed", str(e))
            return variant_options_pb2.VariantoptionsResponse()
    

    async def DeleteVariantoptions(self, request, context):
        """Delete a variant option by ID."""
        try:
            # request fields
            variant_options_id = request.id   # ID coming from proto

            if not variant_options_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("id is required")
                return variant_options_pb2.DeleteVariantoptionsResponse(success=False)

            # DB Operations
            with get_sync_db_session() as db:
                custom_attr = (
                    db.query(Variantoptions)
                    .filter(Variantoptions.id == UUID(variant_options_id))
                    .first()
                )

                if not custom_attr:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("variant options id not found")
                    return variant_options_pb2.DeleteVariantoptionsResponse(success=False)

                db.delete(custom_attr)
                db.commit()

            # Success response
            return variant_options_pb2.DeleteVariantoptionsResponse(success=True)

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return variant_options_pb2.DeleteVariantoptionsResponse(success=False)    
    
    async def ListVariantoptions(self, request, context):
        """List variant options with filtering. Proto: ListVariantoptionsRequest has search_key and filter only; ListVariantoptionsResponse has items only (no pagination)."""
        try:
            with get_sync_db_session() as db:
                query = select(Variantoptions).order_by(Variantoptions.created_at.desc())

                # Handle search_key.fields (ILIKE search on columns)
                if getattr(request, "search_key", None) and request.search_key and request.search_key.fields:
                    search_fields = dict(request.search_key.fields)
                    for key, value in search_fields.items():
                        if key in ["id", "variant_id", "account_id", "unit_id"]:
                            continue
                        column = getattr(Variantoptions, key, None)
                        if column is not None:
                            col_type = str(column.type).lower()
                            if "varchar" in col_type or "text" in col_type:
                                query = query.where(column.ilike(f"%{value}%"))
                            else:
                                query = query.where(cast(column, String).ilike(f"%{value}%"))

                # Handle search_key.meta_data (ILIKE search in JSONB)
                if getattr(request, "search_key", None) and request.search_key and request.search_key.meta_data:
                    search_meta = struct_to_dict(request.search_key.meta_data)
                    for key, value in search_meta.items():
                        query = query.where(
                            and_(
                                Variantoptions.metadatas.has_key(key),
                                cast(Variantoptions.metadatas[key].astext, String).ilike(f"%{value}%")
                            )
                        )

                # Handle filter.fields (exact match on columns)
                if getattr(request, "filter", None) and request.filter and request.filter.fields:
                    filter_fields = dict(request.filter.fields)
                    for key, value in filter_fields.items():
                        if key == "account_id" and not value:
                            continue
                        column = getattr(Variantoptions, key, None)
                        if column is not None:
                            if key in ["id", "variant_id", "account_id", "unit_id"]:
                                try:
                                    query = query.where(column == UUID(value))
                                except (ValueError, AttributeError):
                                    pass
                            elif isinstance(column.type, Boolean):
                                bool_val = bool(value) if not isinstance(value, str) else value.lower() == "true"
                                query = query.where(column == bool_val)
                            else:
                                query = query.where(column == value)

                # Handle filter.meta_data (exact match in JSONB)
                if getattr(request, "filter", None) and request.filter and request.filter.meta_data:
                    filter_meta = struct_to_dict(request.filter.meta_data)
                    for key, value in filter_meta.items():
                        query = query.where(
                            and_(
                                Variantoptions.metadatas.has_key(key),
                                Variantoptions.metadatas[key].astext == str(value)
                            )
                        )

                result = db.execute(query)
                items = result.scalars().all()

                # Build response: ListVariantoptionsResponse has only items (no pagination in proto)
                response = variant_options_pb2.ListVariantoptionsResponse()

                for item in items:
                    item_response = variant_options_pb2.VariantoptionsResponse(
                        id=str(item.id),
                        variant_id=str(item.variant_id) if item.variant_id else "",
                        account_id=str(item.account_id) if item.account_id else "",
                        name=str(item.name) if item.name else "",
                        description=str(item.description) if item.description else "",
                        unit_id=str(item.unit_id) if item.unit_id else "",
                        currency=item.currency.value if item.currency else "",
                        price=float(item.price) if item.price is not None else 0.0,
                        mrp=float(item.mrp) if item.mrp is not None else 0.0,
                        sku=str(item.sku) if item.sku else "",
                        gtin=str(item.gtin) if item.gtin else "",
                        stock=int(item.stock) if item.stock is not None else 0,
                        weight=float(item.weight) if item.weight is not None else 0.0,
                        created_at=item.created_at.isoformat() if item.created_at else "",
                        updated_at=item.updated_at.isoformat() if item.updated_at else "",
                        deleted_at=item.deleted_at.isoformat() if item.deleted_at else "",
                        expiry_date=item.expiry_date.isoformat() if item.expiry_date else "",
                        manufacturing_date=item.manufacturing_date.isoformat() if item.manufacturing_date else "",
                        duration=int(item.duration) if item.duration is not None else 0,
                        status=item.status.name if getattr(item, "status", None) else "",
                        low_stock_threshold=int(item.low_stock_threshold) if getattr(item, "low_stock_threshold", None) is not None else 0,
                        stock_status=item.stock_status.name if getattr(item, "stock_status", None) else "",
                        volumetric_weight=float(item.volumetric_weight) if getattr(item, "volumetric_weight", None) is not None else 0.0,
                        delivery_sla=int(item.delivery_sla) if getattr(item, "delivery_sla", None) is not None else 0,
                        returnable=bool(item.returnable) if item.returnable is not None else False,
                        replaceable=bool(item.replaceable) if item.replaceable is not None else False,
                        qc_required=bool(item.qc_required) if item.qc_required is not None else False,
                        return_window=int(item.return_window) if getattr(item, "return_window", None) is not None else 0,
                        refund_mode=item.refund_mode.name if getattr(item, "refund_mode", None) else "",
                        free_shipping=bool(item.free_shipping) if item.free_shipping is not None else False,
                        cod_available=bool(item.cod_available) if item.cod_available is not None else False,
                        is_subscription=bool(item.is_subscription) if item.is_subscription is not None else False,
                        cost_price=float(item.cost_price) if getattr(item, "cost_price", None) is not None else 0.0,
                        minimum_floor_price=float(item.minimum_floor_price) if getattr(item, "minimum_floor_price", None) is not None else 0.0,
                    )
                    if item.is_active is not None:
                        item_response.is_active.CopyFrom(BoolValue(value=item.is_active))

                    if item.dimension:
                        try:
                            if isinstance(item.dimension, dict):
                                dimension_dict = item.dimension
                            elif isinstance(item.dimension, str):
                                try:
                                    dimension_dict = json.loads(item.dimension)
                                except (json.JSONDecodeError, ValueError):
                                    dimension_dict = {}
                            else:
                                dimension_dict = {}
                            if dimension_dict:
                                dimension_struct = Struct()
                                dimension_struct.update(dimension_dict)
                                item_response.dimension.CopyFrom(dimension_struct)
                        except Exception as e:
                            logger.warning("Error converting dimension to Struct: %s", e)

                    if item.asset_paths:
                        try:
                            if isinstance(item.asset_paths, dict):
                                asset_paths_dict = item.asset_paths
                            elif isinstance(item.asset_paths, str):
                                try:
                                    asset_paths_dict = json.loads(item.asset_paths)
                                except (json.JSONDecodeError, ValueError):
                                    asset_paths_dict = {}
                            else:
                                asset_paths_dict = {}
                            if asset_paths_dict:
                                asset_struct = Struct()
                                asset_struct.update(asset_paths_dict)
                                item_response.asset_paths.CopyFrom(asset_struct)
                        except Exception as e:
                            logger.warning("Error converting asset_paths to Struct: %s", e)

                    if item.metadatas:
                        meta_struct = Struct()
                        meta_struct.update(item.metadatas)
                        item_response.metadatas.CopyFrom(meta_struct)

                    response.items.append(item_response)

                return response

        except Exception as e:
            logger.error("Error in ListVariantoptions: %s", e)
            import traceback
            traceback.print_exc()
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return variant_options_pb2.ListVariantoptionsResponse(items=[])


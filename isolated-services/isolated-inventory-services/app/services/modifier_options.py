import json
import grpc
from generated import modifier_options_pb2, modifier_options_pb2_grpc
from database import get_sync_db_session
from models import ModifierOptions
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


class ModifieroptionsService(modifier_options_pb2_grpc.ModifieroptionsServiceServicer):

         
    async def CreateModifieroptions(self, request, context):
        """Create modifier_options with metadatas and asset_path (JSONB) support."""
        try:
            print("Request received:", request)

            # --- Convert Struct → dict for metadatas ---
            metadatas_dict = struct_to_dict(request.metadatas) if request.metadatas else {}
            
            # --- Convert Struct → dict for asset_path ---
            asset_path_dict = struct_to_dict(request.asset_path) if request.asset_path else {}

            modifier_options_data = {
                "modifier_id": UUID(request.modifier_id) if request.modifier_id else None,
                "account_id": UUID(request.account_id) if request.account_id else None,
                "name": request.name,
                "currency": request.currency if request.currency else None,
                "price": float(request.price),
                "asset_path": asset_path_dict if asset_path_dict else None,
                "metadatas": metadatas_dict if metadatas_dict else None
            }

            with get_sync_db_session() as db:
                new_attr = ModifierOptions(**modifier_options_data)

                db.add(new_attr)
                db.commit()
                db.refresh(new_attr)

                # ---- Build response ----
                response = modifier_options_pb2.ModiferoptionsResponse(
                    id=str(new_attr.id),
                    modifier_id=str(new_attr.modifier_id) if new_attr.modifier_id else "",
                    account_id=str(new_attr.account_id) if new_attr.account_id else "",
                    name=str(new_attr.name) if new_attr.name else "",
                    currency=new_attr.currency.value if new_attr.currency else "",
                    price=float(new_attr.price) if new_attr.price is not None else 0.0,
                    created_at=new_attr.created_at.isoformat() if new_attr.created_at else "",
                    updated_at=new_attr.updated_at.isoformat() if new_attr.updated_at else "",
                    deleted_at=new_attr.deleted_at.isoformat() if new_attr.deleted_at else "",

                )


                # Convert asset_path dict → Struct
                if new_attr.asset_path:
                    asset_struct = Struct()
                    asset_struct.update(new_attr.asset_path)
                    response.asset_path.CopyFrom(asset_struct)

                # Convert metadatas dict → Struct
                if new_attr.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(new_attr.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

            return response

        except Exception as e:
            logger.exception("Modifier options creation failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return modifier_options_pb2.ModiferoptionsResponse()
        
    async def GetModifieroptions(self, request, context):
        """Get a single modifier option by ID."""
        try:
            if not request.id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required")
                return modifier_options_pb2.ModiferoptionsResponse()

            with get_sync_db_session() as db:
                custom_attr = (
                    db.query(ModifierOptions)
                    .filter(ModifierOptions.id == UUID(request.id))
                    .first()
                )

                if not custom_attr:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("Modifier option not found")
                    return modifier_options_pb2.ModiferoptionsResponse()

                # Build response (is_active is BoolValue, set separately)
                response = modifier_options_pb2.ModiferoptionsResponse(
                    id=str(custom_attr.id),
                    modifier_id=str(custom_attr.modifier_id) if custom_attr.modifier_id else "",
                    account_id=str(custom_attr.account_id) if custom_attr.account_id else "",
                    name=str(custom_attr.name) if custom_attr.name else "",
                    currency=custom_attr.currency.value if custom_attr.currency else "",
                    price=float(custom_attr.price) if custom_attr.price is not None else 0.0,
                    created_at=custom_attr.created_at.isoformat() if custom_attr.created_at else "",
                    updated_at=custom_attr.updated_at.isoformat() if custom_attr.updated_at else "",
                    deleted_at=custom_attr.deleted_at.isoformat() if custom_attr.deleted_at else "",
                )
                if custom_attr.is_active is not None:
                    response.is_active.CopyFrom(BoolValue(value=custom_attr.is_active))
                else:
                    response.is_active.CopyFrom(BoolValue(value=True))

                # Convert asset_path dict → Struct
                if custom_attr.asset_path:
                    asset_struct = Struct()
                    asset_struct.update(custom_attr.asset_path)
                    response.asset_path.CopyFrom(asset_struct)

                # Convert metadatas dict → Struct
                if custom_attr.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(custom_attr.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

                return response

        except Exception as e:
            logger.exception("Get modifier options failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return modifier_options_pb2.ModiferoptionsResponse()
        
    async def UpdateModifieroptions(self, request, context):
        """Update modifier_options with full metadata support."""
        try:
            attr_id = request.id
            if not attr_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required for update")
                return modifier_options_pb2.ModiferoptionsResponse()

            logger.info(f"Update request received for modifier_option id: {attr_id}")

            with get_sync_db_session() as db:
                # Fetch object
                custom_attr = (
                    db.query(ModifierOptions)
                    .filter(ModifierOptions.id == UUID(attr_id))
                    .first()
                )

                if not custom_attr:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("Modifier options not found")
                    return modifier_options_pb2.ModiferoptionsResponse()

                # ---------------------------
                # Update scalar fields
                # ---------------------------
                if request.modifier_id:
                    custom_attr.modifier_id = UUID(request.modifier_id)
                if request.account_id:
                    custom_attr.account_id = UUID(request.account_id)

                if request.name:
                    custom_attr.name = request.name

                if request.currency:
                    custom_attr.currency = request.currency
            
                # Price is always set (double in proto3 defaults to 0.0)
                custom_attr.price = float(request.price)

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
                # Asset Path (REPLACE ONLY)
                # ---------------------------
                if request.asset_path is not None:
                    new_asset_path = struct_to_dict(request.asset_path)
                    custom_attr.asset_path = new_asset_path or None
                    logger.info(f"Replaced asset_path in DB: {custom_attr.asset_path}")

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
                response = modifier_options_pb2.ModiferoptionsResponse(
                    id=str(custom_attr.id),
                    modifier_id=str(custom_attr.modifier_id) if custom_attr.modifier_id else "",
                    account_id=str(custom_attr.account_id) if custom_attr.account_id else "",
                    name=str(custom_attr.name) if custom_attr.name else "",
                    currency=custom_attr.currency.value if custom_attr.currency else "",
                    price=float(custom_attr.price) if custom_attr.price is not None else 0.0,
                    created_at=custom_attr.created_at.isoformat() if custom_attr.created_at else "",
                    updated_at=custom_attr.updated_at.isoformat() if custom_attr.updated_at else "",
                    deleted_at=custom_attr.deleted_at.isoformat() if custom_attr.deleted_at else "",
                )
                
                if custom_attr.is_active is not None:
                    response.is_active.CopyFrom(
                        BoolValue(value=custom_attr.is_active))
                    
                # Convert asset_path dict → Struct
                if custom_attr.asset_path:
                    asset_struct = Struct()
                    asset_struct.update(custom_attr.asset_path)
                    response.asset_path.CopyFrom(asset_struct)

                # Convert metadatas dict → Struct
                if custom_attr.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(custom_attr.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

                return response

        except Exception as e:
            logger.exception("Modifier options update failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return modifier_options_pb2.ModiferoptionsResponse()

    async def DeleteModifieroptions(self, request, context):
        """Delete a modifier options by ID."""
        try:
            attribute_id = request.id

            if not attribute_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("id is required")
                return modifier_options_pb2.DeleteModifieroptionsResponse(success=False)

            # DB Operations
            with get_sync_db_session() as db:
                custom_attr = (
                    db.query(ModifierOptions)
                    .filter(ModifierOptions.id == UUID(attribute_id))
                    .first()
                )

                if not custom_attr:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("modifier options id not found")
                    return modifier_options_pb2.DeleteModifieroptionsResponse(success=False)

                db.delete(custom_attr)
                db.commit()

            # Success response
            return modifier_options_pb2.DeleteModifieroptionsResponse(success=True)

        except Exception as e:
            logger.exception("Modifier options deletion failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return modifier_options_pb2.DeleteModifieroptionsResponse(success=False)
    
    async def ListModifieroptions(self, request, context):
        """List modifier options with filtering. Proto: ListModifieroptionsRequest has search_key and filter only; ListModifieroptionsResponse has items only (no pagination)."""
        try:
            with get_sync_db_session() as db:
                query = select(ModifierOptions).order_by(ModifierOptions.created_at.desc())

                # Handle search_key.fields (ILIKE search on columns)
                if getattr(request, "search_key", None) and request.search_key and request.search_key.fields:
                    search_fields = dict(request.search_key.fields)
                    for key, value in search_fields.items():
                        if key in ["id", "modifier_id", "account_id"]:
                            continue
                        column = getattr(ModifierOptions, key, None)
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
                                ModifierOptions.metadatas.has_key(key),
                                cast(ModifierOptions.metadatas[key].astext, String).ilike(f"%{value}%")
                            )
                        )

                # Handle filter.fields (exact match on columns)
                if getattr(request, "filter", None) and request.filter and request.filter.fields:
                    filter_fields = dict(request.filter.fields)
                    for key, value in filter_fields.items():
                        if key == "account_id" and not value:
                            continue
                        column = getattr(ModifierOptions, key, None)
                        if column is not None:
                            if key in ["id", "modifier_id", "account_id"]:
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
                                ModifierOptions.metadatas.has_key(key),
                                ModifierOptions.metadatas[key].astext == str(value)
                            )
                        )

                result = db.execute(query)
                items = result.scalars().all()

                # Build response: ListModifieroptionsResponse has only items (no pagination in proto)
                response = modifier_options_pb2.ListModifieroptionsResponse()

                for item in items:
                    item_response = modifier_options_pb2.ModiferoptionsResponse(
                        id=str(item.id),
                        modifier_id=str(item.modifier_id) if item.modifier_id else "",
                        account_id=str(item.account_id) if item.account_id else "",
                        name=str(item.name) if item.name else "",
                        currency=item.currency.value if item.currency else "",
                        price=float(item.price) if item.price is not None else 0.0,
                        created_at=item.created_at.isoformat() if item.created_at else "",
                        updated_at=item.updated_at.isoformat() if item.updated_at else "",
                        deleted_at=item.deleted_at.isoformat() if item.deleted_at else "",
                    )
                    if item.is_active is not None:
                        item_response.is_active.CopyFrom(BoolValue(value=item.is_active))

                    if item.asset_path:
                        try:
                            if isinstance(item.asset_path, dict):
                                asset_path_dict = item.asset_path
                            elif isinstance(item.asset_path, str):
                                try:
                                    asset_path_dict = json.loads(item.asset_path)
                                except (json.JSONDecodeError, ValueError):
                                    asset_path_dict = {}
                            else:
                                asset_path_dict = {}
                            if asset_path_dict:
                                asset_struct = Struct()
                                asset_struct.update(asset_path_dict)
                                item_response.asset_path.CopyFrom(asset_struct)
                        except Exception as e:
                            logger.warning("Error converting asset_path to Struct: %s", e)

                    if item.metadatas:
                        meta_struct = Struct()
                        meta_struct.update(item.metadatas)
                        item_response.metadatas.CopyFrom(meta_struct)

                    response.items.append(item_response)

                return response

        except Exception as e:
            logger.error("Error in ListModifieroptions: %s", e)
            import traceback
            traceback.print_exc()
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return modifier_options_pb2.ListModifieroptionsResponse(items=[])

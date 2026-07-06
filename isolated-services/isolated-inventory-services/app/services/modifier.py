import json
import grpc
from generated import modifier_pb2, modifier_pb2_grpc, modifier_options_pb2
from database import get_sync_db_session
from models import Modifier, ModifierOptions
from models_enum import CurrencyType
import logging
from helper import orm_to_proto
from uuid import UUID
from sqlalchemy import select, cast, String, and_, func
from sqlalchemy.orm import joinedload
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


def _orm_option_to_proto(opt):
    """Build ModiferoptionsResponse from a ModifierOptions ORM instance."""
    ap = opt.asset_path
    if isinstance(ap, str):
        try:
            ap = json.loads(ap) if ap else {}
        except (json.JSONDecodeError, ValueError):
            ap = {}
    elif ap is None:
        ap = {}
    elif not isinstance(ap, dict):
        ap = {}

    resp = modifier_options_pb2.ModiferoptionsResponse(
        id=str(opt.id),
        modifier_id=str(opt.modifier_id),
        account_id=str(opt.account_id),
        name=str(opt.name) if opt.name is not None else "",
        currency=opt.currency.value if opt.currency is not None else "",
        price=float(opt.price) if opt.price is not None else 0.0,
        created_at=opt.created_at.isoformat() if opt.created_at else "",
        updated_at=opt.updated_at.isoformat() if opt.updated_at else "",
        deleted_at=opt.deleted_at.isoformat() if opt.deleted_at else "",
    )
    if opt.is_active is not None:
        resp.is_active.CopyFrom(BoolValue(value=opt.is_active))
    if ap:
        s = Struct()
        s.update(ap)
        resp.asset_path.CopyFrom(s)
    if opt.metadatas:
        s = Struct()
        s.update(opt.metadatas)
        resp.metadatas.CopyFrom(s)
    return resp


def _build_modifier_option_data(opt, modifier_id, account_id):
    """Build attribute_data for a ModifierOptions row from CreateModifieroptionsRequest."""
    metadatas_dict = struct_to_dict(opt.metadatas) if opt.metadatas else {}
    asset_path_dict = struct_to_dict(opt.asset_path) if opt.asset_path else {}
    currency_str = (getattr(opt, "currency", None) or "").strip().upper()
    currency = CurrencyType[currency_str] if currency_str and currency_str in CurrencyType.__members__ else None
    return {
        "modifier_id": modifier_id,
        "account_id": account_id,
        "name": opt.name or None,
        "currency": currency,
        "price": float(getattr(opt, "price", 0.0)),
        "asset_path": asset_path_dict or None,
        "metadatas": metadatas_dict or None,
    }


def _apply_option_update(existing, opt):
    """Apply UpdateModifieroptionsRequest fields to an existing ModifierOptions ORM."""
    if getattr(opt, "name", None):
        existing.name = opt.name
    if getattr(opt, "modifier_id", None):
        existing.modifier_id = UUID(opt.modifier_id)
    if getattr(opt, "account_id", None):
        existing.account_id = UUID(opt.account_id)
    if getattr(opt, "currency", None):
        currency_str = (opt.currency or "").strip().upper()
        if currency_str and currency_str in CurrencyType.__members__:
            existing.currency = CurrencyType[currency_str]

    if getattr(opt, "price", 0.0) != 0.0:
        existing.price = float(opt.price)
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
    if getattr(opt, "asset_path", None) is not None:
        existing.asset_path = struct_to_dict(opt.asset_path) or None
    if getattr(opt, "metadatas", None) is not None:
        new_meta = struct_to_dict(opt.metadatas)
        if new_meta:
            current = existing.metadatas or {}
            current.update(new_meta)
            existing.metadatas = current


class ModifierService(modifier_pb2_grpc.ModifierServiceServicer):

         
    async def CreateModifier(self, request, context):
        """Create modifier with optional modifier_options in one request."""
        try:
            metadatas_dict = struct_to_dict(request.metadatas) if request.metadatas else {}
            account_id = UUID(request.account_id) if request.account_id else None
            modifier_options_request = getattr(request, "modifier_options", []) or []

            modifier_data = {
                "account_id": account_id,
                "name": request.name,
                "display_name": request.display_name,
                "type": request.type,
                "metadatas": metadatas_dict if metadatas_dict else None
            }

            with get_sync_db_session() as db:
                new_attr = Modifier(**modifier_data)
                db.add(new_attr)
                db.flush()

                for opt in modifier_options_request:
                    try:
                        option_data = _build_modifier_option_data(opt, new_attr.id, account_id)
                        if not option_data.get("name") or option_data.get("currency") is None:
                            logger.warning("CreateModifier: skipping option missing required name/currency: %s", option_data)
                            continue
                        db.add(ModifierOptions(**option_data))
                    except Exception as opt_e:
                        logger.warning("CreateModifier: skip one modifier option: %s", opt_e)

                db.commit()
                db.refresh(new_attr)

                response = modifier_pb2.ModifierResponse(
                    id=str(new_attr.id),
                    account_id=str(new_attr.account_id) if new_attr.account_id else "",
                    name=str(new_attr.name) if new_attr.name else "",
                    display_name=str(new_attr.display_name) if new_attr.display_name else "",
                    type=new_attr.type.name if new_attr.type else "",
                    created_at=new_attr.created_at.isoformat() if new_attr.created_at else "",
                    updated_at=new_attr.updated_at.isoformat() if new_attr.updated_at else "",
                    deleted_at=new_attr.deleted_at.isoformat() if new_attr.deleted_at else "",
                )

                if new_attr.is_active is not None:
                    response.is_active.CopyFrom(BoolValue(value=new_attr.is_active))

                if new_attr.metadatas:
                    struct_obj = Struct()
                    struct_obj.update(new_attr.metadatas)
                    response.metadatas.CopyFrom(struct_obj)

                options_field = getattr(response, "options", None)
                if options_field is not None:
                    created_opts = db.query(ModifierOptions).filter(ModifierOptions.modifier_id == new_attr.id).all()
                    for opt in created_opts:
                        options_field.append(_orm_option_to_proto(opt))

            return response

        except Exception as e:
            logger.exception("Modifier creation failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return modifier_pb2.ModifierResponse()
        
    async def GetModifier(self, request, context):
        """Get a single modifier by ID with its modifier_options."""
        try:
            if not request.id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required")
                return modifier_pb2.ModifierResponse()

            with get_sync_db_session() as db:
                modifier = (
                    db.query(Modifier)
                    .options(joinedload(Modifier.options))
                    .filter(Modifier.id == UUID(request.id))
                    .first()
                )

                if not modifier:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("Modifier not found")
                    return modifier_pb2.ModifierResponse()

                response = modifier_pb2.ModifierResponse(
                    id=str(modifier.id),
                    account_id=str(modifier.account_id) if modifier.account_id else "",
                    name=str(modifier.name) if modifier.name else "",
                    display_name=str(modifier.display_name) if modifier.display_name else "",
                    type=modifier.type.name if modifier.type else "",
                    created_at=modifier.created_at.isoformat() if modifier.created_at else "",
                    updated_at=modifier.updated_at.isoformat() if modifier.updated_at else "",
                    deleted_at=modifier.deleted_at.isoformat() if modifier.deleted_at else "",
                )

                if modifier.is_active is not None:
                    response.is_active.CopyFrom(BoolValue(value=modifier.is_active))

                if modifier.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(modifier.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

                options_field = getattr(response, "options", None)
                if options_field is not None:
                    opts = list(modifier.options) if modifier.options else []
                    if not opts:
                        opts = db.query(ModifierOptions).filter(ModifierOptions.modifier_id == modifier.id).all()
                    for opt in opts:
                        options_field.append(_orm_option_to_proto(opt))

                return response

        except Exception as e:
            logger.exception("Get modifier failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return modifier_pb2.ModifierResponse()
        
    async def UpdateModifier(self, request, context):
        """Update modifier with full metadata and modifier_options support."""
        try:
            attr_id = request.id
            if not attr_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required for update")
                return modifier_pb2.ModifierResponse()

            with get_sync_db_session() as db:
                custom_attr = (
                    db.query(Modifier)
                    .options(joinedload(Modifier.options))
                    .filter(Modifier.id == UUID(attr_id))
                    .first()
                )

                if not custom_attr:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("Modifier not found")
                    return modifier_pb2.ModifierResponse()

                if request.account_id:
                    custom_attr.account_id = UUID(request.account_id)
                if request.name:
                    custom_attr.name = request.name
                if request.display_name:
                    custom_attr.display_name = request.display_name
                if request.type:
                    custom_attr.type = request.type
                if request.HasField("is_active"):
                    custom_attr.is_active = request.is_active.value

                if request.deleted_at:
                    if request.deleted_at.lower() in ["null", ""]:
                        custom_attr.deleted_at = None
                    else:
                        try:
                            dt_str = request.deleted_at.replace('Z', '+00:00')
                            dt = datetime.fromisoformat(dt_str)
                            if dt.tzinfo is None:
                                dt = dt.replace(tzinfo=timezone.utc)
                            custom_attr.deleted_at = dt
                        except (ValueError, AttributeError) as e:
                            logger.warning("Invalid deleted_at format: %s, error: %s", request.deleted_at, e)

                if request.metadatas is not None:
                    new_meta = struct_to_dict(request.metadatas)
                    if new_meta:
                        current_meta = custom_attr.metadatas or {}
                        current_meta.update(new_meta)
                        custom_attr.metadatas = current_meta

                modifier_options_request = getattr(request, "modifier_options", []) or []
                fallback_account_id = UUID(request.account_id) if request.account_id else custom_attr.account_id
                for opt in modifier_options_request:
                    opt_id = (getattr(opt, "id", None) or "").strip()
                    if opt_id:
                        try:
                            existing_opt = (
                                db.query(ModifierOptions)
                                .filter(
                                    ModifierOptions.id == UUID(opt_id),
                                    ModifierOptions.modifier_id == custom_attr.id,
                                )
                                .first()
                            )
                            if existing_opt:
                                _apply_option_update(existing_opt, opt)
                        except (ValueError, TypeError):
                            logger.warning("UpdateModifier: invalid option id=%s", opt_id)
                    else:
                        try:
                            option_data = _build_modifier_option_data(opt, custom_attr.id, fallback_account_id)
                            if not option_data.get("name") or option_data.get("currency") is None:
                                logger.warning("UpdateModifier: skipping new option missing required name/currency")
                                continue
                            db.add(ModifierOptions(**option_data))
                        except Exception as opt_e:
                            logger.warning("UpdateModifier: skip creating option: %s", opt_e)

                db.commit()
                db.refresh(custom_attr)

                response = modifier_pb2.ModifierResponse(
                    id=str(custom_attr.id),
                    account_id=str(custom_attr.account_id) if custom_attr.account_id else "",
                    name=str(custom_attr.name) if custom_attr.name else "",
                    display_name=str(custom_attr.display_name) if custom_attr.display_name else "",
                    type=custom_attr.type.name if custom_attr.type else "",
                    created_at=custom_attr.created_at.isoformat() if custom_attr.created_at else "",
                    updated_at=custom_attr.updated_at.isoformat() if custom_attr.updated_at else "",
                    deleted_at=custom_attr.deleted_at.isoformat() if custom_attr.deleted_at else "",
                )

                if custom_attr.is_active is not None:
                    response.is_active.CopyFrom(BoolValue(value=custom_attr.is_active))

                if custom_attr.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(custom_attr.metadatas)
                    response.metadatas.CopyFrom(meta_struct)

                options_field = getattr(response, "options", None)
                if options_field is not None:
                    opts = list(custom_attr.options) if custom_attr.options else []
                    if not opts:
                        opts = db.query(ModifierOptions).filter(ModifierOptions.modifier_id == custom_attr.id).all()
                    for opt in opts:
                        options_field.append(_orm_option_to_proto(opt))

                return response

        except Exception as e:
            logger.exception("Modifier update failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return modifier_pb2.ModifierResponse()



    async def ListModifier(self, request, context):
        """List modifiers with filtering, pagination, and modifier_options per modifier."""
        try:
            page = request.page if request.page > 0 else 1
            page_size = request.page_size if request.page_size > 0 else 10
            offset = (page - 1) * page_size

            with get_sync_db_session() as db:
                query = select(Modifier).options(joinedload(Modifier.options)).order_by(Modifier.created_at.desc())

                if getattr(request, "search_key", None) and request.search_key and request.search_key.fields:
                    search_fields = dict(request.search_key.fields)
                    for key, value in search_fields.items():
                        if key in ["id", "account_id"]:
                            continue
                        column = getattr(Modifier, key, None)
                        if column is not None:
                            col_type = str(column.type).lower()
                            if "varchar" in col_type or "text" in col_type:
                                query = query.where(column.ilike(f"%{value}%"))
                            else:
                                query = query.where(cast(column, String).ilike(f"%{value}%"))

                if getattr(request, "search_key", None) and request.search_key and request.search_key.meta_data:
                    search_meta = struct_to_dict(request.search_key.meta_data)
                    for key, value in search_meta.items():
                        query = query.where(
                            and_(
                                Modifier.metadatas.has_key(key),
                                cast(Modifier.metadatas[key].astext, String).ilike(f"%{value}%")
                            )
                        )

                if getattr(request, "filter", None) and request.filter and request.filter.fields:
                    filter_fields = dict(request.filter.fields)
                    for key, value in filter_fields.items():
                        if key in ["id", "account_id"]:
                            try:
                                query = query.where(getattr(Modifier, key) == UUID(value))
                            except (ValueError, AttributeError):
                                pass
                        else:
                            column = getattr(Modifier, key, None)
                            if column is not None:
                                query = query.where(column == value)

                if getattr(request, "filter", None) and request.filter and request.filter.meta_data:
                    filter_meta = struct_to_dict(request.filter.meta_data)
                    for key, value in filter_meta.items():
                        query = query.where(
                            and_(
                                Modifier.metadatas.has_key(key),
                                Modifier.metadatas[key].astext == str(value)
                            )
                        )

                total_count = db.execute(select(func.count()).select_from(query.subquery())).scalar() or 0
                total_pages = (total_count + page_size - 1) // page_size if page_size > 0 else 0
                query = query.offset(offset).limit(page_size)

                result = db.execute(query)
                items = result.unique().scalars().all()

                response = modifier_pb2.ListModifierResponse()
                response.total = total_count
                response.page = page
                response.page_size = page_size
                response.total_pages = total_pages

                for item_orm in items:
                    item_proto = response.items.add()
                    item_proto.id = str(item_orm.id)
                    item_proto.account_id = str(item_orm.account_id) if item_orm.account_id else ""
                    item_proto.name = str(item_orm.name) if item_orm.name else ""
                    item_proto.display_name = str(item_orm.display_name) if item_orm.display_name else ""
                    item_proto.type = item_orm.type.name if item_orm.type else ""
                    item_proto.created_at = item_orm.created_at.isoformat() if item_orm.created_at else ""
                    item_proto.updated_at = item_orm.updated_at.isoformat() if item_orm.updated_at else ""
                    item_proto.deleted_at = item_orm.deleted_at.isoformat() if item_orm.deleted_at else ""

                    if item_orm.is_active is not None:
                        item_proto.is_active.CopyFrom(BoolValue(value=item_orm.is_active))

                    if item_orm.metadatas:
                        meta_struct = Struct()
                        meta_struct.update(item_orm.metadatas)
                        item_proto.metadatas.CopyFrom(meta_struct)

                    options_field = getattr(item_proto, "options", None)
                    if options_field is not None and item_orm.options:
                        for opt in item_orm.options:
                            options_field.append(_orm_option_to_proto(opt))

                return response

        except Exception as e:
            logger.error("Error in ListModifier: %s", e)
            import traceback
            traceback.print_exc()
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            error_page = getattr(request, "page", 1) if getattr(request, "page", 0) > 0 else 1
            error_page_size = getattr(request, "page_size", 10) if getattr(request, "page_size", 0) > 0 else 10
            return modifier_pb2.ListModifierResponse(
                items=[],
                total=0,
                page=error_page,
                page_size=error_page_size,
                total_pages=0,
            )

    async def DeleteModifier(self, request, context):
        """Delete a modifier by ID."""
        try:
            attribute_id = request.id

            if not attribute_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("id is required")
                return modifier_pb2.DeleteModifierResponse(success=False)

            # DB Operations
            with get_sync_db_session() as db:
                custom_attr = (
                    db.query(Modifier)
                    .filter(Modifier.id == UUID(attribute_id))
                    .first()
                )

                if not custom_attr:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details("modifier id not found")
                    return modifier_pb2.DeleteModifierResponse(success=False)

                # db.delete(custom_attr)
                # db.commit()
                custom_attr.deleted_at = datetime.now(timezone.utc)
                custom_attr.is_active = False
                db.commit()
                db.refresh(custom_attr)

            # Success response
            logger.info(f"Deleted Modifier from DB: {request.id}")
            return modifier_pb2.DeleteModifierResponse(success=True)

        except Exception as e:
            logger.exception("Modifier deletion failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return modifier_pb2.DeleteModifierResponse(success=False)
    


from multiprocessing import context

import grpc
from generated import unit_pb2
from generated import unit_pb2_grpc
from uuid import UUID
from models import Unit
from database import get_db_session
from datetime import datetime, timezone

from sqlalchemy import select, cast, String, and_, Boolean, Float, func
from google.protobuf.struct_pb2 import Struct, Value
from google.protobuf.wrappers_pb2 import BoolValue

import logging

logging.basicConfig(level=logging.INFO)


logger = logging.getLogger(__name__)



def struct_to_dict(struct_obj: Struct):
    """Convert protobuf Struct to a Python dict."""
    return {k: v for k, v in struct_obj.items()}

def is_valid_uuid(val):
    try:
        UUID(str(val))
        return True
    except:
        return False

def extract_value(val):
    if isinstance(val, Value):
        if val.HasField("string_value"):
            return val.string_value
        elif val.HasField("number_value"):
            return val.number_value
        elif val.HasField("bool_value"):
            return val.bool_value
        elif val.HasField("struct_value"):
            return {k: extract_value(v) for k, v in val.struct_value.fields.items()}
        elif val.HasField("list_value"):
            return [extract_value(v) for v in val.list_value.values]
    return val



class UnitService(unit_pb2_grpc.UnitServiceServicer):

    async def CreateUnit(self, request, context):
        async with get_db_session() as db:  # AsyncSession

            new_unit = Unit(
                account_id=str(request.account_id),
                name=request.name,
                abbreviation=request.abbreviation,
                precision=request.precision,
                metadatas=struct_to_dict(request.metadatas) if request.metadatas else {}
            )

            db.add(new_unit)
            await db.commit()
            await db.refresh(new_unit)


            response = unit_pb2.UnitResponse(
                id=str(new_unit.id),
                account_id=str(new_unit.account_id),
                name=new_unit.name,
                abbreviation=new_unit.abbreviation,
                precision=new_unit.precision,
                created_at=new_unit.created_at.isoformat() if new_unit.created_at else "",
                updated_at=new_unit.updated_at.isoformat() if new_unit.updated_at else "",
                deleted_at=new_unit.deleted_at.isoformat() if new_unit.deleted_at else "",
                is_active=BoolValue(value=new_unit.is_active if new_unit.is_active is not None else True)
            )

            # Convert metadatas dict → Struct
            if new_unit.metadatas:
                meta_struct = Struct()
                meta_struct.update(new_unit.metadatas)
                response.metadatas.CopyFrom(meta_struct)

            return response
        
    async def GetUnit(self, request, context):
        async with get_db_session() as db:
            result = await db.get(Unit, request.id)
            if not result:
                await context.abort(grpc.StatusCode.NOT_FOUND, "Unit not found")

            if result.precision is None:
                await context.abort(grpc.StatusCode.INTERNAL, "decimal is NULL in DB")
                return
            
            response = unit_pb2.UnitResponse(
                id=str(result.id),
                account_id=str(result.account_id),
                name=result.name,
                abbreviation=result.abbreviation,
                precision=result.precision,
                created_at=result.created_at.isoformat() if result.created_at else "",
                updated_at=result.updated_at.isoformat() if result.updated_at else "",
                deleted_at=result.deleted_at.isoformat() if result.deleted_at else "",
                is_active=BoolValue(value=result.is_active if result.is_active is not None else True)
            )

            # Convert metadatas dict → Struct
            if result.metadatas:
                meta_struct = Struct()
                meta_struct.update(result.metadatas)
                response.metadatas.CopyFrom(meta_struct)

            return response

    async def UpdateUnit(self, request, context):
        async with get_db_session() as db:
            unit_obj = await db.get(Unit, request.id)
            if not unit_obj:
                await context.abort(grpc.StatusCode.NOT_FOUND, "Unit not found")

            if request.precision:
                unit_obj.precision = request.precision
            if request.name:
                unit_obj.name = request.name
            if request.abbreviation:
                unit_obj.abbreviation = request.abbreviation

            # Handle is_active (BoolValue)
            if request.HasField("is_active"):
                unit_obj.is_active = request.is_active.value

            # Handle deleted_at (for soft delete/restore)
            if request.deleted_at:
                if request.deleted_at.lower() in ["null", ""]:
                    unit_obj.deleted_at = None
                else:
                    try:
                        # Parse ISO format string and ensure timezone-aware datetime
                        dt_str = request.deleted_at.replace('Z', '+00:00')
                        dt = datetime.fromisoformat(dt_str)
                        # Ensure timezone-aware (if naive, assume UTC)
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=timezone.utc)
                        unit_obj.deleted_at = dt
                    except (ValueError, AttributeError) as e:
                        pass  # Ignore invalid format

            # Merge metadatas
            if request.metadatas is not None:
                new_meta = struct_to_dict(request.metadatas)
                if new_meta:
                    current_meta = unit_obj.metadatas or {}
                    current_meta.update(new_meta)
                    unit_obj.metadatas = current_meta

            await db.commit()
            await db.refresh(unit_obj)

            response = unit_pb2.UnitResponse(
                id=str(unit_obj.id),
                account_id=str(unit_obj.account_id),
                name=unit_obj.name,
                abbreviation=unit_obj.abbreviation,
                precision=unit_obj.precision,
                created_at=unit_obj.created_at.isoformat() if unit_obj.created_at else "",
                updated_at=unit_obj.updated_at.isoformat() if unit_obj.updated_at else "",
                deleted_at=unit_obj.deleted_at.isoformat() if unit_obj.deleted_at else "",
                is_active=BoolValue(value=unit_obj.is_active if unit_obj.is_active is not None else True)
            )

            # Convert metadatas dict → Struct
            if unit_obj.metadatas:
                meta_struct = Struct()
                meta_struct.update(unit_obj.metadatas)
                response.metadatas.CopyFrom(meta_struct)

            return response
        
    async def DeleteUnit(self, request, context):
        async with get_db_session() as db:
            unit_obj = await db.get(Unit, request.id)
            if not unit_obj:
                context.abort(grpc.StatusCode.NOT_FOUND, "Unit not found")

            unit_obj.is_active = False
            unit_obj.deleted_at = datetime.now(timezone.utc)

            await db.commit()
            await db.refresh(unit_obj)

            return unit_pb2.DeleteUnitResponse(success=True)
        

    async def ListUnit(self, request, context):
        try:
            async with get_db_session() as db:
                query = select(Unit)

                if getattr(request, "search_key", None) and request.search_key and request.search_key.fields:
                    search_fields = dict(request.search_key.fields)
                    for key, value in search_fields.items():
                        if key in ["id", "account_id"]:
                            continue
                        column = getattr(Unit, key, None)
                        if column is not None:
                            val = extract_value(value)
                            col_type = str(column.type).lower()
                            if "varchar" in col_type or "text" in col_type:
                                query = query.where(column.ilike(f"%{val}%"))
                            else:
                                query = query.where(cast(column, String).ilike(f"%{val}%"))

                if getattr(request, "search_key", None) and request.search_key and request.search_key.metadatas:
                    search_meta = struct_to_dict(request.search_key.metadatas)
                    for key, value in search_meta.items():
                        query = query.where(
                            and_(
                                Unit.metadatas.has_key(key),
                                cast(Unit.metadatas[key].astext, String).ilike(f"%{value}%")
                            )
                        )

                if getattr(request, "filter", None) and request.filter and request.filter.fields:
                    filter_fields = dict(request.filter.fields)
                    for key, value in filter_fields.items():
                        val = extract_value(value)
                        if key in ["id", "account_id"]:
                            try:
                                query = query.where(getattr(Unit, key) == UUID(str(val)))
                            except (ValueError, TypeError, AttributeError):
                                pass
                        else:
                            column = getattr(Unit, key, None)
                            if column is not None:
                                query = query.where(column == val)

                if getattr(request, "filter", None) and request.filter and request.filter.metadatas:
                    filter_meta = struct_to_dict(request.filter.metadatas)
                    for key, value in filter_meta.items():
                        query = query.where(
                            and_(
                                Unit.metadatas.has_key(key),
                                Unit.metadatas[key].astext == str(value)
                            )
                        )

            # Order: newest first (desc)
            query = query.order_by(Unit.created_at.desc().nullslast())

            # Pagination: proto ListUnitRequest has page, page_size (not skip/limit)
            page = getattr(request, "page", 1) or 1
            page_size = getattr(request, "page_size", 10) or 10
            if page <= 0:
                page = 1
            if page_size <= 0:
                page_size = 10
            offset = (page - 1) * page_size

            total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar() or 0
            query = query.offset(offset).limit(page_size)
            result = await db.execute(query)
            units = result.scalars().all()

            # Proto ListUnitResponse: items, total, page, page_size, total_pages (no pagination submessage)
            response = unit_pb2.ListUnitResponse(
                total=total,
                page=page,
                page_size=page_size,
                total_pages=(total + page_size - 1) // page_size if page_size else 0,
            )
            for mi in units:
                item = response.items.add()
                item.id = str(mi.id)
                item.account_id = str(mi.account_id) if mi.account_id else ""
                item.name = mi.name or ""
                item.abbreviation = mi.abbreviation or ""
                item.precision = mi.precision if mi.precision is not None else 0.0
                item.created_at = mi.created_at.isoformat() if mi.created_at else ""
                item.updated_at = mi.updated_at.isoformat() if mi.updated_at else ""
                item.deleted_at = mi.deleted_at.isoformat() if mi.deleted_at else ""
                item.is_active.CopyFrom(BoolValue(value=mi.is_active if mi.is_active is not None else True))
                if mi.metadatas:
                    item.metadatas.update(mi.metadatas)

            return response
        except Exception as e:
            logger.exception("ListUnit failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return unit_pb2.ListUnitResponse()
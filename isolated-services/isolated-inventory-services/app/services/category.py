import grpc
import uuid
from generated import category_pb2
from generated import category_pb2_grpc
from models import Category
from database import get_sync_db_session
from datetime import datetime, timezone
from google.protobuf.timestamp_pb2 import Timestamp
from sqlalchemy import select, cast, String, and_, func, Boolean
from google.protobuf.struct_pb2 import Struct
from google.protobuf.json_format import MessageToDict
import logging
from sqlalchemy import select, distinct
from sqlalchemy.orm import aliased

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger(__name__)

def struct_to_dict(struct_obj: Struct):
    """Convert protobuf Struct to a Python dict."""
    return {k: v for k, v in struct_obj.items()}


class CategoryService(category_pb2_grpc.CategoryServiceServicer):

    async def CreateCategory(self, request, context):
        try:
            with get_sync_db_session() as db:
                parent_id = request.parent_id if request.parent_id and request.parent_id.strip() else None
                
                # Validate parent category if parent_id is provided
                if parent_id:
                    parent_category = (
                        db.query(Category)
                        .filter(
                            Category.id == parent_id,
                            Category.account_id == request.account_id,
                            Category.deleted_at.is_(None)
                        )
                        .first()
                    )

                    if not parent_category:
                        context.set_code(grpc.StatusCode.NOT_FOUND)
                        context.set_details("Parent category not found")
                        return category_pb2.CategoryResponse()

                new_cat = Category(
                    account_id=request.account_id,
                    parent_id=parent_id,
                    name=request.name,
                    description=request.description,
                    asset_path=request.asset_path,
                    metadatas=dict(request.metadatas) if request.metadatas else {},
                )

                db.add(new_cat)
                db.commit()
                db.refresh(new_cat)

                response = category_pb2.CategoryResponse(
                    id=str(new_cat.id),
                    account_id=str(new_cat.account_id),
                    parent_id=str(new_cat.parent_id) if new_cat.parent_id else "",
                    name=new_cat.name,
                    code=new_cat.code,
                    description=new_cat.description,
                    asset_path=new_cat.asset_path,
                    created_at=new_cat.created_at.isoformat() if new_cat.created_at else "",
                    updated_at=new_cat.updated_at.isoformat() if new_cat.updated_at else "",
                    deleted_at=new_cat.deleted_at.isoformat() if new_cat.deleted_at else "",
                    is_active=new_cat.is_active if new_cat.is_active is not None else True,
                )
                if new_cat.metadatas:
                    response.metadatas.update(new_cat.metadatas)
                return response
        except Exception as e:
            logger.exception("CreateCategory failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return category_pb2.CategoryResponse()

    async def GetCategory(self, request, context):
        try:
            with get_sync_db_session() as db:
                result = db.get(Category, request.id)
                if not result:
                    context.abort(grpc.StatusCode.NOT_FOUND, "Category not found")

                response = category_pb2.CategoryResponse(
                    id=str(result.id),
                    account_id=str(result.account_id),
                    parent_id=str(result.parent_id) if result.parent_id else "",
                    name=result.name,
                    code=result.code,
                    description=result.description,
                    asset_path=result.asset_path,
                    created_at=result.created_at.isoformat() if result.created_at else "",
                    updated_at=result.updated_at.isoformat() if result.updated_at else "",
                    deleted_at=result.deleted_at.isoformat() if result.deleted_at else "",
                    is_active=result.is_active if result.is_active is not None else True,
                )
                if result.metadatas:
                    response.metadatas.update(result.metadatas)
                return response
        except grpc.RpcError:
            raise
        except Exception as e:
            logger.exception("GetCategory failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return category_pb2.CategoryResponse()

    async def UpdateCategory(self, request, context):
        try:
            with get_sync_db_session() as db:
                if not request.id:
                    context.abort(grpc.StatusCode.INVALID_ARGUMENT, "ID is required")

                cat: Category = db.get(Category, str(request.id).strip())
                if not cat:
                    context.abort(grpc.StatusCode.NOT_FOUND, "Category not found")

                cat.name = request.name or cat.name
                # cat.code = request.code or cat.code
                cat.description = request.description or cat.description
                cat.asset_path = request.asset_path or cat.asset_path
                if request.HasField("is_active"):
                    cat.is_active = request.is_active
                if request.parent_id and request.parent_id.strip():
                    cat.parent_id = request.parent_id.strip()
                elif request.parent_id == "":
                    cat.parent_id = None

                if request.metadatas:
                    cat.metadatas = cat.metadatas or {}
                    for k, v in request.metadatas.items():
                        cat.metadatas[k] = v

                db.commit()
                db.refresh(cat)

                response = category_pb2.CategoryResponse(
                    id=str(cat.id),
                    account_id=str(cat.account_id),
                    parent_id=str(cat.parent_id) if cat.parent_id else "",
                    name=cat.name,
                    code=cat.code,
                    description=cat.description,
                    asset_path=cat.asset_path,
                    created_at=cat.created_at.isoformat() if cat.created_at else "",
                    updated_at=cat.updated_at.isoformat() if cat.updated_at else "",
                    deleted_at=cat.deleted_at.isoformat() if cat.deleted_at else "",
                    is_active=cat.is_active if cat.is_active is not None else True,
                )
                if cat.metadatas:
                    response.metadatas.update(cat.metadatas)
                return response
        except grpc.RpcError:
            raise
        except Exception as e:
            logger.exception("UpdateCategory failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return category_pb2.CategoryResponse()

    async def DeleteCategory(self, request, context):
        try:
            with get_sync_db_session() as db:
                cat = db.get(Category, request.id)
                if not cat:
                    context.abort(grpc.StatusCode.NOT_FOUND, "Category not found")

                cat.is_active = False
                cat.deleted_at = datetime.now(timezone.utc)
                db.commit()
                return category_pb2.DeleteCategoryResponse(success=True)
        except grpc.RpcError:
            raise
        except Exception as e:
            logger.exception("DeleteCategory failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return category_pb2.DeleteCategoryResponse(success=False)
        
    async def ListCategory(self, request, context):
        """List categories with filtering and pagination. Proto: ListCategoryRequest (search_key, filter, page, page_size) -> ListCategoryResponse (items, total, page, page_size, total_pages)."""
        try:
            with get_sync_db_session() as db:
                query = select(Category)

                if request.filter.fields:
                    type = request.filter.fields.get("type")
                    if type:
                        if type == "CATEGORY":
                            query = query.where(Category.depth == 1)

                        elif type == "SUB_CATEGORY":
                            query = query.where(Category.depth == 2)
                        
                        elif type == "LEAF_CATEGORY":
                                query = query.where(Category.depth == 3)


                if getattr(request, "search_key", None) and request.search_key and request.search_key.fields:
                    search_fields = dict(request.search_key.fields)
                    for key, value in search_fields.items():
                        if key in ["id", "account_id", "parent_id"]:
                            continue
                        column = getattr(Category, key, None)
                        if column is not None:
                            col_type = str(column.type).lower()
                            val_str = str(value) if value is not None else ""
                            if "varchar" in col_type or "text" in col_type:
                                query = query.where(column.ilike(f"%{val_str}%"))
                            else:
                                query = query.where(cast(column, String).ilike(f"%{val_str}%"))

                if getattr(request, "search_key", None) and request.search_key and request.search_key.metadatas:
                    search_meta = struct_to_dict(request.search_key.metadatas)
                    for key, value in search_meta.items():
                        query = query.where(
                            and_(
                                Category.metadatas.has_key(key),
                                cast(Category.metadatas[key].astext, String).ilike(f"%{value}%")
                            )
                        )

                if getattr(request, "filter", None) and request.filter and request.filter.fields:
                    filter_fields = dict(request.filter.fields)
                    for key, value in filter_fields.items():
                        column = getattr(Category, key, None)
                        if column is None:
                            continue
                        # Filter by "is null" when value is null / "null" / "" (e.g. deleted_at: null, parent_id: null)
                        if value is None or (isinstance(value, str) and value.strip().lower() in ("null", "")) or value == "":
                            query = query.where(column.is_(None))
                        elif key in ["id", "account_id", "parent_id"]:
                            try:
                                query = query.where(column == uuid.UUID(str(value)))
                            except (ValueError, TypeError, AttributeError):
                                pass
                        elif isinstance(column.type, Boolean):
                            bool_val = bool(value) if not isinstance(value, str) else str(value).strip().lower() == "true"
                            query = query.where(column == bool_val)
                        else:
                            query = query.where(column == value)

                if getattr(request, "filter", None) and request.filter and request.filter.metadatas:
                    filter_meta = struct_to_dict(request.filter.metadatas)
                    for key, value in filter_meta.items():
                        query = query.where(
                            and_(
                                Category.metadatas.has_key(key),
                                Category.metadatas[key].astext == str(value)
                            )
                        )

                query = query.order_by(Category.created_at.desc().nullslast())

                page = request.page if request.page > 0 else 1
                page_size = request.page_size if request.page_size > 0 else 10
                offset = (page - 1) * page_size

                total = int(db.execute(select(func.count()).select_from(query.subquery())).scalar() or 0)
                query = query.offset(offset).limit(page_size)
                result = db.execute(query)
                items = result.scalars().all()

                response = category_pb2.ListCategoryResponse(
                    total=total,
                    page=page,
                    page_size=page_size,
                    total_pages=(total + page_size - 1) // page_size if page_size else 0,
                )
                for mi in items:
                    item = response.items.add()
                    item.id = str(mi.id)
                    item.account_id = str(mi.account_id) if mi.account_id else ""
                    item.parent_id = str(mi.parent_id) if mi.parent_id else ""
                    item.name = mi.name or ""
                    item.code = mi.code or ""
                    item.description = mi.description or ""
                    item.asset_path = mi.asset_path or ""
                    item.created_at = mi.created_at.isoformat() if mi.created_at else ""
                    item.updated_at = mi.updated_at.isoformat() if mi.updated_at else ""
                    item.deleted_at = mi.deleted_at.isoformat() if mi.deleted_at else ""
                    item.is_active = mi.is_active if mi.is_active is not None else True
                    if mi.metadatas:
                        item.metadatas.update(mi.metadatas)

                return response
        except grpc.RpcError:
            raise
        except Exception as e:
            logger.exception("ListCategory failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return category_pb2.ListCategoryResponse(
                items=[],
                total=0,
                page=getattr(request, "page", 1) or 1,
                page_size=getattr(request, "page_size", 10) or 10,
                total_pages=0,
            )

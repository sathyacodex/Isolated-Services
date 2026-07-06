import logging
import grpc
from datetime import datetime, timezone
from google.protobuf.struct_pb2 import Struct, Value
from google.protobuf.json_format import MessageToDict
from google.protobuf.wrappers_pb2 import BoolValue
from generated import brand_pb2, brand_pb2_grpc
from database import get_sync_db_session
from models import Brand
from sqlalchemy import select, cast, String, and_, func
from uuid import UUID

logger = logging.getLogger(__name__)


def struct_to_dict(struct_obj):
    """Convert protobuf Struct to dict safely."""
    if struct_obj and struct_obj.ListFields():
        return MessageToDict(struct_obj)
    return {}


def extract_value(val):
    """Extract value from google.protobuf.Value."""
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


class BrandService(brand_pb2_grpc.BrandServiceServicer):

    async def CreateBrand(self, request, context):
        """Create a new brand."""
        try:
            # Convert Struct → dict for metadatas
            metadatas_dict = struct_to_dict(request.metadatas) if request.metadatas else {}

            if not request.account_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("account_id is required")
                return brand_pb2.CreateBrandResponse()

            with get_sync_db_session() as db:
                new_brand = Brand(
                    account_id=UUID(request.account_id),
                    name=request.name,
                    logo=request.logo if request.logo else None,
                    banner=request.banner if request.banner else None,
                    description=request.description if request.description else None,
                    metadatas=metadatas_dict if metadatas_dict else None,
                    is_active=True,
                )
                db.add(new_brand)
                db.commit()
                db.refresh(new_brand)

                # Build response
                brand_proto = brand_pb2.Brand(
                    id=str(new_brand.id),
                    account_id=str(new_brand.account_id) if new_brand.account_id else "",
                    name=new_brand.name,
                    logo=new_brand.logo if new_brand.logo else "",
                    banner=new_brand.banner if new_brand.banner else "",
                    description=new_brand.description if new_brand.description else "",
                    created_at=new_brand.created_at.isoformat() if new_brand.created_at else "",
                    updated_at=new_brand.updated_at.isoformat() if new_brand.updated_at else "",
                    deleted_at=new_brand.deleted_at.isoformat() if new_brand.deleted_at else "",
                )

                if new_brand.is_active is not None:
                    brand_proto.is_active.CopyFrom(BoolValue(value=new_brand.is_active))

                # Convert metadatas dict → Struct
                if new_brand.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(new_brand.metadatas)
                    brand_proto.metadatas.CopyFrom(meta_struct)

                return brand_pb2.CreateBrandResponse(brand=brand_proto)

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            logger.exception("Brand creation failed")
            return brand_pb2.CreateBrandResponse()

    async def GetBrand(self, request, context):
        """Get a single brand by ID."""
        try:
            if not request.id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required")
                return brand_pb2.GetBrandResponse()

            with get_sync_db_session() as db:
                brand = db.query(Brand).filter(Brand.id == UUID(request.id)).first()

                if not brand:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(f"Brand with id {request.id} not found")
                    return brand_pb2.GetBrandResponse()

                # Build response
                brand_proto = brand_pb2.Brand(
                    id=str(brand.id),
                    account_id=str(brand.account_id) if brand.account_id else "",
                    name=brand.name,
                    logo=brand.logo if brand.logo else "",
                    banner=brand.banner if brand.banner else "",
                    description=brand.description if brand.description else "",
                    created_at=brand.created_at.isoformat() if brand.created_at else "",
                    updated_at=brand.updated_at.isoformat() if brand.updated_at else "",
                    deleted_at=brand.deleted_at.isoformat() if brand.deleted_at else "",
                )

                if brand.is_active is not None:
                    brand_proto.is_active.CopyFrom(BoolValue(value=brand.is_active))

                # Convert metadatas dict → Struct
                if brand.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(brand.metadatas)
                    brand_proto.metadatas.CopyFrom(meta_struct)

                return brand_pb2.GetBrandResponse(brand=brand_proto)

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            logger.exception("Brand get failed")
            return brand_pb2.GetBrandResponse()

    async def UpdateBrand(self, request, context):
        """Update a brand."""
        try:
            if not request.id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required for update")
                return brand_pb2.UpdateBrandResponse()

            with get_sync_db_session() as db:
                brand = db.query(Brand).filter(Brand.id == UUID(request.id)).first()

                if not brand:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(f"Brand with id {request.id} not found")
                    return brand_pb2.UpdateBrandResponse()

                # Update scalar fields
                if request.name:
                    brand.name = request.name

                if request.logo:
                    brand.logo = request.logo

                if request.banner:
                    brand.banner = request.banner

                if request.description:
                    brand.description = request.description

                if request.HasField("is_active"):
                    brand.is_active = request.is_active

                # Handle deleted_at (for soft delete/restore)
                if request.deleted_at:
                    if request.deleted_at.lower() in ["null", ""]:
                        brand.deleted_at = None
                    else:
                        try:
                            dt_str = request.deleted_at.replace('Z', '+00:00')
                            dt = datetime.fromisoformat(dt_str)
                            if dt.tzinfo is None:
                                dt = dt.replace(tzinfo=timezone.utc)
                            brand.deleted_at = dt
                        except (ValueError, AttributeError) as e:
                            logger.warning(f"Invalid deleted_at format: {request.deleted_at}, error: {e}")

                # Handle metadatas (merge allowed)
                if request.metadatas is not None:
                    new_meta = struct_to_dict(request.metadatas)
                    if new_meta:
                        current_meta = brand.metadatas or {}
                        current_meta.update(new_meta)
                        brand.metadatas = current_meta

                db.commit()
                db.refresh(brand)

                # Build response
                brand_proto = brand_pb2.Brand(
                    id=str(brand.id),
                    account_id=str(brand.account_id) if brand.account_id else "",
                    name=brand.name,
                    logo=brand.logo if brand.logo else "",
                    banner=brand.banner if brand.banner else "",
                    description=brand.description if brand.description else "",
                    created_at=brand.created_at.isoformat() if brand.created_at else "",
                    updated_at=brand.updated_at.isoformat() if brand.updated_at else "",
                    deleted_at=brand.deleted_at.isoformat() if brand.deleted_at else "",
                )

                if brand.is_active is not None:
                    brand_proto.is_active.CopyFrom(BoolValue(value=brand.is_active))

                # Convert metadatas dict → Struct
                if brand.metadatas:
                    meta_struct = Struct()
                    meta_struct.update(brand.metadatas)
                    brand_proto.metadatas.CopyFrom(meta_struct)

                return brand_pb2.UpdateBrandResponse(brand=brand_proto)

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            logger.exception("Brand update failed")
            return brand_pb2.UpdateBrandResponse()

    async def DeleteBrand(self, request, context):
        """Delete a brand by ID."""
        try:
            if not request.id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("ID is required")
                return brand_pb2.DeleteBrandResponse(success=False)

            with get_sync_db_session() as db:
                brand = db.query(Brand).filter(Brand.id == UUID(request.id)).first()

                if not brand:
                    context.set_code(grpc.StatusCode.NOT_FOUND)
                    context.set_details(f"Brand with id {request.id} not found")
                    return brand_pb2.DeleteBrandResponse(success=False)

                brand.deleted_at = datetime.now(timezone.utc)
                brand.is_active = False
                logger.info(f"Deleted Brand from DB: {request.id}")
                db.commit()
                db.refresh(brand)

                logger.info(f"Deleted Brand from DB: {request.id}")
                return brand_pb2.DeleteBrandResponse(success=True)

        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            logger.exception("Brand deletion failed")
            return brand_pb2.DeleteBrandResponse(success=False)

    async def ListBrands(self, request, context):
        """List brands with filtering and pagination."""
        try:
            with get_sync_db_session() as db:
                query = select(Brand)

                # Handle search_key.fields (ILIKE search on columns)
                if getattr(request, "search_key", None) and request.search_key and request.search_key.fields:
                    search_fields = dict(request.search_key.fields)
                    for key, value in search_fields.items():
                        if key in ["id"]:
                            continue
                        column = getattr(Brand, key, None)
                        if column is not None:
                            val = extract_value(value)
                            col_type = str(column.type).lower()
                            if "varchar" in col_type or "text" in col_type:
                                query = query.where(column.ilike(f"%{val}%"))
                            else:
                                query = query.where(cast(column, String).ilike(f"%{val}%"))

                # Handle search_key.metadatas (ILIKE search in JSONB)
                if getattr(request, "search_key", None) and request.search_key and request.search_key.metadatas:
                    search_meta = struct_to_dict(request.search_key.metadatas)
                    for key, value in search_meta.items():
                        query = query.where(
                            and_(
                                Brand.metadatas.has_key(key),
                                cast(Brand.metadatas[key].astext, String).ilike(f"%{value}%")
                            )
                        )

                # Handle filter.fields (exact match on columns)
                if getattr(request, "filter", None) and request.filter and request.filter.fields:
                    filter_fields = dict(request.filter.fields)
                    for key, value in filter_fields.items():
                        val = extract_value(value)
                        if key in ["id"]:
                            try:
                                query = query.where(getattr(Brand, key) == UUID(str(val)))
                            except (ValueError, TypeError, AttributeError):
                                pass
                        else:
                            column = getattr(Brand, key, None)
                            if column is not None:
                                query = query.where(column == val)

                # Handle filter.metadatas (exact match in JSONB)
                if getattr(request, "filter", None) and request.filter and request.filter.metadatas:
                    filter_meta = struct_to_dict(request.filter.metadatas)
                    for key, value in filter_meta.items():
                        query = query.where(
                            and_(
                                Brand.metadatas.has_key(key),
                                Brand.metadatas[key].astext == str(value)
                            )
                        )

                # Order: newest first (desc)
                query = query.order_by(Brand.created_at.desc().nullslast())

                # Pagination: proto ListBrandsRequest has page, page_size
                page = getattr(request, "page", 1) or 1
                page_size = getattr(request, "page_size", 30) or 30
                if page <= 0:
                    page = 1
                if page_size <= 0:
                    page_size = 30
                offset = (page - 1) * page_size

                # Get total count before pagination
                total = db.execute(select(func.count()).select_from(query.subquery())).scalar() or 0
                
                # Apply pagination
                query = query.offset(offset).limit(page_size)
                result = db.execute(query)
                brands = result.scalars().all()

                # Build response: ListBrandsResponse has brands, total, page, page_size, total_pages
                response = brand_pb2.ListBrandsResponse(
                    total=total,
                    page=page,
                    page_size=page_size,
                    total_pages=(total + page_size - 1) // page_size if page_size else 0,
                )

                for brand in brands:
                    brand_proto = response.brands.add()
                    brand_proto.id = str(brand.id)
                    brand_proto.account_id = str(brand.account_id) if brand.account_id else ""
                    brand_proto.name = brand.name or ""
                    brand_proto.logo = brand.logo or ""
                    brand_proto.banner = brand.banner or ""
                    brand_proto.description = brand.description or ""
                    brand_proto.created_at = brand.created_at.isoformat() if brand.created_at else ""
                    brand_proto.updated_at = brand.updated_at.isoformat() if brand.updated_at else ""
                    brand_proto.deleted_at = brand.deleted_at.isoformat() if brand.deleted_at else ""
                    brand_proto.is_active.CopyFrom(BoolValue(value=brand.is_active if brand.is_active is not None else True))
                    
                    # Convert metadatas dict → Struct
                    if brand.metadatas:
                        brand_proto.metadatas.update(brand.metadatas)

                return response

        except Exception as e:
            logger.exception("Brand list failed")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return brand_pb2.ListBrandsResponse(brands=[], total=0, page=1, page_size=10, total_pages=0)
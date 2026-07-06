from datetime import date, datetime
from decimal import Decimal
import json
import logging
import traceback
from uuid import UUID
from google.protobuf import empty_pb2
import grpc
from generated import product_type_pb2, product_type_pb2_grpc
from helper import orm_to_proto, pydantic_error_to_struct, struct_to_dict
from database import get_db_session
from models import ProductType
from google.protobuf.json_format import MessageToDict
from app.schemas.product_type import ProductTypeCreate
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import JSONB, ENUM
from sqlalchemy import select, cast, String, and_, func
from google.protobuf.struct_pb2 import Struct
from sqlalchemy.inspection import inspect
from app.orm_to_dict import orm_to_dict
from google.protobuf.struct_pb2 import Struct
from google.protobuf.json_format import ParseDict
from sqlalchemy import text

logger = logging.getLogger(__name__)


class ProductTypeService(product_type_pb2_grpc.ProductTypeServiceServicer):

    async def Create(self, request, context):
        try:
            logger.info("Creating ProductType...")
            now = datetime.now()
            year_suffix = str(now.year)[-2:]
            month_suffix = f"{now.month:02d}"

            # Convert proto → dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            logger.info(f"Before Request dict: {request_dict}")

            # Validate with Pydantic
            try:
                validated_data = ProductTypeCreate(**request_dict)
            except ValidationError as e:
                struct_err = pydantic_error_to_struct(e.errors())
                return product_type_pb2.CreateProductTypeResponse(
                    error=product_type_pb2.ErrorResponse(
                        status="error",
                        errors=struct_err
                    )
                )
            
            logger.info(f"Validated data: {validated_data}")

            async with get_db_session() as db:
                order_seq_result = await db.execute(text("SELECT nextval('product_type_lookup_seq')"))
                order_seq = order_seq_result.scalar_one()
                lookup_id = f"PT-{month_suffix}{year_suffix}-{order_seq}"
                validated_data_dict = validated_data.dict()
                validated_data_dict['code'] = lookup_id
                new_acc = ProductType(**validated_data_dict)
                db.add(new_acc)
                await db.commit()
                await db.refresh(new_acc)

            # Convert ORM → Proto
            base_acc = orm_to_proto(new_acc, product_type_pb2.BaseProductType)
            logger.info(f"Created ProductType: {base_acc}")
            return product_type_pb2.CreateProductTypeResponse(data=base_acc)
        except Exception as e:
            traceback.print_exc()
            return product_type_pb2.CreateProductTypeResponse(
                error=product_type_pb2.ErrorResponse(
                    status="error",
                    message=str(e)
                )
            )


    async def Read(self, request, context):
        try:
            async with get_db_session() as db:
                result = await db.get(ProductType, request.id)

                if not result:
                    return product_type_pb2.ReadProductType(data=Struct())

                # ---------------------------
                # Base ProductType
                # ---------------------------
                product_type_obj = result
                response_dict = orm_to_dict(product_type_obj)

                # ---------------------------
                # Return as Struct-compatible dict
                # ---------------------------
                return product_type_pb2.ReadProductType(data=response_dict)

        except Exception as e:
            traceback.print_exc()
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return product_type_pb2.ReadProductType()

        
    async def List(self, request, context):
        try:
            async with get_db_session() as db:

                # -----------------------------
                # Base Query
                # -----------------------------
                query = select(ProductType)

                # -----------------------------
                # Search Fields (Normal Columns)
                # -----------------------------
                for key, value in getattr(request.search_key, "fields", {}).items():

                    if not value:
                        continue

                    column = getattr(ProductType, key, None)

                    if column is None:
                        continue

                    column_type = type(column.type).__name__

                    text_types = [
                        "String",
                        "VARCHAR",
                        "Text",
                        "Unicode",
                        "UnicodeText"
                    ]

                    if column_type in text_types:
                        query = query.where(
                            column.ilike(f"%{value}%")
                        )
                    else:
                        query = query.where(
                            cast(column, String).ilike(f"%{value}%")
                        )

                # -----------------------------
                # Search Metadata (JSONB)
                # -----------------------------
                search_meta = MessageToDict(
                    getattr(request.search_key, "metadatas", Struct())
                )

                for key, value in search_meta.items():

                    if not value:
                        continue

                    query = query.where(
                        and_(
                            ProductType.metadatas.has_key(key),
                            cast(
                                ProductType.metadatas[key].astext,
                                String
                            ).ilike(f"%{value}%")
                        )
                    )

                # -----------------------------
                # Filter Fields (Exact Match)
                # -----------------------------
                for key, value in getattr(request.filter, "fields", {}).items():

                    if value is None:
                        continue

                    column = getattr(ProductType, key, None)

                    if column is None:
                        continue

                    query = query.where(column == value)

                # -----------------------------
                # Filter Metadata (Exact Match)
                # -----------------------------
                filter_meta = MessageToDict(
                    getattr(request.filter, "metadatas", Struct())
                )

                for key, value in filter_meta.items():

                    if value is None:
                        continue

                    query = query.where(
                        and_(
                            ProductType.metadatas.has_key(key),
                            ProductType.metadatas[key].astext == str(value)
                        )
                    )

                # -----------------------------
                # Pagination
                # -----------------------------
                page = request.page or 1
                page_size = request.page_size or 20

                if page < 1:
                    page = 1

                if page_size < 1:
                    page_size = 20

                offset = (page - 1) * page_size

                # -----------------------------
                # Count Query (With Filters)
                # -----------------------------
                count_query = select(func.count()).select_from(
                    query.subquery()
                )

                count_result = await db.execute(count_query)

                total = count_result.scalar_one()

                # -----------------------------
                # Data Query
                # -----------------------------
                data_result = await db.execute(
                    query
                    .offset(offset)
                    .limit(page_size)
                )

                records = data_result.scalars().all()

                # -----------------------------
                # Build Response
                # -----------------------------
                response = product_type_pb2.ProductTypeListResponse()

                for product_type in records:

                    item = response.data.add()

                    item.id = str(product_type.id)

                    item.metadatas = (
                        product_type.metadatas
                        if product_type.metadatas
                        else {}
                    )

                    item.created_at = (
                        product_type.created_at.isoformat()
                        if product_type.created_at
                        else ""
                    )

                    item.updated_at = (
                        product_type.updated_at.isoformat()
                        if product_type.updated_at
                        else ""
                    )

                    item.deleted_at = (
                        product_type.deleted_at.isoformat()
                        if product_type.deleted_at
                        else ""
                    )

                    item.is_active = product_type.is_active

                    item.name = (
                        str(product_type.name)
                        if product_type.name
                        else ""
                    )

                    item.description = (
                        product_type.description
                        if product_type.description
                        else ""
                    )

                    item.code = (
                        product_type.code
                        if product_type.code
                        else ""
                    )

                # -----------------------------
                # Pagination Metadata
                # -----------------------------
                response.total = total
                response.page = page
                response.page_size = page_size

                response.total_pages = (
                    (total + page_size - 1) // page_size
                    if total > 0
                    else 0
                )

                return response

        except Exception as e:

            traceback.print_exc()

            logger.error(
                f"Error listing ProductTypes: {e}",
                exc_info=True
            )

            context.abort(
                context.INTERNAL,
                "Failed to list product types"
            )
    
    async def Update(self, request, context):

        try:
            # Convert Proto → Dict
            request_dict = MessageToDict(
                request,
                preserving_proto_field_name=True
            )

            product_id = request_dict.pop("id", None)
            metadatas = request_dict.pop("metadatas", {})

            if not product_id:
                return product_type_pb2.CreateProductTypeResponse(
                    error=product_type_pb2.ErrorResponse(
                        status="error",
                        message="ID is required"
                    )
                )

            async with get_db_session() as db:

                # -----------------------------
                # Fetch Record (Async Way)
                # -----------------------------
                result = await db.execute(
                    select(ProductType)
                    .where(ProductType.id == product_id)
                )

                acc_obj = result.scalar_one_or_none()

                if not acc_obj:
                    return product_type_pb2.CreateProductTypeResponse(
                        error=product_type_pb2.ErrorResponse(
                            status="error",
                            message="ProductType not found"
                        )
                    )

                logger.info(f"Before Update: {request_dict}")

                # -----------------------------
                # Update Fields Dynamically
                # -----------------------------
                for key, value in request_dict.items():

                    # Prevent overwriting ID
                    if key == "id":
                        continue

                    # Skip None values (optional)
                    if value is None:
                        continue

                    if hasattr(acc_obj, key):
                        setattr(acc_obj, key, value)
                    
                if request.HasField("is_active"):
                    acc_obj.is_active = request.is_active

                # -----------------------------
                # Update Metadata (Merge)
                # -----------------------------
                if metadatas:

                    acc_obj.metadatas = {
                        **(acc_obj.metadatas or {}),
                        **metadatas
                    }

                # -----------------------------
                # Save Changes
                # -----------------------------
                await db.commit()
                await db.refresh(acc_obj)

                # -----------------------------
                # ORM → Proto
                # -----------------------------
                base_acc = orm_to_proto(
                    acc_obj,
                    product_type_pb2.BaseProductType
                )

                return product_type_pb2.CreateProductTypeResponse(
                    data=base_acc
                )

        except Exception as e:

            traceback.print_exc()

            logger.error(f"Update ProductType failed: {e}")

            return product_type_pb2.CreateProductTypeResponse(
                error=product_type_pb2.ErrorResponse(
                    status="error",
                    message="Update failed"
                )
            )        

    async def Delete(self, request, context):

        try:
            async with get_db_session() as db:

                # -----------------------------
                # Fetch Record
                # -----------------------------
                result = await db.execute(
                    select(ProductType)
                    .where(ProductType.id == request.id)
                )

                acc_obj = result.scalar_one_or_none()

                if not acc_obj:
                    return product_type_pb2.ErrorResponse(
                        status="error",
                        message="ProductType not found"
                    )

                # -----------------------------
                # Delete
                # -----------------------------
                await db.delete(acc_obj)
                await db.commit()

                return product_type_pb2.ErrorResponse(
                    status="success",
                    message="Record deleted successfully"
                )

        except Exception as e:

            traceback.print_exc()

            logger.error(f"Delete ProductType failed: {e}")

            return product_type_pb2.ErrorResponse(
                status="error",
                message="Delete failed"
            )
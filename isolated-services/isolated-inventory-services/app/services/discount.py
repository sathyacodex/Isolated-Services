import grpc
from generated import discount_pb2
from generated import discount_pb2_grpc
from models import Discount
from database import get_db_session
from datetime import datetime, timezone
from sqlalchemy import select, cast, String, and_, DateTime, text, func
from google.protobuf.json_format import MessageToDict
from models_enum import DiscountType, DiscountValueType, CurrencyType, ValueType
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy import Integer, Float, Numeric


import logging
logging.basicConfig(level=logging.INFO)

logger = logging.getLogger(__name__)



class DiscountService(discount_pb2_grpc.DiscountServiceServicer):

    async def CreateDiscount(self, request, context):
        try:
            async with get_db_session() as db:
                # Validate account_id is provided and not empty
                if not request.account_id or not request.account_id.strip():
                    await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "account_id is required and cannot be empty")
                    return discount_pb2.DiscountResponse()

                # Proto: WeekSchedule and Validity use string start/end
                schedule_dict = {}
                if request.schedule:
                    for day, ws in request.schedule.items():
                        schedule_dict[day] = {}
                        if ws.start:
                            schedule_dict[day]["start"] = ws.start
                        if ws.end:
                            schedule_dict[day]["end"] = ws.end

                validity_dict = {}
                if request.validity:
                    if request.validity.start:
                        validity_dict["start"] = request.validity.start
                    if request.validity.end:
                        validity_dict["end"] = request.validity.end

                meta_dict = MessageToDict(request.metadatas) if request.metadatas else {}

                try:
                    # request.type, request.value_type, etc. are now strings (e.g., "PRICE", "INTRODUCTORY", "INR", "EXCLUSIVE")
                    db_type = DiscountType[request.type.upper()]
                    db_value_type = DiscountValueType[request.value_type.upper()]
                    db_currency = CurrencyType[request.currency.upper()]
                    db_apply_type = ValueType[request.apply_type.upper()]
                except KeyError as e:
                    await context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"Invalid enum value: {str(e)}. Valid values: type=[PRICE, PERCENTAGE, VARIABLE_PRICE, VARIABLE_PERCENTAGE], value_type=[INTRODUCTORY, PROMOTIONAL, COUPON], currency=[INR, USD, GHS], apply_type=[EXCLUSIVE, INCLUSIVE]")
                    return discount_pb2.DiscountResponse()

                new_discount = Discount(
                    account_id=request.account_id.strip(),
                    code=request.code,
                    name=request.name,
                    type=db_type,
                    value_type=db_value_type,
                    apply_type=db_apply_type,
                    currency=db_currency,
                    value=request.value,
                    discount_rule_id=request.discount_rule_id,
                    schedule=schedule_dict,
                    validity=validity_dict,
                    minimum_subtotal=request.minimum_subtotal,
                    maximum_discount_amount=request.maximum_discount_amount,
                    count=request.count,
                    checkout_only=request.checkout_only,
                    single_use_only=request.single_use_only,
                    metadatas=meta_dict
                )

                db.add(new_discount)
                await db.commit()
                await db.refresh(new_discount)

                # DiscountResponse proto order 1–22
                response = discount_pb2.DiscountResponse(
                    id=str(new_discount.id),
                    account_id=str(new_discount.account_id),
                    code=new_discount.code or "",
                    name=new_discount.name or "",
                    type=new_discount.type.name if new_discount.type else "PRICE",
                    value_type=new_discount.value_type.name if new_discount.value_type else "INTRODUCTORY",
                    currency=new_discount.currency.name if new_discount.currency else "GHS",
                    value=new_discount.value or 0,
                    discount_rule_id=str(new_discount.discount_rule_id or ""),
                    minimum_subtotal=new_discount.minimum_subtotal or 0,
                    maximum_discount_amount=new_discount.maximum_discount_amount or 0,
                    count=new_discount.count or 0,
                    checkout_only=new_discount.checkout_only or False,
                    created_at=new_discount.created_at.isoformat() if new_discount.created_at else "",
                    updated_at=new_discount.updated_at.isoformat() if new_discount.updated_at else "",
                    deleted_at=new_discount.deleted_at.isoformat() if new_discount.deleted_at else "",
                    is_active=new_discount.is_active if new_discount.is_active is not None else True,
                    single_use_only=new_discount.single_use_only or False,
                    apply_type=new_discount.apply_type.name if new_discount.apply_type else "EXCLUSIVE",
                )

                if new_discount.metadatas:
                    response.metadatas.update(new_discount.metadatas)

                if new_discount.schedule:
                    for day, ws in new_discount.schedule.items():
                        day_ws = response.schedule[day]
                        if ws.get("start"):
                            day_ws.start = ws["start"]
                        if ws.get("end"):
                            day_ws.end = ws["end"]

                if new_discount.validity:
                    if new_discount.validity.get("start"):
                        response.validity.start = new_discount.validity["start"]
                    if new_discount.validity.get("end"):
                        response.validity.end = new_discount.validity["end"]

                return response

        except Exception as e:
            logger.exception("Discount creation failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return discount_pb2.DiscountResponse()
        
    async def GetDiscount(self, request, context):
        try:
            async with get_db_session() as db:
                result = await db.get(Discount, request.id)

                if not result:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Discount not found")
                    return

                # Proto: WeekSchedule and Validity use string start/end
                response = discount_pb2.DiscountResponse()
                response.id = str(result.id)
                response.account_id = str(result.account_id) if result.account_id else ""
                response.code = result.code or ""
                response.name = result.name or ""
                response.type = result.type.name if result.type else "PRICE"
                response.value_type = result.value_type.name if result.value_type else "INTRODUCTORY"
                response.currency = result.currency.name if result.currency else "GHS"
                response.value = result.value or 0
                response.discount_rule_id = str(result.discount_rule_id or "")
                response.minimum_subtotal = result.minimum_subtotal or 0
                response.maximum_discount_amount = result.maximum_discount_amount or 0
                response.count = result.count or 0
                response.checkout_only = result.checkout_only or False
                response.created_at = result.created_at.isoformat() if result.created_at else ""
                response.updated_at = result.updated_at.isoformat() if result.updated_at else ""
                response.deleted_at = result.deleted_at.isoformat() if result.deleted_at else ""
                response.is_active = result.is_active if result.is_active is not None else True
                response.single_use_only = result.single_use_only or False
                response.apply_type = result.apply_type.name if result.apply_type else "EXCLUSIVE"

                if result.schedule:
                    for day, ws in result.schedule.items():
                        day_ws = response.schedule[day]
                        if ws.get("start"):
                            day_ws.start = ws["start"]
                        if ws.get("end"):
                            day_ws.end = ws["end"]

                if result.validity:
                    if result.validity.get("start"):
                        response.validity.start = result.validity["start"]
                    if result.validity.get("end"):
                        response.validity.end = result.validity["end"]

                if result.metadatas:
                    response.metadatas.update(result.metadatas)

                return response

        except Exception as e:
            logger.exception("Get discount failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return discount_pb2.DiscountResponse()


    async def UpdateDiscount(self, request, context):
        try:
            async with get_db_session() as db:
                discount: Discount = await db.get(Discount, request.id)

                if not discount:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Discount not found")
                    return

                # Proto: WeekSchedule and Validity use string start/end
                schedule_dict = {}
                if getattr(request, "schedule", None):
                    for day, ws in request.schedule.items():
                        ws_dict = {}
                        if ws.start:
                            ws_dict["start"] = ws.start
                        if ws.end:
                            ws_dict["end"] = ws.end
                        schedule_dict[day] = ws_dict

                existing_validity = discount.validity or {}
                if getattr(request, "validity", None):
                    if request.validity.start:
                        existing_validity["start"] = request.validity.start
                    if request.validity.end:
                        existing_validity["end"] = request.validity.end
                discount.validity = existing_validity

                # Update metadatas (merge)
                if request.metadatas is not None:
                    new_meta = MessageToDict(request.metadatas)
                    current_meta = discount.metadatas or {}
                    current_meta.update(new_meta)
                    discount.metadatas = current_meta

                if request.code:
                    discount.code = request.code
                if request.name:
                    discount.name = request.name
                if request.type is not None:
                    try:
                        discount.type = DiscountType[request.type.upper()]
                    except KeyError:
                        await context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"Invalid type: {request.type}. Must be one of: PRICE, PERCENTAGE, VARIABLE_PRICE, VARIABLE_PERCENTAGE")
                        return
                if request.value_type is not None:
                    try:
                        discount.value_type = DiscountValueType[request.value_type.upper()]
                    except KeyError:
                        await context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"Invalid value_type: {request.value_type}. Must be one of: INTRODUCTORY, PROMOTIONAL, COUPON")
                        return
                if request.apply_type is not None:
                    try:
                        discount.apply_type = ValueType[request.apply_type.upper()]
                    except KeyError:
                        await context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"Invalid apply_type: {request.apply_type}. Must be one of: EXCLUSIVE, INCLUSIVE")
                        return
                if request.currency is not None:
                    try:
                        discount.currency = CurrencyType[request.currency.upper()]
                    except KeyError:
                        await context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"Invalid currency: {request.currency}. Must be one of: INR, USD, GHS")
                        return
                if request.value is not None:
                    discount.value = request.value
                if request.discount_rule_id is not None and request.discount_rule_id:
                    discount.discount_rule_id = request.discount_rule_id
                if request.minimum_subtotal is not None:
                    discount.minimum_subtotal = request.minimum_subtotal
                if request.maximum_discount_amount is not None:
                    discount.maximum_discount_amount = request.maximum_discount_amount
                if request.count is not None:
                    discount.count = request.count
                if request.checkout_only is not None:
                    discount.checkout_only = request.checkout_only
                if request.single_use_only is not None:
                    discount.single_use_only = request.single_use_only

                existing_schedule = discount.schedule or {}
                for day, ws in schedule_dict.items():
                    existing_day = existing_schedule.get(day, {})
                    if "start" in ws:
                        existing_day["start"] = ws["start"]
                    if "end" in ws:
                        existing_day["end"] = ws["end"]
                    existing_schedule[day] = existing_day
                discount.schedule = existing_schedule

                await db.commit()
                await db.refresh(discount)

                # DiscountResponse proto order 1–22; schedule/validity are string start/end
                response = discount_pb2.DiscountResponse()
                response.id = str(discount.id)
                response.account_id = str(discount.account_id) if discount.account_id else ""
                response.code = discount.code or ""
                response.name = discount.name or ""
                response.type = discount.type.name if discount.type else "PRICE"
                response.value_type = discount.value_type.name if discount.value_type else "INTRODUCTORY"
                response.currency = discount.currency.name if discount.currency else "GHS"
                response.value = discount.value or 0
                response.discount_rule_id = str(discount.discount_rule_id or "")
                response.minimum_subtotal = discount.minimum_subtotal or 0
                response.maximum_discount_amount = discount.maximum_discount_amount or 0
                response.count = discount.count or 0
                response.checkout_only = discount.checkout_only or False
                response.created_at = discount.created_at.isoformat() if discount.created_at else ""
                response.updated_at = discount.updated_at.isoformat() if discount.updated_at else ""
                response.deleted_at = discount.deleted_at.isoformat() if discount.deleted_at else ""
                response.is_active = discount.is_active if discount.is_active is not None else True
                response.single_use_only = discount.single_use_only or False
                response.apply_type = discount.apply_type.name if discount.apply_type else "EXCLUSIVE"

                if discount.metadatas:
                    response.metadatas.update(discount.metadatas)

                if discount.schedule:
                    for day, ws in discount.schedule.items():
                        day_ws = response.schedule[day]
                        if ws.get("start"):
                            day_ws.start = ws["start"]
                        if ws.get("end"):
                            day_ws.end = ws["end"]

                if discount.validity:
                    if discount.validity.get("start"):
                        response.validity.start = discount.validity["start"]
                    if discount.validity.get("end"):
                        response.validity.end = discount.validity["end"]

                return response

        except Exception as e:
            logger.exception("Discount update failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return discount_pb2.DiscountResponse()
        
    async def DeleteDiscount(self, request, context):
        try:
            async with get_db_session() as db:
                discount = await db.get(Discount, request.id)

                if not discount:
                    await context.abort(grpc.StatusCode.NOT_FOUND, "Discount not found")
                    return

                discount.is_active = False
                discount.deleted_at = datetime.now(timezone.utc) 

                await db.commit()
                await db.refresh(discount)

                return discount_pb2.DeleteDiscountResponse(success=True)

        except Exception as e:
            logger.exception("Discount deletion failed")
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            return discount_pb2.DeleteDiscountResponse(success=False)    

    async def ListDiscount(self, request, context):
        try:
            async with get_db_session() as db:
                query = select(Discount)

                # Handle search_key.fields (map<string, string>)
                if getattr(request, "search_key", None) and request.search_key:
                    for key, value in getattr(request.search_key, "fields", {}).items():
                        if key in ["type", "value_type", "currency", "apply_type"]:
                            continue 
                        column = getattr(Discount, key, None)
                        if column is not None:
                            col_type = column.type
                            if isinstance(col_type, String):
                                query = query.where(column.ilike(f"%{value}%"))

                            elif isinstance(col_type, (Integer, Float, Numeric)):
                                query = query.where(cast(column, String).ilike(f"%{value}%"))

                            else:
                                query = query.where(cast(column, String).ilike(f"%{value}%"))
        

                # --- search_key.metadatas (Struct) - search in metadatas field ---
                if getattr(request, "search_key", None) and getattr(request.search_key, "metadatas", None):
                    try:
                        search_meta = MessageToDict(request.search_key.metadatas)
                    except Exception:
                        search_meta = {}
                    for k, v in (search_meta or {}).items():
                        try:
                            query = query.where(
                                and_(
                                    Discount.metadatas.has_key(k),
                                    cast(Discount.metadatas[k].astext, String).ilike(f"%{v}%")
                                )
                            )
                        except Exception:
                            query = query.where(cast(Discount.metadatas[k].astext, String) == str(v))


                # NOTE: The proto FieldFilter only has 'fields' and 'metadatas', not 'validity' or 'schedule'
                # If you need to search by validity/schedule, update the proto to include them in FieldFilter
                # or pass them through metadatas/fields as strings
                # For now, this code will only execute if the proto is extended
                
                # Search validity (if FieldFilter proto is extended; validity uses string start/end)
                if getattr(request, "search_key", None) and request.search_key:
                    validity = getattr(request.search_key, "validity", None)
                    if validity and (getattr(validity, "start", None) or getattr(validity, "end", None)):
                        try:
                            start_dt = datetime.fromisoformat(validity.start.replace("Z", "+00:00")) if getattr(validity, "start", None) else None
                            if start_dt and start_dt.tzinfo is None:
                                start_dt = start_dt.replace(tzinfo=timezone.utc)
                        except (ValueError, TypeError):
                            start_dt = None
                        try:
                            end_dt = datetime.fromisoformat(validity.end.replace("Z", "+00:00")) if getattr(validity, "end", None) else None
                            if end_dt and end_dt.tzinfo is None:
                                end_dt = end_dt.replace(tzinfo=timezone.utc)
                        except (ValueError, TypeError):
                            end_dt = None
                        if start_dt:
                            query = query.where(text("(validity->>'end')::timestamptz >= :start")).params(start=start_dt)
                        if end_dt:
                            query = query.where(cast(Discount.validity["start"].astext, TIMESTAMP(timezone=True)) <= end_dt)

                # Search schedule (if FieldFilter proto is extended; WeekSchedule uses string start/end)
                if getattr(request, "search_key", None) and request.search_key:
                    schedule = getattr(request.search_key, "schedule", None)
                    if schedule:
                        for day, ws in schedule.items():
                            try:
                                start_ts = datetime.fromisoformat(ws.start.replace("Z", "+00:00")) if getattr(ws, "start", None) else None
                            except (ValueError, TypeError):
                                start_ts = None
                            try:
                                end_ts = datetime.fromisoformat(ws.end.replace("Z", "+00:00")) if getattr(ws, "end", None) else None
                            except (ValueError, TypeError):
                                end_ts = None
                            query = query.where(Discount.schedule.has_key(day))
                            if start_ts:
                                query = query.where(cast(Discount.schedule[day]["end"].astext, DateTime) >= start_ts.replace(tzinfo=None))
                            if end_ts:
                                query = query.where(cast(Discount.schedule[day]["start"].astext, DateTime) <= end_ts.replace(tzinfo=None))
                
                # Handle filter.fields (map<string, string>)
                if getattr(request, "filter", None) and request.filter:
                    for key, value in getattr(request.filter, "fields", {}).items():
                        column = getattr(Discount, key, None)
                        if column is not None:
                            col_type = column.type
                            if isinstance(col_type, String):
                                query = query.where(column == str(value))  # exact match
                            elif isinstance(col_type, (Integer, Float, Numeric)):
                                query = query.where(column == float(value))  # exact numeric match
                            else:
                                query = query.where(column == value)

                # --- filter.metadatas (Struct) - filter in metadatas field ---
                if getattr(request, "filter", None) and getattr(request.filter, "metadatas", None):
                    try:
                        filter_meta = MessageToDict(request.filter.metadatas)
                    except Exception:
                        filter_meta = {}
                    for k, v in (filter_meta or {}).items():
                        try:
                            query = query.where(
                                and_(
                                    Discount.metadatas.has_key(k),
                                    Discount.metadatas[k].astext == str(v)
                                )
                            )
                        except Exception:
                            query = query.where(cast(Discount.metadatas[k].astext, String) == str(v))

                # Filter schedule (if FieldFilter proto is extended; WeekSchedule uses string start/end)
                if getattr(request, "filter", None) and request.filter:
                    schedule = getattr(request.filter, "schedule", None)
                    if schedule:
                        for day, ws in schedule.items():
                            try:
                                start_ts = datetime.fromisoformat(ws.start.replace("Z", "+00:00")) if getattr(ws, "start", None) else None
                            except (ValueError, TypeError):
                                start_ts = None
                            try:
                                end_ts = datetime.fromisoformat(ws.end.replace("Z", "+00:00")) if getattr(ws, "end", None) else None
                            except (ValueError, TypeError):
                                end_ts = None
                            query = query.where(Discount.schedule.has_key(day))
                            if start_ts:
                                query = query.where(cast(Discount.schedule[day]["end"].astext, DateTime) >= start_ts.replace(tzinfo=None))
                            if end_ts:
                                query = query.where(cast(Discount.schedule[day]["start"].astext, DateTime) <= end_ts.replace(tzinfo=None))

                # Filter validity (if FieldFilter proto is extended; Validity uses string start/end)
                if getattr(request, "filter", None) and request.filter:
                    validity = getattr(request.filter, "validity", None)
                    if validity and (getattr(validity, "start", None) or getattr(validity, "end", None)):
                        try:
                            start_dt = datetime.fromisoformat(validity.start.replace("Z", "+00:00")) if getattr(validity, "start", None) else None
                            if start_dt and start_dt.tzinfo is None:
                                start_dt = start_dt.replace(tzinfo=timezone.utc)
                        except (ValueError, TypeError):
                            start_dt = None
                        try:
                            end_dt = datetime.fromisoformat(validity.end.replace("Z", "+00:00")) if getattr(validity, "end", None) else None
                            if end_dt and end_dt.tzinfo is None:
                                end_dt = end_dt.replace(tzinfo=timezone.utc)
                        except (ValueError, TypeError):
                            end_dt = None
                        if start_dt:
                            query = query.where(text("(validity->>'end')::timestamptz >= :start")).params(start=start_dt)
                        if end_dt:
                            query = query.where(cast(Discount.validity["start"].astext, TIMESTAMP(timezone=True)) <= end_dt)


                # Handle enum search fields from search_key.fields (map<string, string>)
                if getattr(request, "search_key", None) and request.search_key and getattr(request.search_key, "fields", None):
                    search_fields = dict(request.search_key.fields) if request.search_key.fields else {}
                    search_type_str = search_fields.get("type")  # "PRICE" or "price"
                    search_value_type_str = search_fields.get("value_type")
                    search_currency_str = search_fields.get("currency")
                    search_apply_type_str = search_fields.get("apply_type")

                    if search_type_str:
                        try:
                            query = query.where(Discount.type == DiscountType[search_type_str.upper()])
                        except KeyError:
                            pass  # Invalid enum value, skip
                                            
                    if search_value_type_str:
                        try:
                            query = query.where(Discount.value_type == DiscountValueType[search_value_type_str.upper()])
                        except KeyError:
                            pass

                    if search_currency_str:
                        try:
                            query = query.where(Discount.currency == CurrencyType[search_currency_str.upper()])
                        except KeyError:
                            pass
                    
                    if search_apply_type_str:
                        try:
                            query = query.where(Discount.apply_type == ValueType[search_apply_type_str.upper()])
                        except KeyError:
                            pass

                # --- FILTER ENUMS (exact match) - from filter.fields (map<string, string>)
                if getattr(request, "filter", None) and request.filter and getattr(request.filter, "fields", None):
                    filter_fields = dict(request.filter.fields) if request.filter.fields else {}
                    filter_type = filter_fields.get("type")
                    filter_value_type = filter_fields.get("value_type")
                    filter_currency = filter_fields.get("currency")
                    filter_apply_type = filter_fields.get("apply_type")

                    if filter_type:
                        try:
                            query = query.where(Discount.type == DiscountType[filter_type.upper()])
                        except KeyError:
                            pass

                    if filter_value_type:
                        try:
                            query = query.where(Discount.value_type == DiscountValueType[filter_value_type.upper()])
                        except KeyError:
                            pass

                    if filter_currency:
                        try:
                            query = query.where(Discount.currency == CurrencyType[filter_currency.upper()])
                        except KeyError:
                            pass

                    if filter_apply_type:
                        try:
                            query = query.where(Discount.apply_type == ValueType[filter_apply_type.upper()])
                        except KeyError:
                            pass

                # Order: newest first (desc)
                query = query.order_by(Discount.created_at.desc().nullslast())

                # page means page number, page_size means page size
                page = getattr(request, "page", 1) if getattr(request, "page", 0) > 0 else 1
                page_size = getattr(request, "page_size", 20) if getattr(request, "page_size", 0) > 0 else 20
                offset = (page - 1) * page_size

                # Get total count before pagination
                total_count_query = select(func.count()).select_from(query.subquery())
                total_count_result = await db.execute(total_count_query)
                total_count = total_count_result.scalar() or 0

                # Apply pagination
                query = query.offset(offset).limit(page_size)

                result = await db.execute(query)
                discounts = result.scalars().all()

                response = discount_pb2.ListDiscountResponse()
                response.total = total_count
                response.page = page
                response.page_size = page_size
                response.total_pages = (total_count + page_size - 1) // page_size
                for d in discounts:
                    item = response.items.add()
                    # DiscountResponse proto order 1–22; schedule/validity use string start/end
                    item.id = str(d.id)
                    item.account_id = str(d.account_id) if d.account_id else ""
                    item.code = d.code or ""
                    item.name = d.name or ""
                    item.type = d.type.name if d.type else "PRICE"
                    item.value_type = d.value_type.name if d.value_type else "INTRODUCTORY"
                    item.currency = d.currency.name if d.currency else "GHS"
                    item.value = d.value or 0
                    item.discount_rule_id = str(d.discount_rule_id or "")
                    item.minimum_subtotal = d.minimum_subtotal or 0
                    item.maximum_discount_amount = d.maximum_discount_amount or 0
                    item.count = d.count or 0
                    item.checkout_only = d.checkout_only or False
                    item.created_at = d.created_at.isoformat() if d.created_at else ""
                    item.updated_at = d.updated_at.isoformat() if d.updated_at else ""
                    item.deleted_at = d.deleted_at.isoformat() if d.deleted_at else ""
                    item.is_active = d.is_active if d.is_active is not None else True
                    item.single_use_only = d.single_use_only or False
                    item.apply_type = d.apply_type.name if d.apply_type else "EXCLUSIVE"

                    if d.schedule:
                        for day, ws in d.schedule.items():
                            day_ws = item.schedule[day]
                            if ws.get("start"):
                                day_ws.start = ws["start"]
                            if ws.get("end"):
                                day_ws.end = ws["end"]

                    if d.validity:
                        if d.validity.get("start"):
                            item.validity.start = d.validity["start"]
                        if d.validity.get("end"):
                            item.validity.end = d.validity["end"]

                    if d.metadatas:
                        item.metadatas.update(d.metadatas)
                
                return response

        except Exception as e:
            logger.error(f"Error in ListDiscount: {str(e)}")
            import traceback
            traceback.print_exc()
            await context.abort(grpc.StatusCode.INTERNAL, str(e))
            # Return empty response on error
            return discount_pb2.ListDiscountResponse(
                items=[],
                total=0,
                page=getattr(request, "page", 1) if hasattr(request, "page") else 1,
                page_size=getattr(request, "page_size", 20) if hasattr(request, "page_size") else 20,
                total_pages=0
            )
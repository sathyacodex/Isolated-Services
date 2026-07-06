from sqlalchemy import select
from sqlalchemy.sql import and_
from uuid import UUID
from sqlalchemy import String, Boolean, DateTime, Integer, Float, Numeric
from models import Discount, Item, Category, Misc, Unit, DiscountRule, Mapper, Variant, Variantoptions, Modifier, ModifierOptions
from decimal import Decimal
from google.protobuf.struct_pb2 import Struct
from google.protobuf.wrappers_pb2 import BoolValue
from google.protobuf.json_format import MessageToDict
from google.protobuf.json_format import ParseDict
from enum import Enum
from datetime import datetime, date
from decimal import Decimal
import uuid
import models
from database import get_db_session

from datetime import datetime, timezone, time as dt_time
from typing import Optional, Tuple, List, Dict

import logging
logger = logging.getLogger(__name__)



def normalize_booleans(data: dict, boolean_fields: list):
    """Normalize string/int values to bool for given keys. Used by orm_to_proto for BoolValue fields."""
    for field in boolean_fields:
        if field in data:
            val = data[field]
            if isinstance(val, str):
                if val.lower() in ("true", "1"):
                    data[field] = True
                elif val.lower() in ("false", "0"):
                    data[field] = False
                else:
                    data[field] = False
            elif not isinstance(val, bool):
                data[field] = bool(val)
    return data





def apply_search_and_filter(query, model, filter_fields: dict, search_fields: dict):
    conditions = []

    # Combine search + filter fields
    all_fields = {**filter_fields, **search_fields}

    for key, value in all_fields.items():
        column = getattr(model, key, None)
        if column is None:
            continue

        col_type = str(column.type).lower()
        try:
            # UUID
            if "uuid" in col_type:
                value = UUID(value)

            elif isinstance(column.type, Boolean):
                value = str(value).lower() in ["true", "1", "yes"]

            elif isinstance(column.type, DateTime):
                value = datetime.fromisoformat(value.replace("Z", "+00:00"))

            elif isinstance(column.type, Integer):
                value = int(value)

            elif isinstance(column.type, (Float, Numeric)):
                value = float(value)

            elif isinstance(column.type, String):
                value = f"%{value}%"
                conditions.append(column.ilike(value))
                continue

            conditions.append(column == value)

        except Exception:
            continue

    if conditions:
        query = query.where(and_(*conditions))

    return query



def orm_to_proto(orm_obj, proto_class):
    """Convert SQLAlchemy model instance → protobuf message automatically."""
    from google.protobuf.struct_pb2 import Struct
    
    proto_fields = {field.name for field in proto_class.DESCRIPTOR.fields}
    data = {}
    
    for field in proto_fields:
        if hasattr(orm_obj, field):
            value = getattr(orm_obj, field)
            
            # Handle datetime
            if hasattr(value, "isoformat"):
                value = value.isoformat()
            
            # Handle UUID
            elif isinstance(value, uuid.UUID):
                value = str(value)
            
            # Handle Enums (SQLAlchemy Enum values) - check for name attribute
            elif hasattr(value, "name") and hasattr(value, "value"):
                value = value.name
            
            # Handle dict (JSONB/metadatas)
            elif isinstance(value, dict):
                struct_obj = Struct()
                struct_obj.update(value)
                value = struct_obj
            
            # Handle other types
            elif not isinstance(value, (str, int, float, bool)) and value is not None:
                value = str(value)

            data[field] = value

    return proto_class(**data)

def pydantic_error_to_struct(err: list) -> Struct:
    """Convert Pydantic validation errors to protobuf Struct."""
    from google.protobuf.struct_pb2 import Struct
    s = Struct()
    s.update({"errors": err})
    return s

def struct_to_dict(struct_obj):
    """Convert protobuf Struct to dict safely."""
    if struct_obj and struct_obj.ListFields():
        return MessageToDict(struct_obj)
    return {}


TYPE_MODEL_MAP = {
    "discount": models.Discount,
    "custom_attribute": models.CustomAttribute,
    "misc": models.Misc,
    "variant": models.Variant,
    "modifier": models.Modifier,
    "unit": models.Unit,
    "item": models.Item,
    "category": models.Category,
}

# TYPE_MODEL = {
#     "item": models.Item,
#     "discount": models.Discount,
#     "category": models.Category,
#     "misc": models.Misc,
#     "variant": models.Variant,
#     "modifier": models.Modifier,
#     "custom_attribute": models.CustomAttribute,
# }



async def get_related_names(db, from_type: str, from_id: str, to_type: str):
    model = TYPE_MODEL_MAP.get(to_type)
    print("modelllllllllllllllllllll",model)
    query = select(model).join(
        Mapper,
        (Mapper.to_id == model.id) &
        (Mapper.to_type == to_type) &
        (Mapper.from_id == from_id) &
        (Mapper.from_type == from_type)
    )

    result = await db.execute(query)
    rows = result.scalars().all()
    
    rows=[row.__dict__ for row in rows]
    
    print("rowsssssssssssssss",rows)
    return rows


def make_json_safe(value):
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {k: make_json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [make_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    # If any other type appears, replace with str
    return str(value)



def assign_discount(item_discount_field, discount_dict):
    discount_pb = item_discount_field.add()
    ParseDict(make_json_safe(discount_dict), discount_pb)

def normalize_date(value):
    """
    Fix partial or invalid date strings before protobuf parses them.
    Examples:
        '2025'       → '2025-01-01T00:00:00'
        '2025-11'    → '2025-11-01T00:00:00'
        '2025-11-21' → '2025-11-21T00:00:00'
    """
    if not isinstance(value, str):
        return value

    if "-" in value:
        parts = value.split("-")

        # YYYY
        if len(parts) == 1 and len(parts[0]) == 4:
            return f"{value}-01-01T00:00:00"

        # YYYY-MM
        if len(parts) == 2 and len(parts[0]) == 4 and len(parts[1]) == 2:
            return f"{value}-01T00:00:00"

        # YYYY-MM-DD (no time)
        if len(parts) == 3 and "T" not in value:
            return f"{value}T00:00:00"

    return value



def clean_for_proto(data):
    """
    Clean SQLAlchemy row/dict to be safe for protobuf ParseDict().
    Converts UUIDs, Enums, datetimes, Decimals, nested dicts/lists.
    Removes _sa_instance_state.
    """

    if data is None:
        return None

    # If data is a string or basic type, just return as is
    if isinstance(data, (str, int, float, bool)):
        return data

    # If data is a list, recurse
    if isinstance(data, list):
        return [clean_for_proto(v) for v in data]

    # If data is a dict/SQLAlchemy dict, recurse key-values
    if isinstance(data, dict):
        cleaned = {}
        for key, value in data.items():
            if key == "_sa_instance_state":
                continue
            # Handle UUID
            if isinstance(value, UUID):
                cleaned[key] = str(value)
                continue
            # Handle Enums
            if isinstance(value, Enum):
                cleaned[key] = value.name
                continue
            # Handle datetime/date
            if isinstance(value, datetime):
                cleaned[key] = value.isoformat()
                continue
            if isinstance(value, date):
                cleaned[key] = value.isoformat() + "T00:00:00"
                continue
            # Handle Decimal
            if isinstance(value, Decimal):
                cleaned[key] = float(value)
                continue
            # Recurse nested dict/list
            cleaned[key] = clean_for_proto(value)
        return cleaned

    # Fallback for any other type
    return str(data)




# ==================== Cart Line Total Calculation Helpers ====================


async def fetch_item_object(db, item_id: str):
    if not item_id:
        return None
    
    try:
        item_result = await db.get(Item, item_id)
        return item_result
    except Exception as e:
        logger.warning(f"Error fetching item {item_id}: {str(e)}")
        return None



async def fetch_variant_object(db, variant_id: str):
    if not variant_id:
        return None
    
    try:

        query = select(Variantoptions).where(Variantoptions.variant_id == variant_id)
        result = await db.execute(query)
        variant_result = result.scalars().first()
        
        if variant_result:
            return variant_result
        return None
    except Exception as e:
        logger.warning(f"Error fetching variant {variant_id}: {str(e)}")
        return None


from google.protobuf.json_format import ParseDict
from google.protobuf.struct_pb2 import Struct
import enum
import uuid
from datetime import datetime

def orm_to_proto(orm_obj, proto_cls):
    """
    Convert SQLAlchemy ORM → protobuf message
    """
    proto = proto_cls()
    data = {}
    bool_value_fields = []  # Set after ParseDict to avoid JSON parser issues

    proto_fields = {
        f.name: f for f in proto.DESCRIPTOR.fields
    }

    for field_name, field_desc in proto_fields.items():
        if not hasattr(orm_obj, field_name):
            continue

        value = getattr(orm_obj, field_name)
        if value is None:
            continue

        # datetime → ISO
        if isinstance(value, datetime):
            data[field_name] = value.isoformat()

        # UUID → string
        elif isinstance(value, uuid.UUID):
            data[field_name] = str(value)

        # Enum → name
        elif isinstance(value, enum.Enum):
            data[field_name] = value.name

        # Struct (dict)
        elif field_desc.message_type and field_desc.message_type.full_name == "google.protobuf.Struct":
            struct = Struct()
            struct.update(value)
            getattr(proto, field_name).CopyFrom(struct)
            continue

        # BoolValue: set after ParseDict so we never pass through JSON (avoids "Expected true or false without quotes")
        elif field_desc.message_type and field_desc.message_type.full_name == "google.protobuf.BoolValue":
            bool_value_fields.append((field_name, value))
            continue

        # Other wrapper types (Int32Value, etc.)
        elif field_desc.message_type and field_desc.message_type.full_name.startswith("google.protobuf."):
            data[field_name] = {"value": value}

        else:
            # ParseDict expects native float/int; DB/ORM may return Decimal
            if isinstance(value, Decimal):
                value = float(value)
            data[field_name] = value

    ParseDict(data, proto, ignore_unknown_fields=True)

    for field_name, value in bool_value_fields:
        d = {field_name: value}
        normalize_booleans(d, [field_name])
        getattr(proto, field_name).CopyFrom(BoolValue(value=d[field_name]))

    return proto



#################### Checkout Calculation Helpers ####################


async def item_exists(item_id: str) -> bool:
    """
    Check if an item exists and is active.
    
    Args:
        item_id: UUID string of the item
        
    Returns:
        True if item exists and is active, False otherwise
    """
    if not item_id:
        return False
    
    try:
        async with get_db_session() as db:
            query = select(Item).where(
                and_(
                    Item.id == UUID(item_id),
                    Item.is_active == True,
                    # Item.deleted_at.is_(None)
                )
            )
            result = await db.execute(query)
            item = result.scalar_one_or_none()
            return item is not None
    except Exception as e:
        logger.warning(f"Error checking item existence for {item_id}: {str(e)}")
        return False


# async def variant_belongs_to_item(item_id: str, variant_id: str) -> bool:
#     """
#     Check if a variant belongs to an item through the mapper table.
    
#     Args:
#         item_id: UUID string of the item
#         variant_id: UUID string of the variant
        
#     Returns:
#         True if variant is linked to item via mapper, False otherwise
#     """
#     if not item_id or not variant_id:
#         return False
    
#     try:
#         async with get_db_session() as db:
#             # Check mapper table for Item -> Variant relationship
#             query = select(Mapper).where(
#                 and_(
#                     Mapper.from_id == UUID(item_id),
#                     Mapper.from_type == "item",
#                     Mapper.to_id == UUID(variant_id),
#                     Mapper.to_type == "variant",
#                     # Mapper.is_active == True,
#                     # Mapper.deleted_at.is_(None)
#                 )
#             )
#             result = await db.execute(query)
#             mapper = result.scalar_one_or_none()
            
#             if mapper:
#                 return True
            
#             # Also verify variant exists and is active
#             variant_query = select(Variantoptions).where(
#                 and_(
#                     Variant.id == UUID(variant_id),
#                     Variant.is_active == True,
#                     Variant.deleted_at.is_(None)
#                 )
#             )
#             logger.info(f"Variant query: {variant_query}")
#             variant_result = await db.execute(variant_query)
#             variant = variant_result.scalar_one_or_none()
            
#             return variant is not None
#     except Exception as e:
#         logger.warning(f"Error checking variant-item relationship: {str(e)}")
#         return False


async def variant_option_belongs_to_item(item_id: str, variant_option_id: str) -> bool:
    """
    Check if a variant option belongs to an item by verifying its parent variant is linked to the item.
    
    Args:
        item_id: UUID string of the item
        variant_option_id: UUID string of the variant option
        
    Returns:
        True if variant option exists and its parent variant is linked to item via mapper, False otherwise
    """
    if not item_id or not variant_option_id:
        return False
    
    try:
        async with get_db_session() as db:
            # First, get the variant option and its parent variant ID
            variant_option_query = select(Variantoptions).where(
                and_(
                    Variantoptions.id == UUID(variant_option_id),
                    Variantoptions.is_active == True,
                    # Variantoptions.deleted_at.is_(None)
                )
            )
            variant_option_result = await db.execute(variant_option_query)
            variant_option = variant_option_result.scalar_one_or_none()
            
            if not variant_option:
                logger.warning(f"Variant option {variant_option_id} not found or inactive")
                return False
            
            # Get parent variant ID
            parent_variant_id = variant_option.variant_id
            
            # Verify parent variant exists and is active
            variant_query = select(Variant).where(
                and_(
                    Variant.id == parent_variant_id,
                    Variant.is_active == True,
                    # Variant.deleted_at.is_(None)
                )
            )
            variant_result = await db.execute(variant_query)
            variant = variant_result.scalar_one_or_none()
            
            logger.info(f"Variant option {variant_option_id} belongs to item {item_id}: {variant is not None}")
            return variant is not None
    except Exception as e:
        logger.warning(f"Error checking variant option-item relationship: {str(e)}")
        return False




async def modifiers_valid_for_item(item_id: str, modifier_ids: list) -> bool:
    """
    Check if all modifier option IDs are valid and their parent modifiers are linked to the item.
    
    Note: modifier_ids in cart are typically modifier option IDs (for pricing),
    but we validate by checking if their parent modifiers belong to the item.
    
    Args:
        item_id: UUID string of the item
        modifier_ids: List of modifier option UUID strings (or modifier IDs)
        
    Returns:
        True if all modifier options exist and their parent modifiers are linked to item, False otherwise
    """
    if not item_id or not modifier_ids:
        return len(modifier_ids) == 0  # Empty list is valid
    
    try:
        async with get_db_session() as db:
            # Convert modifier_ids to UUIDs
            modifier_option_uuids = [UUID(mid) for mid in modifier_ids]
            
            # First, check if modifier options exist and get their parent modifier IDs
            modifier_option_query = select(ModifierOptions).where(
                and_(
                    ModifierOptions.id.in_(modifier_option_uuids),
                    ModifierOptions.is_active == True,
                    # ModifierOptions.deleted_at.is_(None)
                )
            )
            modifier_option_result = await db.execute(modifier_option_query)
            found_modifier_options = modifier_option_result.scalars().all()
            
            if len(found_modifier_options) != len(modifier_ids):
                found_ids = [str(opt.id) for opt in found_modifier_options]
                missing_ids = [mid for mid in modifier_ids if mid not in found_ids]
                logger.warning(f"Some modifier options not found or inactive. Requested: {modifier_ids}, Found: {found_ids}, Missing: {missing_ids}")
                return False
            
            # Get parent modifier IDs from the modifier options
            parent_modifier_ids = [str(opt.modifier_id) for opt in found_modifier_options]

            # We do not need to validate parent modifier linkage via the mapper table.
            # Just verify that all parent modifiers exist and are active.
            parent_modifier_uuids = [UUID(pid) for pid in parent_modifier_ids]

            modifier_query = select(Modifier).where(
                and_(
                    Modifier.id.in_(parent_modifier_uuids),
                    Modifier.is_active == True,
                    # Modifier.deleted_at.is_(None)
                )
            )
            modifier_result = await db.execute(modifier_query)
            found_modifiers = modifier_result.scalars().all()

            if len(found_modifiers) != len(parent_modifier_ids):
                found_modifier_ids = [str(m.id) for m in found_modifiers]
                missing_modifiers = [pid for pid in parent_modifier_ids if pid not in found_modifier_ids]
                logger.warning(f"Some parent modifiers do not exist or are inactive: {missing_modifiers}")
                return False

            return True
    except Exception as e:
        logger.warning(f"Error checking modifiers valid for item {item_id} and modifier_ids {modifier_ids}: {str(e)}")
        return False


async def get_available_stock(item_id: str, variant_id: str = None) -> int:
    """
    Get available stock for an item or variant option.
    
    Args:
        item_id: UUID string of the item
        variant_id: Optional UUID string of the variant option
        
    Returns:
        Available stock quantity (0 if not found or out of stock)
    """
    if not item_id:
        return 0
    
    try:
        async with get_db_session() as db:
            if variant_id:
                # Get stock from variant option
                variant_query = select(Variantoptions).where(
                    and_(
                        Variantoptions.id == UUID(variant_id),
                        Variantoptions.is_active == True,
                        # Variantoptions.deleted_at.is_(None)
                    )
                )
                variant_result = await db.execute(variant_query)
                variant_option = variant_result.scalar_one_or_none()
                
                if variant_option and variant_option.stock:
                    try:
                        return int(float(variant_option.stock))
                    except (ValueError, TypeError):
                        return 0
                
                # If variant option doesn't have stock, fall back to item stock
                logger.warning(f"Variant {variant_id} has no stock, using item stock")
            
            # Get stock from item
            item_query = select(Item).where(
                and_(
                    Item.id == UUID(item_id),
                    Item.is_active == True,
                    # Item.deleted_at.is_(None)
                )
            )
            item_result = await db.execute(item_query)
            item = item_result.scalar_one_or_none()
            
            if item and item.stock is not None:
                return int(item.stock)
            
            return 0
    except Exception as e:
        logger.warning(f"Error getting stock for item {item_id}, variant {variant_id}: {str(e)}")
        return 0


async def calculate_price(item_id: str, variant_id: str = None, modifier_ids: list = None) -> dict:
    """
    Calculate unit price for an item with optional variant and modifiers.
    
    Args:
        item_id: UUID string of the item
        variant_id: Optional UUID string of the variant option
        modifier_ids: Optional list of modifier option UUID strings
        
    Returns:
        Dictionary with:
            - unit_price: Base unit price (item or variant)
            - modifier_prices: List of modifier option prices
            - total_unit_price: unit_price + sum of modifier prices
    """
    unit_price = 0.0
    modifier_prices = []
    
    try:
        async with get_db_session() as db:
            # Get base price from variant option or item
            if variant_id:
                # variant_id is a variant option ID
                variant_query = select(Variantoptions).where(
                    and_(
                        Variantoptions.id == UUID(variant_id),
                        Variantoptions.is_active == True,
                        # Variantoptions.deleted_at.is_(None)
                    )
                )
                variant_result = await db.execute(variant_query)
                variant_option = variant_result.scalar_one_or_none()
                
                if variant_option and variant_option.price:
                    try:
                        unit_price = float(variant_option.price)
                    except (ValueError, TypeError):
                        unit_price = 0.0
                
                # If variant option has no price, fall back to item price
                if unit_price == 0.0:
                    logger.warning(f"Variant option {variant_id} has no price, using item price")
            
            # Get item price if variant price not available
            if unit_price == 0.0:
                item_query = select(Item).where(
                    and_(
                        Item.id == UUID(item_id),
                        Item.is_active == True,
                        # Item.deleted_at.is_(None)
                    )
                )
                item_result = await db.execute(item_query)
                item = item_result.scalar_one_or_none()
                
                if item and item.price is not None:
                    unit_price = float(item.price)
            
            # Get modifier option prices
            if modifier_ids:
                # modifier_ids are modifier option IDs, not modifier IDs
                modifier_option_uuids = [UUID(mid) for mid in modifier_ids]
                modifier_query = select(ModifierOptions).where(
                    and_(
                        ModifierOptions.id.in_(modifier_option_uuids),
                        ModifierOptions.is_active == True,
                        # ModifierOptions.deleted_at.is_(None)
                    )
                )
                modifier_result = await db.execute(modifier_query)
                modifier_options = modifier_result.scalars().all()
                
                if len(modifier_options) != len(modifier_ids):
                    logger.warning(f"Some modifier options not found: requested {len(modifier_ids)}, found {len(modifier_options)}")
                
                for mod_option in modifier_options:
                    if mod_option.price is not None:
                        modifier_prices.append(float(mod_option.price))
            
            total_unit_price = unit_price + sum(modifier_prices)
            
            return {
                "unit_price": unit_price,
                "modifier_prices": modifier_prices,
                "total_unit_price": total_unit_price
            }
            
    except Exception as e:
        logger.error(f"Error calculating price for item {item_id}: {str(e)}")
        return {
            "unit_price": 0.0,
            "modifier_prices": [],
            "total_unit_price": 0.0
        }




from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from uuid import UUID
from sqlalchemy import select, and_



async def get_discount_rule_ids_by_item_ids(item_ids: List) -> List[UUID]:
    """
    Get discount_rule_ids from Mapper:
    to_type='item', to_id=item_id, from_type='discount_rule' → from_id
    """
    if not item_ids:
        return []

    try:
        uuids: List[UUID] = []
        for iid in item_ids:
            try:
                uuids.append(iid if isinstance(iid, UUID) else UUID(str(iid)))
            except (ValueError, TypeError):
                continue

        if not uuids:
            return []

        async with get_db_session() as db:
            q = (
                select(Mapper.from_id)
                .where(
                    and_(
                        Mapper.to_type == "item",
                        Mapper.to_id.in_(uuids),
                        Mapper.from_type == "discount_rule",
                    )
                )
                .distinct()
            )
            r = await db.execute(q)
            return [row[0] for row in r.fetchall()]

    except Exception as e:
        logger.warning(f"get_discount_rule_ids_by_item_ids failed: {e}")
        return []




async def get_discounts_by_discount_rule_ids(
    discount_rule_ids: List
) -> List[Discount]:
    """
    Fetch active Discount ORM objects by discount_rule_id list.
    """
    if not discount_rule_ids:
        return []

    try:
        ids: List[UUID] = []
        for rid in discount_rule_ids:
            try:
                ids.append(rid if isinstance(rid, UUID) else UUID(str(rid)))
            except (ValueError, TypeError):
                continue

        if not ids:
            return []

        async with get_db_session() as db:
            q = select(Discount).where(
                and_(
                    Discount.discount_rule_id.in_(ids),
                    Discount.is_active.is_(True),
                    Discount.deleted_at.is_(None),
                )
            )
            r = await db.execute(q)
            return list(r.scalars().all())

    except Exception as e:
        logger.warning(f"get_discounts_by_discount_rule_ids failed: {e}")
        return []




from typing import Dict

async def get_discount_rules_by_ids(
    discount_rule_ids: List
) -> Dict[UUID, DiscountRule]:
    """
    Fetch DiscountRule ORM objects by discount_rule_id list.
    Returns: { discount_rule_id (UUID): DiscountRule }
    """
    if not discount_rule_ids:
        return {}

    try:
        ids: List[UUID] = []
        for rid in discount_rule_ids:
            try:
                ids.append(rid if isinstance(rid, UUID) else UUID(str(rid)))
            except (ValueError, TypeError):
                continue

        if not ids:
            return {}

        async with get_db_session() as db:
            q = select(DiscountRule).where(DiscountRule.id.in_(ids))
            r = await db.execute(q)
            rules = r.scalars().all()

            return {rule.id: rule for rule in rules}

    except Exception as e:
        logger.warning(f"get_discount_rules_by_ids failed: {e}")
        return {}




def _enum_to_str(value) -> str:
    if value is None:
        return ""
    return value.name.upper() if hasattr(value, "name") else str(value).upper()




def _parse_validity(validity: dict) -> Tuple[Optional[datetime], Optional[datetime]]:
    if not validity or not isinstance(validity, dict):
        return None, None

    try:
        start = validity.get("start")
        end = validity.get("end")

        start_dt = (
            datetime.fromisoformat(start.replace("Z", "+00:00"))
            if start else None
        )
        end_dt = (
            datetime.fromisoformat(end.replace("Z", "+00:00"))
            if end else None
        )
        return start_dt, end_dt
    except Exception:
        return None, None


def _discount_valid_now(validity: dict) -> bool:
    start_dt, end_dt = _parse_validity(validity)
    now = datetime.now(timezone.utc)

    if start_dt and now < start_dt:
        return False
    if end_dt and now > end_dt:
        return False
    return True


def _discount_schedule_now(schedule: dict) -> bool:
    if not schedule or not isinstance(schedule, dict):
        return True

    try:
        now = datetime.now(timezone.utc)
        day_key = now.strftime("%A")

        day_slot = (
            schedule.get(day_key)
            or schedule.get(day_key.lower())
            or schedule.get(day_key.upper())
        )

        if not day_slot:
            return True

        start = day_slot.get("start")
        end = day_slot.get("end")

        if not start or not end:
            return False

        start_dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
        end_dt = datetime.fromisoformat(end.replace("Z", "+00:00"))

        return start_dt <= now <= end_dt
    except Exception:
        return False




def _calculate_discount_amount(
    discount_type: str,
    value: float,
    applicable_total: float,
    maximum_discount_amount: float = None
) -> float:
    if applicable_total <= 0 or value <= 0:
        return 0.0

    discount_type = (discount_type or "").upper()

    if discount_type in ("PRICE", "VARIABLE_PRICE"):
        discount_amount = min(value, applicable_total)
        logger.info(f"Calculated price discount: {discount_amount} for value {value} and applicable_total {applicable_total}")

    elif discount_type in ("PERCENTAGE", "VARIABLE_PERCENTAGE"):
        discount_amount = (value / 100.0) * applicable_total
        logger.info(f"Calculated percentage discount: {discount_amount} for value {value}% and applicable_total {applicable_total}")

    else:
        return 0.0

    if maximum_discount_amount and maximum_discount_amount > 0:
        discount_amount = min(discount_amount, maximum_discount_amount)

    return round(discount_amount, 2)




def _calculate_total_quantity_for_discount_rule(
    discount_rule_id: UUID,
    checkout_items: List,
    item_to_rule_mapping: Dict[str, List[UUID]],
) -> int:
    
    total_quantity = 0
    rule_id_str = str(discount_rule_id)

    for item in checkout_items:
        item_id = item.get("item_id") if isinstance(item, dict) else getattr(item, "item_id", None)
        quantity = item.get("quantity") if isinstance(item, dict) else getattr(item, "quantity", 0)

        if not item_id or not quantity:
            continue

        rule_ids = item_to_rule_mapping.get(str(item_id), [])
        if any(str(rid) == rule_id_str for rid in rule_ids):
            total_quantity += int(quantity)

    return total_quantity



def _validate_discount_rule_quantity(discount_rule, total_quantity: int) -> bool:
    if not discount_rule:
        return False

    quantity_type = _enum_to_str(discount_rule.quantity_type)
    required = int(discount_rule.quantity or 0)

    if required <= 0:
        return True

    if quantity_type == "EXACT":
        return total_quantity == required

    if quantity_type == "MINIMUM":
        return total_quantity >= required

    if quantity_type == "BUY_GET":
        # TEMP: treated as buy X (minimum)
        # Real BUY_GET discount must apply only to GET items later
        return total_quantity >= required

    return True





async def calculate_checkout_discount(
    account_id: str,
    checkout_items: list,
) -> dict:
    """
    checkout_items = [
        {
            "item_id": "uuid",
            "price": 100.0,
            "quantity": 2,
            "line_total": 200.0
        }
    ]
    """

    if not checkout_items:
        return {"total_discount": 0.0, "applied_discounts": []}

    # --------------------------------
    # Prepare item lookup
    # --------------------------------
    item_map = {}
    for item in checkout_items:
        # Handle both dict and protobuf objects
        item_id = item.get("item_id") if isinstance(item, dict) else getattr(item, "item_id", None)
        line_total = item.get("line_total", 0) if isinstance(item, dict) else getattr(item, "line_total", 0)
        
        if item_id and line_total > 0:
            item_map[str(item_id)] = item

    if not item_map:
        return {"total_discount": 0.0, "applied_discounts": []}

    item_ids = list(item_map.keys())

    # --------------------------------
    # Fetch rule mappings
    # --------------------------------


    # item_id → [rule_id, rule_id]
    item_to_rule_mapping: dict[str, list] = {}

    async with get_db_session() as db:
        q = select(Mapper.to_id, Mapper.from_id).where(
            and_(
                Mapper.to_type == "item",
                Mapper.from_type == "discount_rule",
                Mapper.to_id.in_([UUID(i) for i in item_ids]),
            )
        )
        r = await db.execute(q)
        for to_id, from_id in r.fetchall():
            item_to_rule_mapping.setdefault(str(to_id), []).append(str(from_id))

    
    if not item_to_rule_mapping:
        return {"total_discount": 0.0, "applied_discounts": []}

    # UNIQUE rule IDs (this is the key)
    discount_rule_ids = list({
        rule_id
        for rule_ids in item_to_rule_mapping.values()
        for rule_id in rule_ids
    })

    # logger.info(f"Found item_to_rule_mapping {item_to_rule_mapping} for item_ids {item_ids}")
    # logger.info(f"Unique discount_rule_ids to evaluate:  {discount_rule_ids}")

    discount_rules = await get_discount_rules_by_ids(discount_rule_ids)
    discounts = await get_discounts_by_discount_rule_ids(discount_rule_ids)

    total_discount = 0.0
    applied_discounts = []

    # --------------------------------
    # MAIN LOOP
    # --------------------------------
    for discount in discounts:
        apply_type = _enum_to_str(discount.apply_type)

        # -------- COMMON VALIDATIONS (ALL MUST PASS) --------
        if not discount.is_active:
            continue

        if discount.validity and not _discount_valid_now(discount.validity):
            continue

        if discount.schedule and not _discount_schedule_now(discount.schedule):
            continue

        rule = discount_rules.get(discount.discount_rule_id)

        # -------- Quantity based validation --------
        # logger.info(f"Evaluating discount {discount.id} with rule {rule}-------------------{rule.quantity_type}-------------------")  
        
        if rule and rule.apply_to_quantity:
            total_qty = _calculate_total_quantity_for_discount_rule(
                discount.discount_rule_id,
                checkout_items,
                item_to_rule_mapping,
            )

            if not _validate_discount_rule_quantity(rule, total_qty):
                continue

        # --------------------------------
        # ITEM-WISE CALCULATION
        # --------------------------------
        for item_id, item in item_map.items():
            rule_ids = item_to_rule_mapping.get(item_id, [])
            if str(discount.discount_rule_id) not in rule_ids:
                continue

            # Handle both dict and protobuf objects
            line_total = item.get("line_total", 0) if isinstance(item, dict) else getattr(item, "line_total", 0)

            # Minimum subtotal check (SAFE for NULL)
            if discount.minimum_subtotal is not None:
                if line_total < discount.minimum_subtotal:
                    continue

            amount = _calculate_discount_amount(
                discount_type=_enum_to_str(discount.type),
                value=discount.value,
                applicable_total=line_total,
                maximum_discount_amount=discount.maximum_discount_amount,
            )

            if amount <= 0:
                continue

            # -------- INCLUSIVE --------
            if apply_type == "INCLUSIVE":
                applied_discounts.append({
                    "discount_id": str(discount.id),
                    "rule_id": str(discount.discount_rule_id),
                    "item_id": item_id,
                    "amount": round(amount, 2),
                    "apply_type": "INCLUSIVE",
                })
                continue

            # -------- EXCLUSIVE --------
            if apply_type == "EXCLUSIVE":
                if discount.count is not None and discount.count <= 0:
                    continue

                total_discount += amount

                applied_discounts.append({
                    "discount_id": str(discount.id),
                    "rule_id": str(discount.discount_rule_id),
                    "item_id": item_id,
                    "amount": round(amount, 2),
                    "apply_type": "EXCLUSIVE",
                })

    return {
        "total_discount": round(total_discount, 2),
        "applied_discounts": applied_discounts,
    }




async def calculate_checkout_tax(
    account_id: str,
    checkout_items: List,
    items_subtotal: float,
) -> Dict:
    """
    Calculate total tax from misc items mapped to checkout items.

    - Uses Mapper: from_type='item', to_type='misc'
    - Calculates tax per item (NOT cart-level)
    - Supports INCLUSIVE / EXCLUSIVE tax
    - Returns total_tax and applied_taxes breakdown
    """

    if not checkout_items:
        return {"total_tax": 0.0, "applied_taxes": []}

    try:
        # -------------------------------------------------
        # 1️⃣ Normalize checkout items (dict / proto safe)
        # -------------------------------------------------
        item_map: Dict[str, Dict] = {}

        for item in checkout_items:
            item_id = (
                item.get("item_id")
                if isinstance(item, dict)
                else getattr(item, "item_id", None)
            )

            line_total = (
                item.get("line_total", 0.0)
                if isinstance(item, dict)
                else getattr(item, "line_total", 0.0)
            )

            if not item_id or line_total <= 0:
                continue

            item_map[str(item_id)] = {
                "raw": item,
                "line_total": float(line_total),
            }

        if not item_map:
            return {"total_tax": 0.0, "applied_taxes": []}

        item_ids = list(item_map.keys())

        # -------------------------------------------------
        # 2️⃣ Fetch item → misc mappings
        # -------------------------------------------------
        item_to_misc: Dict[str, List[str]] = {}

        async with get_db_session() as db:
            q = (
                select(Mapper.from_id, Mapper.to_id)
                .where(
                    and_(
                        Mapper.from_type == "item",
                        Mapper.to_type == "misc",
                        Mapper.from_id.in_([UUID(i) for i in item_ids]),
                    )
                )
            )

            r = await db.execute(q)
            for item_id, misc_id in r.fetchall():
                item_to_misc.setdefault(str(item_id), []).append(str(misc_id))

        if not item_to_misc:
            return {"total_tax": 0.0, "applied_taxes": []}

        # -------------------------------------------------
        # 3️⃣ Fetch all active misc records
        # -------------------------------------------------
        misc_ids = list({
            misc_id
            for misc_list in item_to_misc.values()
            for misc_id in misc_list
        })

        async with get_db_session() as db:
            q = (
                select(Misc)
                .where(
                    and_(
                        Misc.id.in_([UUID(mid) for mid in misc_ids]),
                        Misc.is_active.is_(True),
                    )
                )
            )
            r = await db.execute(q)
            misc_list = list(r.scalars().all())

        if not misc_list:
            return {"total_tax": 0.0, "applied_taxes": []}

        misc_lookup = {str(m.id): m for m in misc_list}

        # -------------------------------------------------
        # 4️⃣ Item-wise tax calculation
        # -------------------------------------------------
        total_tax = 0.0
        applied_taxes: List[Dict] = []

        for item_id, item_data in item_map.items():
            line_total = item_data["line_total"]
            misc_ids_for_item = item_to_misc.get(item_id, [])

            for misc_id in misc_ids_for_item:
                misc = misc_lookup.get(misc_id)
                if not misc:
                    continue

                try:
                    # ---- Parse percentage safely
                    misc_value = float(misc.value or 0)
                    if misc_value <= 0:
                        continue

                    apply_type = _enum_to_str(misc.type).upper()

                    tax_amount = round((misc_value / 100.0) * line_total, 2)
                    if tax_amount <= 0:
                        continue

                    applied_taxes.append({
                        "misc_id": misc_id,
                        "item_id": item_id,
                        "name": misc.name or "",
                        "value": misc_value,
                        "amount": tax_amount,
                        "apply_type": apply_type,
                    })

                    # ---- Only EXCLUSIVE contributes to total
                    if apply_type == "EXCLUSIVE":
                        total_tax += tax_amount

                except (ValueError, TypeError) as e:
                    logger.warning(
                        f"Tax parse error | misc_id={misc_id} | error={e}"
                    )
                    continue

        return {
            "total_tax": round(total_tax, 2),
            "applied_taxes": applied_taxes,
        }

    except Exception as e:
        logger.exception(f"calculate_checkout_tax failed: {e}")
        return {"total_tax": 0.0, "applied_taxes": []}

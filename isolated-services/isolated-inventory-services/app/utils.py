# utils.py

import uuid
import logging
from generated import unit_pb2, modifier_options_pb2, variant_pb2, item_pb2, variant_options_pb2
from database import get_db_session
from models import Unit, ModifierOptions, Variant, Item , Variantoptions
from google.protobuf.json_format import ParseDict
from google.protobuf.struct_pb2 import Struct
from google.protobuf.wrappers_pb2 import BoolValue
from sqlalchemy import select

logger = logging.getLogger(__name__)


async def fetch_unit_object(unit_id: str) -> unit_pb2.Unit:
    """Helper function to fetch and convert Unit from database to proto format.
    
    Args:
        unit_id: UUID string of the unit to fetch
        
    Returns:
        unit_pb2.Unit object or None if not found or error occurs
    """
    if not unit_id:
        return None
    
    try:
        async with get_db_session() as db:
            unit_result = await db.get(Unit, unit_id)
            if unit_result:
                # Convert meta_data dict to Struct if needed
                # meta_data = unit_result.meta_data if unit_result.meta_data else {}

                # Create unit_pb2.Unit object
                # NOTE: In the DB, precision is stored as a Float; in proto it is a double,
                # so we pass the numeric value directly instead of trying to treat it as an enum.
                unit_obj = unit_pb2.Unit(
                    id=str(unit_result.id),
                    account_id=str(unit_result.account_id),
                    name=unit_result.name,
                    abbreviation=unit_result.abbreviation or "",
                    precision=float(unit_result.precision) if unit_result.precision is not None else 0.0,
                    # created_at=unit_result.created_at.isoformat() if unit_result.created_at else "",
                    # updated_at=unit_result.updated_at.isoformat() if unit_result.updated_at else "",
                    # deleted_at=unit_result.deleted_at.isoformat() if unit_result.deleted_at else "",
                    # is_active=unit_result.is_active if unit_result.is_active is not None else True,
                )
                # Set meta_data as Struct using ParseDict
                # if unit_result.metadatas:
                #     ParseDict(unit_result.metadatas, unit_obj.metadatas)
                return unit_obj
    except Exception as e:
        logger.warning(f"Error fetching unit {unit_id}: {str(e)}")
        return None
    
    return None


async def fetch_modifier_objects(modifier_ids: list) -> list:
    """Fetch all ModifierOptions for given modifier IDs.
    
    Args:
        modifier_ids: List of modifier UUID strings
        
    Returns:
        List of ModiferoptionsResponse objects
    """
    if not modifier_ids or len(modifier_ids) == 0:
        return []
    
    modifier_objects = []
    try:
        async with get_db_session() as db:
            # Convert all modifier_ids to UUIDs first
            modifier_uuids = []
            for modifier_id in modifier_ids:
                try:
                    modifier_uuid = uuid.UUID(modifier_id)
                    modifier_uuids.append(modifier_uuid)
                except (ValueError, TypeError) as e:
                    logger.warning(f"Invalid modifier_id format: {modifier_id}, error: {e}")
                    continue
            
            if not modifier_uuids:
                return []
            
            # Query all ModifierOptions for the given modifier IDs in one query
            # Filter out deleted options and only get active ones
            result = await db.execute(
                select(ModifierOptions)
                .filter(ModifierOptions.id.in_(modifier_uuids))
                # .filter(ModifierOptions.deleted_at.is_(None))
            )
            modifier_options_list = result.scalars().all()
            
            logger.info(f"Found {len(modifier_options_list)} ModifierOptions for {len(modifier_uuids)} modifiers")
            
            # Convert each ModifierOptions to proto response
            for modifier_result in modifier_options_list:
                try:
                    # Convert asset_path dict to Struct
                    asset_path_struct = Struct()
                    if modifier_result.asset_path:
                        if isinstance(modifier_result.asset_path, dict):
                            ParseDict(modifier_result.asset_path, asset_path_struct)
                        else:
                            # If it's a string, try to parse as JSON
                            try:
                                import json
                                asset_path_dict = json.loads(str(modifier_result.asset_path))
                                ParseDict(asset_path_dict, asset_path_struct)
                            except:
                                pass
                    
                    # Create modifier_options_pb2.ModiferoptionsResponse object
                    modifier_obj = modifier_options_pb2.ModiferoptionsResponse(
                        id=str(modifier_result.id),
                        modifier_id=str(modifier_result.modifier_id) if modifier_result.modifier_id else "",
                        account_id=str(modifier_result.account_id) if modifier_result.account_id else "",
                        name=modifier_result.name or "",
                        currency=modifier_result.currency.value if modifier_result.currency else "",
                        price=float(modifier_result.price) if modifier_result.price is not None else 0.0,
                        created_at=modifier_result.created_at.isoformat() if modifier_result.created_at else "",
                        updated_at=modifier_result.updated_at.isoformat() if modifier_result.updated_at else "",
                        deleted_at=modifier_result.deleted_at.isoformat() if modifier_result.deleted_at else "",
                        is_active=BoolValue(value=modifier_result.is_active if modifier_result.is_active is not None else True)
                    )
                    
                    # Set asset_path as Struct
                    if asset_path_struct.ListFields():
                        modifier_obj.asset_path.CopyFrom(asset_path_struct)
                    
                    # Set metadatas as Struct using ParseDict
                    # if modifier_result.metadatas:
                    #     ParseDict(modifier_result.metadatas, modifier_obj.metadatas)
                    
                    modifier_objects.append(modifier_obj)
                except Exception as e:
                    logger.error(f"Error converting ModifierOptions {modifier_result.id} to proto: {str(e)}")
                    continue
                    
    except Exception as e:
        logger.error(f"Error in fetch_modifier_objects: {str(e)}")
        import traceback
        traceback.print_exc()
    
    return modifier_objects


async def fetch_variant_object(variant_id: str) -> variant_options_pb2.VariantoptionsResponse:
    """Helper function to fetch and convert VariantOptions from database to proto format.
    
    Args:
        variant_id: UUID string of the variant option to fetch (this is the ID from variant_options table)
        
    Returns:
        variant_options_pb2.VariantoptionsResponse object or None if not found or error occurs
    """
    if not variant_id:
        return None
    
    try:
        async with get_db_session() as db:
            variant_option_result = await db.get(Variantoptions, variant_id)
            if variant_option_result:
                # Create variant_options_pb2.VariantoptionsResponse object
                variant_obj = variant_options_pb2.VariantoptionsMinimalResponse(
                    id=str(variant_option_result.id),
                    variant_id=str(variant_option_result.variant_id) if variant_option_result.variant_id else "",
                    account_id=str(variant_option_result.account_id) if variant_option_result.account_id else "",
                    name=str(variant_option_result.name) if variant_option_result.name else "",
                    unit_id=str(variant_option_result.unit_id) if variant_option_result.unit_id else "",
                    currency=variant_option_result.currency.value if variant_option_result.currency else "",
                    price=float(variant_option_result.price) if variant_option_result.price is not None else 0.0,
                    mrp=float(variant_option_result.mrp) if variant_option_result.mrp is not None else 0.0,
                    sku=str(variant_option_result.sku) if variant_option_result.sku else "",
                    gtin=str(variant_option_result.gtin) if variant_option_result.gtin else "",
                    stock=int(variant_option_result.stock) if variant_option_result.stock is not None else 0,
                    asset_paths=variant_option_result.asset_paths if variant_option_result.asset_paths else {}
                )
                
                # Set is_active as BoolValue
                # if variant_option_result.is_active is not None:
                #     variant_obj.is_active.CopyFrom(BoolValue(value=variant_option_result.is_active))
                
                # # Convert dimension dict → Struct
                # if variant_option_result.dimension:
                #     dimension_struct = Struct()
                #     dimension_struct.update(variant_option_result.dimension)
                #     variant_obj.dimension.CopyFrom(dimension_struct)
                
                # # Convert asset_paths dict → Struct
                # if variant_option_result.asset_paths:
                #     asset_struct = Struct()
                #     asset_struct.update(variant_option_result.asset_paths)
                #     variant_obj.asset_paths.CopyFrom(asset_struct)
                
                # # Convert metadatas dict → Struct
                # if variant_option_result.metadatas:
                #     meta_struct = Struct()
                #     meta_struct.update(variant_option_result.metadatas)
                #     variant_obj.metadatas.CopyFrom(meta_struct)
                
                return variant_obj
    except Exception as e:
        logger.warning(f"Error fetching variant option {variant_id}: {str(e)}")
        return None
    
    return None


async def fetch_item_object(item_id: str) -> item_pb2.ItemMinimalResponse:
    """Helper function to fetch and convert Item from database to proto format.
    
    Args:
        item_id: UUID string of the item to fetch
        
    Returns:
        item_pb2.ItemMinimalResponse or None if not found or error occurs
    """
    if not item_id:
        return None
    
    try:
        async with get_db_session() as db:
            item_result = await db.get(Item, item_id)
            if item_result:
                # Create item_pb2.ItemMinimalResponse
                item_obj = item_pb2.ItemMinimalResponse(
                    id=str(item_result.id),
                    account_id=str(item_result.account_id) if item_result.account_id else "",
                    name=item_result.name or "",
                    description=item_result.description or "",
                    unit_id=str(item_result.unit_id) if item_result.unit_id else "",
                    currency= item_result.currency.value if item_result.currency else "",
                    mrp=float(item_result.mrp) if item_result.mrp is not None else 0.0,
                    price=float(item_result.price) if item_result.price is not None else 0.0,
                    sku=item_result.sku or "",
                    gtin=item_result.gtin or "",
                    stock=int(item_result.stock) if item_result.stock is not None else 0,

                )
                
                # Convert asset_paths dict → Struct (same format as variant options)
                if item_result.asset_paths:
                    asset_struct = Struct()
                    asset_struct.update(item_result.asset_paths)
                    item_obj.asset_paths.CopyFrom(asset_struct)
                
                # Convert dimension dict → Struct
                # if item_result.dimension:
                #     ParseDict(item_result.dimension, item_obj.dimension)
                
                # Convert metadatas dict → Struct
                # if item_result.metadatas:
                #     ParseDict(item_result.metadatas, item_obj.metadatas)
                
                return item_obj
    except Exception as e:
        logger.warning(f"Error fetching item {item_id}: {str(e)}")
        return None
    
    return None



# async def fetch_variant_object(variant_id: str) -> variant_pb2.VariantResponse:
#     """Helper function to fetch and convert Variant from database to proto format.
    
#     Args:
#         variant_id: UUID string of the variant to fetch
        
#     Returns:
#         variant_pb2.VariantResponse object or None if not found or error occurs
#     """
#     if not variant_id:
#         return None
    
#     try:
#         async with get_db_session() as db:
#             variant_result = await db.get(Variant, variant_id)
#             if variant_result:
#                 # Create variant_pb2.VariantResponse object
#                 variant_obj = variant_pb2.VariantResponse(
#                     id=str(variant_result.id),
#                     account_id=str(variant_result.account_id) if variant_result.account_id else "",
#                     name=str(variant_result.name) if variant_result.name else "",
#                     description=str(variant_result.description) if variant_result.description else "",
#                     # created_at=variant_result.created_at.isoformat() if variant_result.created_at else "",
#                     # updated_at=variant_result.updated_at.isoformat() if variant_result.updated_at else "",
#                     # deleted_at=variant_result.deleted_at.isoformat() if variant_result.deleted_at else "",
#                 )
                
#                 # Set is_active as BoolValue
#                 # if variant_result.is_active is not None:
#                 #     variant_obj.is_active.CopyFrom(BoolValue(value=variant_result.is_active))
                
#                 # Convert metadatas dict → Struct
#                 # if variant_result.metadatas:
#                 #     ParseDict(variant_result.metadatas, variant_obj.metadatas)
                
#                 return variant_obj
#     except Exception as e:
#         logger.warning(f"Error fetching variant {variant_id}: {str(e)}")
#         return None
    
#     return None
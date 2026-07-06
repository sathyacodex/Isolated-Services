from sqlalchemy import (
    Boolean,
    Column,
    Enum as SQLAEnum,
    String,
    DateTime,
    func,
    Integer,
    Float,
    CheckConstraint
)
from sqlalchemy.sql.sqltypes import TIMESTAMP
from sqlalchemy.sql.expression import text
from database import Base
from sqlalchemy.ext.declarative import declared_attr
from sqlalchemy.dialects.postgresql import JSONB, JSON, UUID, ENUM
import uuid
from models_enum import ValueType, DecimalPlaces, DiscountType, QuantityType, CurrencyType, DiscountValueType , CustomAttributeType, ModifierType , RefundMode, StockStatus, InventoryStatus, CostType
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy import Float
# Define the Enum types
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy import Column, String, ForeignKey, Numeric, Integer , event, text
from sqlalchemy.orm import relationship

alembic_metadata = Base.metadata


class CommonBaseModel(Base):
    __abstract__ = True

    @declared_attr
    def id(cls):
        return Column(
            UUID(as_uuid=True),
            primary_key=True,
            default=uuid.uuid4,
            unique=True,
            nullable=False,
        )

    @declared_attr
    def created_at(cls):
        return Column(DateTime(timezone=True), server_default=func.now())

    @declared_attr
    def updated_at(cls):
        return Column(DateTime(timezone=True), onupdate=func.now())
    
    @declared_attr
    def deleted_at(cls):
        return Column(DateTime(timezone=True), nullable=True)
    
    @declared_attr
    def is_active(cls):
        return Column(Boolean, server_default="TRUE", nullable=False)
    
    @declared_attr
    def metadatas(cls):
        return Column(JSONB, nullable=True)
    
    def as_dict(self):
        return {
            column.name: getattr(self, column.name) for column in self.__table__.columns
        }
    

class Category(CommonBaseModel):
    __tablename__ = "category"

    account_id = Column(UUID(as_uuid=True), nullable=False)
    parent_id = Column(UUID(as_uuid=True), nullable=True)
    name = Column(String, nullable=False)
    code = Column(String, nullable=True)
    description = Column(String, nullable=True)
    asset_path = Column(String, nullable=True)
    depth = Column(Integer, nullable=True)

PREFIX_MAP = {
    1: "CAT",
    2: "SUB",
    3: "LEAF",
}

@event.listens_for(Category, "before_insert")
def generate_category_code(mapper, connection, target):

    # 🔹 Step 1: Determine Depth
    if not target.parent_id:
        target.depth = 1
    else:
        parent = connection.execute(
            text("SELECT depth FROM category WHERE id = :id"),
            {"id": str(target.parent_id)}
        ).fetchone()

        if not parent:
            raise ValueError("Invalid parent_id")

        target.depth = parent[0] + 1

    # 🔹 Step 2: Decide Prefix
    prefix = PREFIX_MAP.get(target.depth, f"L{target.depth}")

    # 🔹 Step 3: Get Last Code With Same Prefix
    result = connection.execute(
        text("""
            SELECT code
            FROM category
            WHERE code LIKE :prefix
            ORDER BY code DESC
            LIMIT 1
        """),
        {"prefix": f"{prefix}%"}
    ).scalar()

    if result:
        last_number = int(result.replace(prefix, ""))
        new_number = last_number + 1
    else:
        new_number = 1

    target.code = f"{prefix}{new_number:04d}"
    
class Misc(CommonBaseModel):
    __tablename__ = "misc"

    account_id = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String, nullable=False)
    currency = Column(ENUM(CurrencyType), nullable=False)
    value = Column(String, nullable=False)
    type = Column(ENUM(ValueType), nullable=False)
    cost_type = Column(ENUM(CostType), nullable=False)



class Unit(CommonBaseModel):
    __tablename__ = "unit"

    account_id = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String, nullable=False)
    abbreviation = Column(String, nullable=True)
    precision = Column(Float, nullable=False)


class Discount(CommonBaseModel):
    __tablename__ = "discount"

    account_id = Column(UUID(as_uuid=True), nullable=False)
    code = Column(String, nullable=False)
    name = Column(String, nullable=False)
    type = Column(ENUM(DiscountType), nullable=False)
    value_type = Column(ENUM(DiscountValueType), nullable=False)
    currency = Column(ENUM(CurrencyType), nullable=False)
    value = Column(Float, nullable=False)
    discount_rule_id = Column(UUID(as_uuid=True), nullable=False)
    schedule = Column(MutableDict.as_mutable(JSONB), nullable=True)
    validity = Column(MutableDict.as_mutable(JSONB), nullable=False) 
    minimum_subtotal = Column(Float, nullable=False)  
    maximum_discount_amount = Column(Float, nullable=True) 
    count = Column(Integer, nullable=True)
    checkout_only = Column(Boolean, nullable=True)
    single_use_only = Column(Boolean, nullable=True)
    apply_type = Column(ENUM(ValueType), nullable=False)
    

class DiscountRule(CommonBaseModel):
    __tablename__ = "discount_rule"

    account_id = Column(UUID(as_uuid=True), nullable=False)
    quantity = Column(Integer, nullable=False) 
    quantity_type = Column(ENUM(QuantityType), nullable=False)
    apply_to_quantity = Column(Integer,nullable=False)



# class Cart(CommonBaseModel):
#     __tablename__ = "cart"

#     account_id = Column(UUID(as_uuid=True), nullable=False)
#     item_id = Column(UUID(as_uuid=True), nullable=False)
#     variant_id = Column(UUID(as_uuid=True), nullable=False)
#     modifier_id = Column(UUID(as_uuid=True), nullable=False)
#     unit_id = Column(UUID(as_uuid=True), nullable=False)
#     quantity = Column(Integer, nullable=False)



class Item(CommonBaseModel):
    __tablename__ = "item"


    category_id = Column(UUID(as_uuid=True), nullable=False)
    brand_id = Column(UUID(as_uuid=True), ForeignKey("brand.id", ondelete="SET NULL"), nullable=True)
    account_id = Column(UUID(as_uuid=True), nullable=False)
    address_id = Column(UUID(as_uuid=True), nullable=False)
    policy_id = Column(UUID(as_uuid=True), nullable=True)
    name = Column(String, nullable=False)
    description = Column(String, nullable=False)
    asset_paths = Column(MutableDict.as_mutable(JSONB), nullable=True)
    unit_id = Column(UUID(as_uuid=True), nullable=False)
    currency = Column(ENUM(CurrencyType), nullable=False)
    mrp = Column(Float, nullable=False)
    price = Column(Float, nullable=False)
    sku =  Column(String, nullable=False)
    gtin =  Column(String, nullable=False)
    stock = Column(Integer, nullable=False)
    weight = Column(Float, nullable=False)
    # JSON field for arbitrary dimensions and explicit numeric columns for convenience
    dimension = Column(MutableDict.as_mutable(JSONB), nullable=True)  
    expiry_date = Column(DateTime(timezone=True), nullable=True)    
    manufacturing_date = Column(DateTime(timezone=True), nullable=True)   
    duration = Column(Integer, nullable=True)  
    plan_type = Column(String, nullable=True)
    status = Column(ENUM(InventoryStatus), nullable=True)
    low_stock_threshold = Column(Integer, nullable=True)
    stock_status = Column(ENUM(StockStatus), nullable=True)
    volumetric_weight = Column(Float, nullable=True) 

    # pincode = Column(String, nullable=True) # need to discuss with gumms
    delivery_sla = Column(Integer, nullable=True)  # in hours
    returnable = Column(Boolean, server_default="FALSE", nullable=False)
    replaceable = Column(Boolean, server_default="FALSE", nullable=False)
    qc_required = Column(Boolean, server_default="FALSE", nullable=False)
    return_window = Column(Integer, nullable=True)  # in days
    refund_mode = Column(ENUM(RefundMode), nullable=True) 
    free_shipping = Column(Boolean, server_default="FALSE", nullable=False)
    cod_available = Column(Boolean, server_default="FALSE", nullable=False)
    is_subscription = Column(Boolean, server_default="FALSE", nullable=False)
    cost_price = Column(Float, nullable=True) 
    minimum_floor_price = Column(Float, nullable=True)
    
    brand = relationship("Brand", back_populates="items")

    __table_args__ = (
        CheckConstraint('stock >= 0', name='ck_stock_positive'),
    )




class Mapper(CommonBaseModel):
    __tablename__= "mapper"

    from_id = Column(UUID(as_uuid=True), nullable=False)
    from_type = Column(String, nullable=False)
    to_id = Column(UUID(as_uuid=True), nullable=False)
    to_type = Column(String, nullable=False)



class CustomAttribute(CommonBaseModel):
    __tablename__ = "custom_attribute"
    
    account_id = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String, nullable=False)
    type = Column(ENUM(CustomAttributeType), nullable=False)
    value = Column(String, nullable=True)
    specifications = Column(JSON, nullable=True)


class Modifier(CommonBaseModel):
    __tablename__ = "modifier"  # fixed typo (was "modifer")

    account_id = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String, nullable=False)
    display_name = Column(String, nullable=True)
    type = Column(ENUM(ModifierType), nullable=False)
    # relationship -> use a clear name on both sides
    options = relationship("ModifierOptions", back_populates="modifier", cascade="all, delete-orphan")



class ModifierOptions(CommonBaseModel):
    __tablename__ = "modifier_options"
    
    modifier_id = Column(UUID(as_uuid=True), ForeignKey("modifier.id", ondelete="CASCADE"), nullable=False)
    # Modifier_id = Column(UUID(as_uuid=True), nullable=False)
    account_id = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String, nullable=False)
    currency = Column(ENUM(CurrencyType), nullable=False)
    price = Column(Float, nullable=True)
    asset_path = Column(MutableDict.as_mutable(JSONB), nullable=True)
    # relationship side must match back_populates name on Modifier (options)
    modifier = relationship("Modifier", back_populates="options")


class Variant(CommonBaseModel):
    __tablename__ = "variant"

    account_id = Column(UUID(as_uuid=True), nullable=False)
    parent_id = Column(UUID(as_uuid=True), nullable=True)
    name  = Column(String, nullable=False)
    description = Column(String, nullable=False)
    options = relationship("Variantoptions", back_populates="variant", cascade="all, delete-orphan")

class Variantoptions(CommonBaseModel):
    __tablename__ = "variant_options"
    
    # variant_id = Column(UUID(as_uuid=True), nullable=False)
    variant_id = Column(UUID(as_uuid=True), ForeignKey("variant.id", ondelete="CASCADE"), nullable=False)
    account_id = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String, nullable=False)
    description = Column(String, nullable=False)
    unit_id = Column(UUID(as_uuid=True), nullable=False)
    currency = Column(ENUM(CurrencyType), nullable=False)
    price = Column(Float, nullable=True)  #  changed from String to Float
    mrp = Column(Float, nullable=False)
    sku = Column(String, nullable=True)
    gtin = Column(String, nullable=True)
    stock = Column(Integer, nullable=True)  #  changed from String to Float
    weight = Column(Float, nullable=True)  #  changed from String to Float
    dimension = Column(MutableDict.as_mutable(JSONB), nullable=True)  
    asset_paths = Column(MutableDict.as_mutable(JSONB), nullable=True)
    expiry_date = Column(DateTime(timezone=True), nullable=True)    
    manufacturing_date = Column(DateTime(timezone=True), nullable=True)  
    duration = Column(Integer, nullable=True)
    status = Column(ENUM(InventoryStatus), nullable=True)
    low_stock_threshold = Column(Integer, nullable=True)
    stock_status = Column(ENUM(StockStatus), nullable=True)
    volumetric_weight = Column(Float, nullable=True) 
    delivery_sla = Column(Integer, nullable=True)  # in hours
    returnable = Column(Boolean, server_default="FALSE", nullable=False)
    replaceable = Column(Boolean, server_default="FALSE", nullable=False)
    qc_required = Column(Boolean, server_default="FALSE", nullable=False)
    return_window = Column(Integer, nullable=True)  # in days
    refund_mode = Column(ENUM(RefundMode), nullable=True) 
    free_shipping = Column(Boolean, server_default="FALSE", nullable=False)
    cod_available = Column(Boolean, server_default="FALSE", nullable=False)
    is_subscription = Column(Boolean, server_default="FALSE", nullable=False)
    cost_price = Column(Float, nullable=True) 
    minimum_floor_price = Column(Float, nullable=True)

    variant  = relationship("Variant", back_populates="options")



class Brand(CommonBaseModel):
    __tablename__ = "brand"
    
    account_id = Column(UUID(as_uuid=True), nullable=False)
    name = Column(String, nullable=False)
    logo = Column(String)
    banner = Column(String)
    description = Column(String)
    items = relationship("Item", back_populates="brand")


class ProductType(CommonBaseModel):
    __tablename__ = "product_type"

    account_id = Column(UUID(as_uuid=True), nullable=True)
    name = Column(String, nullable=False)
    description = Column(String, nullable=True)
    code = Column(String, nullable=True)
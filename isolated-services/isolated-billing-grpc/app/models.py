from sqlalchemy import (
    Boolean,
    Column,
    Enum as SQLAEnum,
    String,
    DateTime,
    func,
    ForeignKey,
    Date,
    Float,
    Time,
    Integer,
)
from enum import Enum
from sqlalchemy.sql.sqltypes import TIMESTAMP
from sqlalchemy.sql.expression import text
from database import Base
from sqlalchemy.ext.declarative import declared_attr
from sqlalchemy.dialects.postgresql import JSONB, UUID, ENUM
import uuid
from app.models_enum import  GrantType, MiscType, MiscValueType, OrderStatus, PaymentType, PlanType, ProviderType, TransactionStatus, TransactionType, RefundStatus


# Define the Enum types
from sqlalchemy.dialects.postgresql import ENUM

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
        return Column(DateTime(timezone=True), onupdate=func.now())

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


class Plans(CommonBaseModel):
    __tablename__ = "plans"

    discount_id = Column(UUID(as_uuid=True))
    name = Column(String, nullable=False)
    description = Column(String, nullable=False)
    lookup_id = Column(String, nullable=False, unique=True)
    currency = Column(String, nullable=False)
    price = Column(Float, nullable=False)
    duration = Column(Integer, nullable=False)
    plan_type = Column(ENUM(PlanType), nullable=False)


class Order(CommonBaseModel):
    __tablename__ = "order"

    account_id = Column(UUID(as_uuid=True))
    address_id = Column(UUID(as_uuid=True))
    lookup_id = Column(String, nullable=False, unique=True)
    payment_type = Column(ENUM(PaymentType), nullable=False)
    start_at = Column(DateTime(timezone=True), nullable=True)
    end_at = Column(DateTime(timezone=True), nullable=True)
    grace_period_days = Column(Integer, nullable=True)
    cancelled_at = Column(Date, nullable=True)
    reason = Column(String, nullable=True)
    status = Column(ENUM(OrderStatus), nullable=True)


class Transaction(CommonBaseModel):
    __tablename__ = "transaction"

    account_id = Column(UUID(as_uuid=True))
    order_id = Column(UUID(as_uuid=True), ForeignKey("order.id"))
    lookup_id = Column(String, nullable=False, unique=True)
    currency = Column(String, nullable=False)
    price = Column(Float, nullable=False)
    discount = Column(Float, nullable=False, server_default="0.0")
    tax = Column(Float, nullable=False, server_default="0.0")
    transaction_type = Column(ENUM(TransactionType), nullable=True)
    provider_type = Column(ENUM(ProviderType), nullable=False)
    provider = Column(String, nullable=True)
    provider_transaction_id = Column(String, nullable=True)    #p_order_id
    provider_request_id = Column(String, nullable=True)        #p_request_id
    status = Column(ENUM(TransactionStatus), nullable=False, default=TransactionStatus.PENDING)
    refund_status = Column(ENUM(RefundStatus), nullable=True)
    service_fee = Column(Float, nullable=False, server_default="0.0")

class Invoice(CommonBaseModel):
    __tablename__ = "invoice"

    account_id = Column(UUID(as_uuid=True))
    # misc_id = Column(UUID(as_uuid=True))    # contains tax
    transaction_id = Column(UUID(as_uuid=True), ForeignKey("transaction.id"))
    lookup_id = Column(String, nullable=False, unique=True)
    item_id = Column(UUID(as_uuid=True))
    currency = Column(String, nullable=True)
    price = Column(Float, nullable=True)
    quantity = Column(Integer, nullable=True)
    # tax = Column(Float, nullable=False, server_default="0.0")

class InvoiceAdjustment(CommonBaseModel):
    __tablename__ = "invoice_adjustment"

    invoice_id = Column(UUID(as_uuid=True), ForeignKey("invoice.id"))
    discount_id = Column(UUID(as_uuid=True))
    rule_id = Column(UUID(as_uuid=True))
    misc_id = Column(UUID(as_uuid=True))
    amount = Column(Float, nullable=False, server_default="0.0")

class Grant(CommonBaseModel):
    __tablename__ = "grant"

    from_id = Column(UUID(as_uuid=True))
    to_id = Column(UUID(as_uuid=True))
    grant_type = Column(ENUM(GrantType), nullable=False)
    code = Column(String, nullable=False)
    currency = Column(String, nullable=False)
    price = Column(Float, nullable=False)
    validity = Column(Date)


class Mapper(CommonBaseModel):
    __tablename__ = "mapper"

    from_id = Column(UUID(as_uuid=True))
    to_id = Column(UUID(as_uuid=True))
    from_type = Column(String, nullable=False)
    to_type = Column(String, nullable=False)

class Misc(CommonBaseModel):
    __tablename__ = "misc"

    account_id = Column(UUID(as_uuid=True))
    name = Column(String)
    value = Column(String)
    misc_type = Column(ENUM(MiscType), nullable=False)
    misc_value_type = Column(ENUM(MiscValueType), nullable=False)

class Policy(CommonBaseModel):
    __tablename__ = "policy"

    policy_no = Column(String)
    policy_file = Column(String)
    reason = Column(String)
    description = Column(String)
    refund_to = Column(JSONB)
    user_type = Column(String, nullable=False)
    policy_type = Column(String, nullable=False)

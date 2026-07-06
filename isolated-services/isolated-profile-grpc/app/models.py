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
    UniqueConstraint,
)
from enum import Enum
from sqlalchemy.sql.sqltypes import TIMESTAMP
from sqlalchemy.sql.expression import text
from database import Base
from sqlalchemy.ext.declarative import declared_attr
from sqlalchemy.dialects.postgresql import JSONB, UUID, ENUM, ARRAY
import uuid
from app.models_enum import AccountStatus, AddressType, Gender, KycStatus, RepeatType, PaymentType, UserStatus, PaymentMethod, Status, ReportType, FuelType,OwnershipType, KycType , CommunicationMode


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


class Account(CommonBaseModel):
    __tablename__ = "account"

    auth_id = Column(UUID(as_uuid=True))
    name = Column(String, nullable=True)
    first_name = Column(String(50), nullable=True)
    last_name = Column(String(50), nullable=True)
    middle_name = Column(String(50), nullable=True)
    country_code = Column(String, nullable=False)
    phone_number = Column(String, nullable=False)
    email = Column(String, nullable=True, unique=True)
    dob = Column(Date, nullable=True)
    gender = Column(ENUM(Gender), nullable=True)
    status = Column(ENUM(UserStatus), nullable=True) # This for chat status like online, offline for Temp
    avatar_path = Column(String)
    notification_token = Column(String)
    last_login_at = Column(DateTime(timezone=True))
    account_status = Column(ENUM(AccountStatus), nullable=False, server_default=AccountStatus.CREATED)
    pin = Column(String)
    slots = Column(JSONB, nullable=True)
    docs = Column(ARRAY(UUID(as_uuid=True)),nullable=True)
    known_languages = Column(ARRAY(String), nullable=True)
    nationality = Column(String, nullable=True)
    description = Column(String, nullable=True)  # Bio data or description of the account holder
    service_fee = Column(Float, nullable=True)  
    duration = Column(String, nullable=True)
    preferred_communication_mode = Column(ARRAY(ENUM(CommunicationMode)),nullable=True)
    experience = Column(Float, nullable=True)
    

    __table_args__ = (
        UniqueConstraint(
            "country_code", "phone_number", name="uq_country_code_phone_number"
        ),
    )

class Address(CommonBaseModel):
    __tablename__ = "address"

    account_id = Column(UUID(as_uuid=True), ForeignKey("account.id"))
    title = Column(String, nullable=True)
    nickname = Column(String, nullable=True)
    address = Column(String, nullable=False)
    address_type = Column(ENUM(AddressType), nullable=True)
    city = Column(String)
    state = Column(String)
    zip_code = Column(String)
    coordinates = Column(JSONB, nullable=False)
    landmark = Column(String, nullable=True)
    is_primary = Column(Boolean)
    phone_number = Column(String)
    country_code = Column(String)

class Mapper(CommonBaseModel):
    __tablename__ = "mapper"

    from_id = Column(UUID(as_uuid=False))
    from_type = Column(String, nullable=False)
    to_id = Column(UUID(as_uuid=False))
    to_type = Column(String, nullable=False)

class Role(CommonBaseModel):
    __tablename__ = "role"

    title = Column(String, nullable=False)
    description = Column(String, nullable=True)
    permissions = Column(JSONB, nullable=True)

class Kyc(CommonBaseModel):
    __tablename__ = "kyc"

    account_id = Column(UUID(as_uuid=True), ForeignKey("account.id"))
    name = Column(String, nullable=False)
    path = Column(String, nullable=False)
    status = Column(ENUM(KycStatus), nullable=False)
    description = Column(String, nullable=True)
    reason = Column(String, nullable=True)
    filename = Column(String, nullable=True)
    expiry_date = Column(Date,  nullable=True)
    issue_date = Column(Date, nullable=True)
    document_number = Column(String, nullable=True)
    kyc_type = Column(ENUM(KycType), nullable=True)



class Resource(CommonBaseModel):
    __tablename__ = "resource"

    account_id = Column(UUID(as_uuid=True), ForeignKey("account.id"))
    name = Column(String)
    nickname = Column(String)
    description = Column(String)
    currency = Column(String)
    balance = Column(Float)
    payment_type = Column(ENUM(PaymentType), nullable=True)
    type = Column(ENUM(PaymentMethod), nullable=False)
    number = Column(String)
    expiry = Column(String)
    is_primary = Column(Boolean)
    beneficiary_id = Column(String) # This is the id of the beneficiary in the payment gateway

class Calendar(CommonBaseModel):
    __tablename__ = "calendar"

    account_id = Column(UUID(as_uuid=True), ForeignKey("account.id"))
    title = Column(String)
    description = Column(String)
    start_date = Column(Date)
    end_date = Column(Date)
    start_time = Column(Time)
    end_time = Column(Time)
    timezone = Column(String)
    repeat_type = Column(ENUM(RepeatType), nullable=False)
    blocked_for_id = Column(UUID(as_uuid=True))
    blocked_for_type = Column(String)
    status = Column(ENUM(Status), default=Status.ACCEPTED, nullable=False)


class Device(CommonBaseModel):
    __tablename__ = "device"

    account_id = Column(UUID(as_uuid=True), ForeignKey("account.id"))
    device_id = Column(String)
    notification_token = Column(String)
    is_primary = Column(Boolean, nullable=True)

class Health(CommonBaseModel):
    __tablename__ = "health"

    account_id = Column(UUID(as_uuid=True), ForeignKey("account.id"))
    gender = Column(ENUM(Gender), nullable=False)
    dob = Column(Date, nullable=False)
    height= Column(Float, nullable=False)
    weight= Column(Float, nullable=False)
    blood_group= Column(String, nullable=False)
    body_temperature= Column(Float, nullable=True)
    blood_pressure= Column(String, nullable=True)
    drug_name= Column(String, nullable=True)
    route= Column(String, nullable=True) #like oral, injection, etc
    drug_dosage= Column(String, nullable=True)
    dosage_form= Column(String, nullable=True)
    quantity= Column(String, nullable=True)
    frequency= Column(String, nullable=True)
    from_id= Column(UUID(as_uuid=True), nullable=True)
    date_of_order= Column(Date, nullable=True)
    type_of_test= Column(String, nullable=True)
    report_path= Column(String, nullable=True)
    reason_for_test= Column(String, nullable=True)
    type= Column(ENUM(ReportType), nullable=True)
    sku =  Column(String, nullable=True)
    gtin =  Column(String, nullable=True)
    docs = Column(ARRAY(UUID(as_uuid=True)),nullable=True)

class Vehicle(CommonBaseModel):
    __tablename__ = "vehicle"

    account_id = Column(UUID(as_uuid=True), ForeignKey("account.id"))
    registration_number = Column(String, nullable=False, unique=True)  # TN09AB1234
    engine_number = Column(String, nullable=True)
    chassis_number = Column(String, nullable=True)
    vehicle_type = Column(String, nullable=True)
    manufacturer = Column(String, nullable=True)   # Hyundai, Honda
    model = Column(String, nullable=True)          # Creta, City
    color = Column(String, nullable=True)
    fuel_type = Column(ENUM(FuelType), nullable=True)
    engine_capacity_cc = Column(String, nullable=True)
    seating_capacity = Column(String, nullable=True)
    manufacture_year = Column(String, nullable=True)
    registration_date = Column(Date, nullable=True)
    is_primary = Column(Boolean, nullable=True) 
    docs = Column(ARRAY(UUID(as_uuid=True)),nullable=True) 
    ownership_type = Column(ENUM(OwnershipType), nullable=True)
from sqlalchemy import (
    ARRAY,
    Boolean,
    Column,
    Enum as SQLAEnum,
    String,
    DateTime,
    func,
)
from sqlalchemy.sql.sqltypes import TIMESTAMP
from sqlalchemy.sql.expression import text
from database import Base
from sqlalchemy.ext.declarative import declared_attr
from sqlalchemy.dialects.postgresql import JSONB, UUID, ENUM
import uuid
from models_enum import  SupportType, SupportSeverityType, SupportStatus
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy import Float
# Define the Enum types
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy import Column, String, JSON, Integer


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
    def is_active(cls):
        return Column(Boolean, server_default="TRUE", nullable=False)
    
    def as_dict(self):
        return {
            column.name: getattr(self, column.name) for column in self.__table__.columns
        }
    


class Support(CommonBaseModel):
    __tablename__ = "support"    

    account_id = Column(UUID(as_uuid=True), nullable=False)
    lookup_id = Column(UUID(as_uuid=True), nullable=False)
    title = Column(String, nullable=False)
    description = Column(String, nullable=True)
    type = Column(ENUM(SupportType), nullable=False)
    asset_path = Column(ARRAY(String), nullable=True)
    room_id = Column(String, nullable=True)
    severity = Column(ENUM(SupportSeverityType), nullable=False)
    status = Column(ENUM(SupportStatus), nullable=False)
    meta_data = Column(JSONB, nullable=True)
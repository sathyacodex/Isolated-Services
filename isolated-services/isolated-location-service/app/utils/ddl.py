# app/utils/db/ddl.py

import logging
from abc import abstractmethod, ABC
from typing import List, Dict

from alembic.autogenerate import comparators, renderers
from alembic.operations import Operations, MigrateOperation
from sqlalchemy import DDL
from sqlalchemy.sql import text
# from sqlmodel import SQLModel
from typing import Any

logger = logging.getLogger(__name__)

# -------------------------------------------------------------------
# Base class for custom DDL handlers
# -------------------------------------------------------------------
class DDLHandler(ABC):
    __schema_name__: str = None
    __table_name__: str = None

    @abstractmethod
    def upgrade(self, schema_name: str, table_name: str) -> List[str]:
        pass

    @abstractmethod
    def downgrade(self, schema_name: str, table_name: str) -> List[str]:
        pass

    @abstractmethod
    def ddl_name_sql_query(self, schema_name: str, table_name: str) -> str:
        pass

    @abstractmethod
    def ddl_name_from_metadata(self, schema_name: str, table_name: str) -> str:
        pass


# registry of ddl_name → handler instance
ddl_registry: Dict[str, DDLHandler] = {}


# -------------------------------------------------------------------
# Register DDL for a model
# -------------------------------------------------------------------
def create_ddl(model: Any, ddl_handler: DDLHandler):
    schema_name = getattr(model.__table__, "schema", None)
    table_name = model.__tablename__

    ddl_name = ddl_handler.ddl_name_from_metadata(schema_name, table_name)

    model.metadata.info.setdefault("ddl", []).append(
        {"schema": schema_name, "table": table_name, "ddl_name": ddl_name}
    )

    ddl_handler.__table_name__ = table_name
    ddl_handler.__schema_name__ = schema_name
    ddl_registry[ddl_name] = ddl_handler


# ---------------------- Custom Alembic Operation --------------------
@Operations.register_operation("add_ddl")
class AddDDLOp(MigrateOperation):
    def __init__(self, ddl_name, schema, table_name):
        self.ddl_name = ddl_name
        self.schema = schema
        self.table_name = table_name

    @classmethod
    def add_ddl(cls, operations, ddl_name, schema, table_name, **kw):
        op = AddDDLOp(ddl_name, schema, table_name, **kw)
        return operations.invoke(op)

    def reverse(self):
        return DropDDLOp(self.ddl_name, self.schema, self.table_name)


@Operations.register_operation("drop_ddl")
class DropDDLOp(MigrateOperation):
    def __init__(self, ddl_name, schema, table_name):
        self.ddl_name = ddl_name
        self.schema = schema
        self.table_name = table_name

    @classmethod
    def drop_ddl(cls, operations, ddl_name, schema, table_name, **kw):
        op = DropDDLOp(ddl_name, schema, table_name, **kw)
        return operations.invoke(op)

    def reverse(self):
        return AddDDLOp(self.ddl_name, self.schema, self.table_name)


# ---------------- Implementation for Alembic upgrade/downgrade -------
@Operations.implementation_for(AddDDLOp)
def add_ddl(operations, operation):
    schema = operation.schema or "public"
    ddl_object = ddl_registry[operation.ddl_name]

    for stmt in ddl_object.upgrade(schema, operation.table_name):
        operations.execute(DDL(stmt))


@Operations.implementation_for(DropDDLOp)
def drop_ddl(operations, operation):
    schema = operation.schema or "public"
    ddl_object = ddl_registry[operation.ddl_name]

    for stmt in ddl_object.downgrade(schema, operation.table_name):
        operations.execute(DDL(stmt))


# ---------------------- Autogenerate Renderers ----------------------
@renderers.dispatch_for(AddDDLOp)
def render_add_ddl(autogen_context, op):
    schema = op.schema or "public"
    return f"op.add_ddl({op.ddl_name!r}, {schema!r}, {op.table_name!r})"


@renderers.dispatch_for(DropDDLOp)
def render_drop_ddl(autogen_context, op):
    schema = op.schema or "public"
    return f"op.drop_ddl({op.ddl_name!r}, {schema!r}, {op.table_name!r})"


# -------------------- Autogenerate Comparator Hook -------------------
@comparators.dispatch_for("schema")
def compare_ddl(autogen_context, upgrade_ops, schemas):
    """
    Detect custom DDL differences between DB and metadata.
    """
    # ---- Load existing database DDL ----
    db_objects = set()

    for sch in schemas:
        schema_name = autogen_context.dialect.default_schema_name if sch is None else sch

        for ddl_name, handler in ddl_registry.items():
            q = handler.ddl_name_sql_query(schema_name, handler.__table_name__)
            try:
                result = autogen_context.connection.execute(text(q))
            except Exception:
                result = []

            for row in result:
                db_objects.add((row[0], schema_name, handler.__table_name__))

    # ---- Load metadata DDL ----
    md_list = autogen_context.metadata.info.setdefault("ddl", [])
    md_objects = set((m["ddl_name"], m["schema"], m["table"]) for m in md_list)

    # ---- Add missing ----
    for ddl_name, sch, tbl in md_objects - db_objects:
        upgrade_ops.ops.append(AddDDLOp(ddl_name, sch, tbl))

    # ---- Remove extra ----
    for ddl_name, sch, tbl in db_objects - md_objects:
        upgrade_ops.ops.append(DropDDLOp(ddl_name, sch, tbl))

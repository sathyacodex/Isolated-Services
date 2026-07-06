from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context
from models import alembic_metadata
import sys
import os
from env_reader import env
from utils import ddl


# Add project root to Python path
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))
sys.path.append(os.path.join(os.path.dirname(__file__), '../app'))

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# def include_object(object, name, type_, reflected, compare_to):
#     # Ignore PostGIS and Topology tables
#     if type_ == "table" and name in ["spatial_ref_sys", "layer", "topology"]:
#         return False
#     return True

def include_name(name, type_, parent_names):
    excluded_tables = {
        # Tables created by PostGIS extensions
        "spatial_ref_sys",
        "geometry_columns",
        "geography_columns",
        "topology",
        "raster_columns",
        "raster_overviews",
        "place",
        "tract",
        "county",
        "tabblock",
        "zip_lookup_base",
        "zip_state",
        "addr",
        "addrfeat",
        "edges",
        "faces",
        "state",
        "cousub",
        "county_lookup",
        "direction_lookup",
        "loader_variables",
        "loader_platform",
        "state_lookup",
        "street_type_lookup",
        "secondary_unit_lookup",
        "geocode_settings",
        "geocode_settings_default",
        "pagc_gaz",
        "pagc_lex",
        "pagc_rules",
        "place_lookup",
        "zip_lookup",
        "zip_lookup_all",
        "zip_state_loc",
        "bg",
        "zcta5",
        "featnames",
        "countysub_lookup",
        "tabblock20",
        "loader_lookuptables",
        "layer",  # ← include the layer table here!
    }
    return name not in excluded_tables

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
target_metadata = alembic_metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_name=include_name,
    )

    with context.begin_transaction():
        context.run_migrations()



def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    alembic_config = config.get_section(config.config_ini_section)
    alembic_config["sqlalchemy.url"] = (
        f"postgresql://{env.TIMESCALE_DB_USER}:{env.TIMESCALE_DB_PASSWORD}@{env.TIMESCALE_DB_HOST}:{env.TIMESCALE_DB_PORT}/{env.TIMESCALE_DB_NAME}"
    )
    connectable = engine_from_config(
        alembic_config,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_name=include_name,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

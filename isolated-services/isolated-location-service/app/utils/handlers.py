from typing import List
from .ddl import DDLHandler

class HypertableDDL(DDLHandler):
    def __init__(self, time_column_name: str = "created_at", interval: str = None):
        self.time_column_name = time_column_name
        self.interval = interval

    def upgrade(self, schema_name: str, table_name: str) -> List[str]:
        full_table = f"{schema_name}.{table_name}" if schema_name else table_name

        stmts = [
            "CREATE EXTENSION IF NOT EXISTS postgis;",
            f"""
            DO $$
            BEGIN
                -- Create hypertable ONLY if it does not already exist
                IF NOT EXISTS (
                    SELECT 1
                    FROM timescaledb_information.hypertables
                    WHERE hypertable_schema = '{schema_name}'
                      AND hypertable_name = '{table_name}'
                ) THEN
                    PERFORM create_hypertable(
                        '{full_table}',
                        '{self.time_column_name}',
                        if_not_exists => TRUE
                    );
                END IF;
            END $$;
            """
        ]

        if self.interval:
            stmts.append(
                f"SELECT add_retention_policy('{full_table}', INTERVAL '{self.interval}');"
            )

        return stmts

    def downgrade(self, schema_name: str, table_name: str) -> List[str]:
        full_table = f"{schema_name}.{table_name}" if schema_name else table_name
        stmts = []

        if self.interval:
            stmts.append(
                f"SELECT remove_retention_policy('{full_table}', true);"
            )

        return stmts

    def ddl_name_sql_query(self, schema_name: str, table_name: str) -> str:
        return f"""
            SELECT concat('hypertable_{schema_name}_{table_name}_{self.time_column_name}') AS name
            FROM timescaledb_information.hypertables h
            JOIN timescaledb_information.dimensions d
              ON h.hypertable_schema = d.hypertable_schema
             AND h.hypertable_name  = d.hypertable_name
            WHERE h.hypertable_schema = '{schema_name}'
              AND h.hypertable_name  = '{table_name}'
              AND d.column_name      = '{self.time_column_name}';
        """

    def ddl_name_from_metadata(self, schema_name: str, table_name: str) -> str:
        return f"hypertable_{schema_name}_{table_name}_{self.time_column_name}"

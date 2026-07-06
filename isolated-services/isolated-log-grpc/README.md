// ClickHouse Commands
create database logs;

CREATE TABLE logs.full_logs ( id UUID DEFAULT generateUUIDv4(), created_at DateTime64(3) DEFAULT now64(3), updated_at DateTime64(3) DEFAULT now64(3), metadata Map(String, String), service_name LowCardinality(String), log_type LowCardinality(String), severity LowCardinality(String), message String ) ENGINE = MergeTree PARTITION BY toDate(created_at) ORDER BY (created_at, id);
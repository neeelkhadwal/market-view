-- Enable extensions on the marketview database. Runs once on first startup.
\connect marketview

CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;

-- Schemas (kept simple for Phase 0; tables added in later phases)
CREATE SCHEMA IF NOT EXISTS ts;          -- time-series (indicators, financials)
CREATE SCHEMA IF NOT EXISTS docs;        -- document store
CREATE SCHEMA IF NOT EXISTS audit;       -- audit log
CREATE SCHEMA IF NOT EXISTS embeddings;  -- pgvector

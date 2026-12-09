-- =============================================================================
-- RetailIQ Data Platform - PostgreSQL OLTP layer
-- 01: schemas and extensions (idempotent)
--
--   audit    pipeline lineage: ingestion batches, files, data-quality results
--   staging  transient raw-text landing tables for COPY (truncated per load)
--   retail   normalized operational store (3NF)
-- =============================================================================

-- btree_gist lets an EXCLUDE constraint combine equality on integer keys with
-- overlap (&&) on date ranges, which rules out overlapping inventory intervals.
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE SCHEMA IF NOT EXISTS audit;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS retail;

COMMENT ON SCHEMA audit   IS 'Pipeline lineage and data-quality audit trail';
COMMENT ON SCHEMA staging IS 'Raw text landing tables for bulk COPY; truncated on every load';
COMMENT ON SCHEMA retail  IS 'RetailIQ normalized operational (OLTP) model, Third Normal Form';

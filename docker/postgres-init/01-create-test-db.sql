-- Runs once, on first start of an empty volume. Creates the separate test database (specs/03 §6).
-- Schema is NOT created here: Alembic is the single source of truth for tables.
CREATE DATABASE healthcare_test;

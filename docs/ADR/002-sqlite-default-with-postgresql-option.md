# ADR 002: SQLite Default with PostgreSQL Option via SQLAlchemy

- **Status:** Accepted
- **Date:** 2026-12-26

## Context
A student portfolio platform must run instantly for recruiters (`streamlit run app.py` or `pytest`) with zero external services, while also demonstrating a credible path to multi-writer production storage.

## Decision
Retain **SQLite (WAL mode + foreign keys)** as the zero-config default, and add a **SQLAlchemy 2.0 ORM layer** (`src/db_models.py`) plus idempotent versioned migrations (`src/migrations.py`) supporting PostgreSQL by setting `DATABASE_URL`. Docker Compose exposes PostgreSQL under an optional `--profile postgres`.

## Consequences
- **Pros:** Instant local demo & isolated `tmp_path` testing; clean relational migration ledger (`schema_migrations`) verified on SQLite and portable to PostgreSQL.
- **Cons:** Local CI tests run on SQLite; live PostgreSQL concurrency & pooling must be verified in a PostgreSQL container/instance before production deployment.

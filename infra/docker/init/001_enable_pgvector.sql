-- Runs once, when the data volume is first initialised.
-- Later schema changes belong in Alembic migrations (services/api), not here.
CREATE EXTENSION IF NOT EXISTS vector;

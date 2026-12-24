# Database Baseline Adoption

`0001_baseline_existing_schema` describes the five-table schema that was
inspected from the configured PostgreSQL database on 2026-11-12. The
configured database was not migrated as part of this checkpoint.

## Fresh database

For a newly created, empty database, execute the baseline migration through
the approved Alembic deployment process:

```text
alembic upgrade head
```

This creates the tables, indexes, foreign key, PostgreSQL JSONB column, and
server defaults represented by the baseline.

## Existing database

Never execute the baseline `upgrade` against an existing populated database.

1. Inspect the database schema without modification.
2. Compare tables, columns, types, nullability, primary keys, indexes,
   foreign keys, defaults, and identity/sequence behavior with the baseline.
3. Resolve any discrepancy through an explicitly reviewed migration plan.
4. Only after explicit approval, stamp the existing database at
   `0001_baseline_existing_schema`.

Stamping records migration history; it does not create or alter the existing
tables. Future schema changes must use reviewed, versioned migrations.

Alembic is declared as a project dependency, but its external distribution
was not installed in the verification environment. Migration execution and
offline SQL generation therefore remain unverified.
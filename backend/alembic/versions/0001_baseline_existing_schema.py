"""Baseline the existing five-table PostgreSQL schema.

Revision ID: 0001_baseline_existing_schema
Revises:
Create Date: 2026-11-12

This migration is a historical baseline for databases that already contain
these tables. It must not be executed against the configured application
database until that database has been explicitly stamped at this revision.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0001_baseline_existing_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reconciliation_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("source_file_name", sa.String(length=255), nullable=False),
        sa.Column("target_file_name", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_record_count", sa.Integer(), nullable=False),
        sa.Column("target_record_count", sa.Integer(), nullable=False),
        sa.Column("matched_record_count", sa.Integer(), nullable=False),
        sa.Column("discrepancy_record_count", sa.Integer(), nullable=False),
        sa.Column("missing_target_record_count", sa.Integer(), nullable=False),
        sa.Column("review_required_record_count", sa.Integer(), nullable=False),
        sa.Column("total_discrepancy_count", sa.Integer(), nullable=False),
        sa.Column(
            "reconciliation_percentage",
            postgresql.DOUBLE_PRECISION,
            nullable=False,
        ),
        sa.Column(
            "exception_percentage",
            postgresql.DOUBLE_PRECISION,
            nullable=False,
        ),
        sa.Column(
            "field_discrepancy_counts",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("entity_type", sa.String(length=100), nullable=True),
        sa.Column("entity_id", sa.String(length=100), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "cross_system_reports",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("schema_version", sa.String(length=32), nullable=False),
        sa.Column("source_system", sa.String(length=255), nullable=False),
        sa.Column("source_dataset", sa.String(length=255), nullable=False),
        sa.Column("target_system", sa.String(length=255), nullable=False),
        sa.Column("target_dataset", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "quality_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("dataset", sa.String(length=255), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("column_count", sa.Integer(), nullable=False),
        sa.Column("rule_count", sa.Integer(), nullable=False),
        sa.Column("failed_rule_count", sa.Integer(), nullable=False),
        sa.Column("score", postgresql.DOUBLE_PRECISION, nullable=False),
        sa.Column("risk", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issues_json", sa.Text(), nullable=False),
        sa.Column("rule_scores_json", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_quality_runs_dataset", "quality_runs", ["dataset"])
    op.create_table(
        "quality_assessments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("dataset", sa.String(), nullable=False),
        sa.Column("score", postgresql.DOUBLE_PRECISION, nullable=False),
        sa.Column("risk", sa.String(), nullable=False),
        sa.Column("rule_count", sa.Integer(), nullable=False),
        sa.Column("failed_rule_count", sa.Integer(), nullable=False),
        sa.Column("rule_scores", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["run_id"], ["reconciliation_runs.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_quality_assessments_run_id", "quality_assessments", ["run_id"])


def downgrade() -> None:
    raise NotImplementedError(
        "The existing-schema baseline is not destructively downgradable."
    )

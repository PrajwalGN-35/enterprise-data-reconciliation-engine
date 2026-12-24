from __future__ import annotations

import ast
import importlib
from pathlib import Path

from sqlalchemy import create_engine, inspect

from app.core.database import Base, engine
from app.core.db_init import init_db
from app.models import (
    AuditLog,
    CrossSystemReport,
    QualityAssessment,
    QualityRun,
    ReconciliationRun,
)


ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_INI = ROOT / "alembic.ini"
BASELINE = ROOT / "alembic" / "versions" / "0001_baseline_existing_schema.py"


def test_importing_app_main_does_not_call_create_all(monkeypatch):
    calls = []

    monkeypatch.setattr(
        Base.metadata,
        "create_all",
        lambda **kwargs: calls.append(kwargs),
    )

    import app.main

    importlib.reload(app.main)

    assert calls == []


def test_all_models_are_registered_before_explicit_initialization():
    assert set(Base.metadata.tables) == {
        "audit_logs",
        "cross_system_reports",
        "quality_assessments",
        "quality_runs",
        "reconciliation_runs",
    }


def test_explicit_initialization_delegates_to_create_all_for_supplied_engine(
    monkeypatch,
):
    binds = []
    isolated_engine = create_engine("sqlite:///:memory:")

    monkeypatch.setattr(
        Base.metadata,
        "create_all",
        lambda bind: binds.append(bind),
    )

    init_db(isolated_engine)
    init_db(isolated_engine)

    assert binds == [isolated_engine, isolated_engine]


def test_explicit_initialization_resolves_configured_engine_inside_function(
    monkeypatch,
):
    import app.core.db_init as db_init

    configured_engine = create_engine("sqlite:///:memory:")
    binds = []

    monkeypatch.setattr(db_init, "engine", configured_engine)
    monkeypatch.setattr(
        Base.metadata,
        "create_all",
        lambda bind: binds.append(bind),
    )

    db_init.init_db()

    assert binds == [configured_engine]


def test_explicit_initialization_creates_expected_isolated_schema():
    isolated_engine = create_engine("sqlite:///:memory:")

    init_db(isolated_engine)

    inspector = inspect(isolated_engine)
    assert set(inspector.get_table_names()) == set(Base.metadata.tables)
    assert inspector.get_indexes("quality_runs")[0]["name"] == (
        "ix_quality_runs_dataset"
    )
    assert inspector.get_indexes("quality_assessments")[0]["name"] == (
        "ix_quality_assessments_run_id"
    )
    foreign_keys = inspector.get_foreign_keys("quality_assessments")
    assert foreign_keys[0]["referred_table"] == "reconciliation_runs"


def test_alembic_configuration_does_not_embed_database_credentials():
    configuration = ALEMBIC_INI.read_text(encoding="utf-8")

    assert "sqlalchemy.url =" in configuration
    assert "postgresql://" not in configuration
    assert "password" not in configuration.lower()
    assert "DATABASE_URL" not in configuration


def test_alembic_environment_targets_registered_metadata_without_hardcoded_url():
    environment = (ROOT / "alembic" / "env.py").read_text(encoding="utf-8")
    tree = ast.parse(environment)
    names = {
        node.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Name)
    }

    assert "Base" in names
    assert "target_metadata" in environment
    assert "settings.database_url" in environment
    assert "postgresql://" not in environment


def test_baseline_declares_all_existing_tables_and_relationships():
    baseline = BASELINE.read_text(encoding="utf-8")

    for table in (
        "reconciliation_runs",
        "audit_logs",
        "cross_system_reports",
        "quality_runs",
        "quality_assessments",
    ):
        assert f'"{table}"' in baseline

    assert 'op.create_index("ix_quality_runs_dataset"' in baseline
    assert 'op.create_index("ix_quality_assessments_run_id"' in baseline
    assert 'sa.ForeignKeyConstraint(["run_id"], ["reconciliation_runs.id"])' in baseline
    assert 'postgresql.JSONB' in baseline
    assert baseline.count("postgresql.DOUBLE_PRECISION") == 4

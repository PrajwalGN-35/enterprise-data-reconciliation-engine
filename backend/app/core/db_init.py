from app.core.database import Base, engine
from sqlalchemy.engine import Engine
from ..models import (
    AuditLog,
    CrossSystemReport,
    QualityAssessment,
    QualityRun,
    ReconciliationRun,
)


def init_db(database_engine: Engine | None = None) -> None:
    """Create all registered tables for an explicitly selected database."""
    selected_engine = database_engine if database_engine is not None else engine
    Base.metadata.create_all(bind=selected_engine)


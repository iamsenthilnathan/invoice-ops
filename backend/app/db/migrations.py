from sqlalchemy import Engine, text
from app.db.models import Base


def _existing_columns(conn, table_name: str) -> set[str]:
    rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    return {row[1] for row in rows}


def run_migrations(engine: Engine) -> None:
    """
    Idempotently create all tables, apply additive column migrations,
    and record migration versions.
    """
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )
        conn.execute(
            text("INSERT OR IGNORE INTO schema_migrations (version) VALUES ('001_initial_schema')")
        )

        # Additive migration 002 for workflow audit fields
        if engine.dialect.name == "sqlite":
            run_cols = _existing_columns(conn, "invoice_runs")
            additions = [
                ("document_path", "VARCHAR(512)"),
                ("currency", "VARCHAR(8)"),
                ("po_balance_before_cents", "INTEGER"),
                ("po_balance_after_cents", "INTEGER"),
                ("recommended_next_action", "TEXT"),
                ("error_message", "TEXT"),
                ("duration_ms", "INTEGER"),
            ]
            for col_name, col_type in additions:
                if col_name not in run_cols:
                    conn.execute(text(f"ALTER TABLE invoice_runs ADD COLUMN {col_name} {col_type}"))

            ev_cols = _existing_columns(conn, "execution_stage_events")
            if "duration_ms" not in ev_cols:
                conn.execute(text("ALTER TABLE execution_stage_events ADD COLUMN duration_ms INTEGER"))

        conn.execute(
            text("INSERT OR IGNORE INTO schema_migrations (version) VALUES ('002_workflow_audit_fields')")
        )

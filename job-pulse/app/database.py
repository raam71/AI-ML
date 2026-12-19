# app/database.py
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = "sqlite:///./jobs_pipeline.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def migrate_sqlite_schema() -> None:
    """Apply additive SQLite changes needed by multi-source ingestion."""
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    if "clean_jobs" not in inspector.get_table_names():
        return

    existing_columns = {column["name"] for column in inspector.get_columns("clean_jobs")}
    with engine.begin() as connection:
        if "enrich_attempts" not in existing_columns:
            connection.execute(
                text("ALTER TABLE clean_jobs ADD COLUMN enrich_attempts INTEGER NOT NULL DEFAULT 0")
            )
        if "last_enrich_error" not in existing_columns:
            connection.execute(
                text("ALTER TABLE clean_jobs ADD COLUMN last_enrich_error VARCHAR(128)")
            )

        ai_columns = {
            "skills": "TEXT",
            "seniority": "VARCHAR(64)",
            "experience_required": "VARCHAR(128)",
            "work_mode": "VARCHAR(32)",
            "ai_model": "VARCHAR(64)",
            "ai_prompt_version": "VARCHAR(16)",
            "ai_enriched_at": "DATETIME",
        }
        for column_name, column_type in ai_columns.items():
            if column_name not in existing_columns:
                connection.execute(
                    text(f"ALTER TABLE clean_jobs ADD COLUMN {column_name} {column_type}")
                )

        run_tables = inspect(connection).get_table_names()
        if "pipeline_runs" in run_tables:
            run_columns = {
                column["name"] for column in inspect(connection).get_columns("pipeline_runs")
            }
            for column_name, column_type in {
                "total_tokens": "INTEGER NOT NULL DEFAULT 0",
                "ai_model": "VARCHAR(64)",
                "ai_prompt_version": "VARCHAR(16)",
            }.items():
                if column_name not in run_columns:
                    connection.execute(
                        text(f"ALTER TABLE pipeline_runs ADD COLUMN {column_name} {column_type}")
                    )

        # Existing records came exclusively from the LinkedIn connector before
        # source IDs were namespaced. Upgrade them in place, preserving details.
        connection.execute(
            text(
                "UPDATE clean_jobs SET job_id = 'linkedin:' || job_id "
                "WHERE source = 'linkedin' AND job_id NOT LIKE 'linkedin:%'"
            )
        )

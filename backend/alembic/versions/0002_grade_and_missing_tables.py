"""Add missing tables and test_results.grade column.

Revision ID: 0002_grade_and_missing_tables
Revises: 0001_initial_schema
Create Date: 2026-12-02 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_grade_and_missing_tables"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # test_results tablosuna grade kolonu ekle
    op.execute(
        "ALTER TABLE test_results ADD COLUMN IF NOT EXISTS grade VARCHAR(32)"
    )

    # Migration dışında oluşturulmuş tabloları tanımla (IF NOT EXISTS ile güvenli)
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS document_text_chunks (
            id UUID PRIMARY KEY,
            document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            chunk_id VARCHAR(64) NOT NULL,
            text TEXT NOT NULL,
            chunk_index INTEGER NOT NULL DEFAULT 0,
            word_count INTEGER NOT NULL DEFAULT 0,
            char_count INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_document_text_chunks_document_id ON document_text_chunks(document_id)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS document_embeddings (
            id VARCHAR(64) PRIMARY KEY,
            document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            text_chunk_id VARCHAR(64) NOT NULL,
            vector DOUBLE PRECISION[] NOT NULL,
            model_name VARCHAR(128) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_document_embeddings_document_id ON document_embeddings(document_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_document_embeddings_text_chunk_id ON document_embeddings(text_chunk_id)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS question_embeddings (
            id VARCHAR(64) PRIMARY KEY,
            question_id UUID NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
            question_text TEXT NOT NULL,
            vector DOUBLE PRECISION[] NOT NULL,
            model_name VARCHAR(128) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_question_embeddings_question_id UNIQUE (question_id)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_question_embeddings_question_id ON question_embeddings(question_id)"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_sessions (
            id SERIAL PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token VARCHAR(64) NOT NULL UNIQUE,
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_sessions_token ON user_sessions(token)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_sessions_user_id ON user_sessions(user_id)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE test_results DROP COLUMN IF EXISTS grade")
    op.execute("DROP TABLE IF EXISTS user_sessions")
    op.execute("DROP TABLE IF EXISTS question_embeddings")
    op.execute("DROP TABLE IF EXISTS document_embeddings")
    op.execute("DROP TABLE IF EXISTS document_text_chunks")

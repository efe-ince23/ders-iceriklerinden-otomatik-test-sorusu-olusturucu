"""Initialize database tables that don't exist in models."""

from sqlalchemy import text

from app.db.session import engine


def create_user_sessions_table():
    """Create user_sessions table for authentication."""
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS user_sessions (
                id SERIAL PRIMARY KEY,
                user_id UUID NOT NULL,
                token VARCHAR(64) UNIQUE NOT NULL,
                expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
                created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """))
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS idx_user_sessions_token ON user_sessions(token)
        """))
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS idx_user_sessions_user_id ON user_sessions(user_id)
        """))
    print("user_sessions table created")


if __name__ == "__main__":
    create_user_sessions_table()

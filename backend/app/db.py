import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()  # reads DATABASE_URL (and API keys) from backend/.env

# Set DATABASE_URL in .env. The default here matches the docker run command.
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://pagewise:pagewise@localhost:5433/pagewise"
)

SCHEMA_FILE = Path(__file__).parent / "schema.sql"


def get_conn():
    """Open a new database connection. Rows come back as dicts, like {"id": 1, "title": "..."}."""
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def init_db():
    """Create the tables if they don't exist yet. Runs once when the server starts."""
    with get_conn() as conn:
        conn.execute(SCHEMA_FILE.read_text())
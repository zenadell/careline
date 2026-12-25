"""A nurse comes on the call on which the AI stays with a woman in danger, and other hospitals are asked if her own does not react.

Revision ID: 0011

Safe on a new database too, where 0001 already created the columns from the live models.
"""
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

COLUMNS = [
    ("calls", "joined_at", "timestamptz"),
    ("alerts", "taken_by_id", "uuid REFERENCES hospitals(id)"),
    ("alerts", "also_asked", "jsonb NOT NULL DEFAULT '[]'::jsonb"),
]


def upgrade() -> None:
    for table, column, spec in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {spec}")


def downgrade() -> None:
    for table, column, _ in COLUMNS:
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {column}")

"""The voice each clinic chose for its calls.

Revision ID: 0003

Safe on a new database too, where 0001 already created the column from the live models.
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE hospitals ADD COLUMN IF NOT EXISTS voice varchar(40) NOT NULL DEFAULT 'en-ke-podcaster-1'")


def downgrade() -> None:
    op.execute("ALTER TABLE hospitals DROP COLUMN IF EXISTS voice")

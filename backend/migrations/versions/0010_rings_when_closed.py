"""A phone that has said yes is rung also while its CareLine page is closed (services/push.py).

Revision ID: 0010

Safe on a new database too, where 0001 already created the column from the live models.
"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS push_to text")


def downgrade() -> None:
    op.execute("ALTER TABLE sessions DROP COLUMN IF EXISTS push_to")

"""A mother makes her own account, and codes come only by SMS. The codes that clinics gave out stop working.

Revision ID: 0008

Safe on a new database too, where 0001 already created the columns from the live models.
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE patients ADD COLUMN IF NOT EXISTS self_registered boolean NOT NULL DEFAULT false")
    op.execute("DELETE FROM mother_otps WHERE given_by = 'clinic'")  # 0005 adds this column on a new database too
    op.execute("ALTER TABLE mother_otps DROP COLUMN IF EXISTS given_by")


def downgrade() -> None:
    op.execute("ALTER TABLE mother_otps ADD COLUMN IF NOT EXISTS given_by varchar(10) NOT NULL DEFAULT 'sms'")
    op.execute("ALTER TABLE patients DROP COLUMN IF EXISTS self_registered")

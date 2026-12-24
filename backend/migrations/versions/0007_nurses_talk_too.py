"""A nurse can pick up a patient's call, and can ring a patient herself. Each facility chooses who picks up first.

Revision ID: 0007

Safe on a new database too, where 0001 already created the columns from the live models.
"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

APP_ROLE = "careline_app"
COLUMNS = [
    ("hospitals", "answers", "varchar(10) NOT NULL DEFAULT 'nurse'"),
    ("calls", "nurse_id", "uuid REFERENCES users(id)"),
    ("calls", "rings_clinic_until", "timestamptz"),
]

# This backend was restarted while a patient's call rang at her clinic: the AI still takes it.
NOBODY_TOOK = """
CREATE FUNCTION calls_nobody_took() RETURNS TABLE(id uuid, hospital_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT c.id, c.hospital_id FROM calls c
  WHERE c.status = 'ringing' AND c.rings_clinic_until < now() - interval '5 seconds'
    AND c.created_at > now() - interval '3 minutes' LIMIT 50
$$"""

# A nurse who rings a patient waits on the line herself, so that rings for one minute, like a call to her family.
UNFINISHED = """
CREATE OR REPLACE FUNCTION unfinished_calls(p_ring_minutes integer)
RETURNS TABLE(id uuid, hospital_id uuid, outcome text, old boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT c.id, c.hospital_id, CASE c.status WHEN 'ringing' THEN 'no_answer' ELSE 'failed' END,
         c.created_at < now() - interval '2 hours'
  FROM calls c
  WHERE (c.status = 'ringing' AND c.created_at < now() -
         CASE WHEN c.call_type IN ({kinds}) THEN interval '60 seconds' ELSE make_interval(mins => p_ring_minutes) END)
     OR (c.status = 'in_progress' AND coalesce(c.started_at, c.created_at) < now() - interval '1 hour')
  ORDER BY c.created_at LIMIT 50
$$"""


def upgrade() -> None:
    for table, column, spec in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {spec}")
    op.execute(NOBODY_TOOK)
    op.execute("REVOKE ALL ON FUNCTION calls_nobody_took() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION calls_nobody_took() TO {APP_ROLE}")
    op.execute(UNFINISHED.format(kinds="'family_alert', 'nurse'"))


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS calls_nobody_took()")
    op.execute(UNFINISHED.format(kinds="'family_alert'"))
    for table, column, _ in COLUMNS:
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {column}")

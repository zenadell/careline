"""She is asked a few questions before a danger sign is decided, and how strong it is and since when is kept.

Revision ID: 0006

Safe on a new database too, where 0001 already created the columns from the live models.
"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

APP_ROLE = "careline_app"
COLUMNS = [
    ("symptom_observations", "strong", "boolean"),
    ("symptom_observations", "still_there", "boolean"),
    ("symptom_observations", "since", "text"),
    ("calls", "decide_by", "timestamptz"),
]

# The voice agent broke down, or she hung up, while she was being asked more: the scheduler decides with what is known.
UNDECIDED = """
CREATE FUNCTION undecided_calls() RETURNS TABLE(id uuid, hospital_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT c.id, c.hospital_id FROM calls c WHERE c.decide_by < now() ORDER BY c.decide_by LIMIT 50
$$"""

# She stays on the line while her family's phone rings, so it rings for one minute.
UNFINISHED = """
CREATE OR REPLACE FUNCTION unfinished_calls(p_ring_minutes integer)
RETURNS TABLE(id uuid, hospital_id uuid, outcome text, old boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT c.id, c.hospital_id, CASE c.status WHEN 'ringing' THEN 'no_answer' ELSE 'failed' END,
         c.created_at < now() - interval '2 hours'
  FROM calls c
  WHERE (c.status = 'ringing' AND c.created_at < now() -
         CASE c.call_type WHEN 'family_alert' THEN interval '{seconds} seconds' ELSE make_interval(mins => p_ring_minutes) END)
     OR (c.status = 'in_progress' AND coalesce(c.started_at, c.created_at) < now() - interval '1 hour')
  ORDER BY c.created_at LIMIT 50
$$"""


def upgrade() -> None:
    for table, column, spec in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {spec}")
    op.execute("CREATE INDEX IF NOT EXISTS ix_calls_decide_by ON calls (decide_by) WHERE decide_by IS NOT NULL")
    op.execute(UNDECIDED)
    op.execute("REVOKE ALL ON FUNCTION undecided_calls() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION undecided_calls() TO {APP_ROLE}")
    op.execute(UNFINISHED.format(seconds=60))


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS undecided_calls()")
    op.execute(UNFINISHED.format(seconds=90))
    for table, column, _ in COLUMNS:
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {column}")

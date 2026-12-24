"""How CareLine calls, set in the admin portal, and calls that nobody answered.

Revision ID: 0004

Safe on a new database too, where 0001 already created the table from the live models.
"""
from alembic import op

from app.models import Base

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

APP_ROLE = "careline_app"

# With automatic calls switched off, only two kinds still ring: a member of staff pressed "Call now", and a family that
# must hear about a danger sign.
CLAIM = """
CREATE FUNCTION claim_due_follow_ups(p_limit integer, p_automatic boolean)
RETURNS TABLE(id uuid, hospital_id uuid)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public AS $$
  UPDATE follow_ups f SET status = 'dispatching', attempts = f.attempts + 1
  WHERE f.id IN (
    SELECT f2.id FROM follow_ups f2 JOIN hospitals h ON h.id = f2.hospital_id
    WHERE f2.status = 'scheduled' AND f2.scheduled_at <= now() AND h.status = 'approved'
      AND (p_automatic OR f2.call_type = 'family_alert' OR f2.reason = 'Call now (staff request)')
    ORDER BY f2.scheduled_at LIMIT p_limit FOR UPDATE OF f2 SKIP LOCKED)
  RETURNING f.id, f.hospital_id
$$"""

# Rang too long, or was never closed because the voice agent broke down. `old`: hours ago, so nobody is rung again for it.
UNFINISHED = """
CREATE FUNCTION unfinished_calls(p_ring_minutes integer)
RETURNS TABLE(id uuid, hospital_id uuid, outcome text, old boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT c.id, c.hospital_id, CASE c.status WHEN 'ringing' THEN 'no_answer' ELSE 'failed' END,
         c.created_at < now() - interval '2 hours'
  FROM calls c
  WHERE (c.status = 'ringing' AND c.created_at < now() - make_interval(mins => p_ring_minutes))
     OR (c.status = 'in_progress' AND coalesce(c.started_at, c.created_at) < now() - interval '1 hour')
  ORDER BY c.created_at LIMIT 50
$$"""

FUNCTIONS = ["claim_due_follow_ups(integer, boolean)", "unfinished_calls(integer)"]


def upgrade() -> None:
    Base.metadata.tables["call_settings"].create(op.get_bind(), checkfirst=True)
    op.execute("INSERT INTO call_settings (id) VALUES (1) ON CONFLICT DO NOTHING")
    op.execute("ALTER TABLE call_settings ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY anyone_reads ON call_settings FOR SELECT TO {APP_ROLE} USING (true)")
    op.execute(f"""CREATE POLICY platform_changes ON call_settings FOR UPDATE TO {APP_ROLE}
                   USING (app_scope() = 'platform') WITH CHECK (app_scope() = 'platform')""")
    op.execute(f"GRANT SELECT, UPDATE ON call_settings TO {APP_ROLE}")

    op.execute("DROP FUNCTION IF EXISTS claim_due_follow_ups(integer)")
    op.execute(CLAIM)
    op.execute(UNFINISHED)
    for f in FUNCTIONS:
        op.execute(f"REVOKE ALL ON FUNCTION {f} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {f} TO {APP_ROLE}")


def downgrade() -> None:
    for f in FUNCTIONS:
        op.execute(f"DROP FUNCTION IF EXISTS {f}")
    op.execute(CLAIM.replace(", p_automatic boolean", "").replace(
        "\n      AND (p_automatic OR f2.call_type = 'family_alert' OR f2.reason = 'Call now (staff request)')", ""))
    op.execute("REVOKE ALL ON FUNCTION claim_due_follow_ups(integer) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION claim_due_follow_ups(integer) TO {APP_ROLE}")
    op.execute("DROP TABLE IF EXISTS call_settings")

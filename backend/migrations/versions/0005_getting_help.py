"""CareLine gets help itself: the nearest hospital, a call to her family, and a case handed over to another facility.
Also sign-in codes from the clinic, and a screen for the family member who is rung.

Revision ID: 0005

Safe on a new database too, where 0001 already created the columns from the live models.
"""
from alembic import op
from sqlalchemy import select, update

from app.crypto import phone_index
from app.models import EmergencyContact

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

APP_ROLE = "careline_app"

COLUMNS = [
    ("hospitals", "latitude", "double precision"),
    ("hospitals", "longitude", "double precision"),
    ("mother_otps", "given_by", "varchar(10) NOT NULL DEFAULT 'sms'"),
    ("patients", "phone_checked_at", "timestamptz"),
    ("emergency_contacts", "phone_index", "varchar(64)"),
    ("follow_ups", "alert_id", "uuid"),
    ("calls", "gps", "text"),
    ("alerts", "can_go", "boolean"),
    ("alerts", "go_to_id", "uuid REFERENCES hospitals(id)"),
    ("alerts", "family", "varchar(20) NOT NULL DEFAULT ''"),
    ("alerts", "take_over_at", "timestamptz"),
    ("alerts", "parent_id", "uuid"),
    ("alerts", "handover", "text"),
]

COUNT = """
CREATE FUNCTION family_contact_count(p_index text) RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT count(*)::int FROM emergency_contacts c JOIN patients p ON p.id = c.patient_id JOIN hospitals h ON h.id = c.hospital_id
  WHERE c.phone_index = p_index AND p.status = 'active' AND h.status = 'approved'
$$"""

# A family that does not pick up must not keep the nurses waiting for as long as a check-in may ring.
UNFINISHED = """
CREATE FUNCTION unfinished_calls(p_ring_minutes integer)
RETURNS TABLE(id uuid, hospital_id uuid, outcome text, old boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT c.id, c.hospital_id, CASE c.status WHEN 'ringing' THEN 'no_answer' ELSE 'failed' END,
         c.created_at < now() - interval '2 hours'
  FROM calls c
  WHERE (c.status = 'ringing' AND c.created_at < now() - {ring})
     OR (c.status = 'in_progress' AND coalesce(c.started_at, c.created_at) < now() - interval '1 hour')
  ORDER BY c.created_at LIMIT 50
$$"""
SOONER = "CASE c.call_type WHEN 'family_alert' THEN interval '90 seconds' ELSE make_interval(mins => p_ring_minutes) END"


def _allow(function: str) -> None:
    op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO {APP_ROLE}")


def upgrade() -> None:
    for table, column, spec in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {spec}")
    op.execute("CREATE INDEX IF NOT EXISTS ix_emergency_contacts_phone_index ON emergency_contacts (phone_index)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_alerts_parent_id ON alerts (parent_id)")

    db = op.get_bind()
    for contact_id, phone in db.execute(select(EmergencyContact.id, EmergencyContact.phone)
                                        .where(EmergencyContact.phone_index.is_(None))).all():
        db.execute(update(EmergencyContact).where(EmergencyContact.id == contact_id).values(phone_index=phone_index(phone)))

    # Somebody who signs in as family sees who they are the contact of, and the calls that ring them. Nothing else of hers.
    op.execute(f"""CREATE POLICY family_read ON emergency_contacts FOR SELECT TO {APP_ROLE}
                   USING (app_scope() = 'family' AND phone_index = app_mother_index())""")
    op.execute(f"""CREATE POLICY family_read ON calls FOR SELECT TO {APP_ROLE}
                   USING (app_scope() = 'family' AND call_type = 'family_alert' AND patient_id IN
                          (SELECT patient_id FROM emergency_contacts WHERE phone_index = app_mother_index()))""")
    op.execute(COUNT)
    _allow("family_contact_count(text)")
    op.execute("DROP FUNCTION unfinished_calls(integer)")
    op.execute(UNFINISHED.format(ring=SOONER))
    _allow("unfinished_calls(integer)")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS family_read ON calls")
    op.execute("DROP POLICY IF EXISTS family_read ON emergency_contacts")
    op.execute("DROP FUNCTION IF EXISTS family_contact_count(text)")
    op.execute("DROP FUNCTION IF EXISTS unfinished_calls(integer)")
    op.execute(UNFINISHED.format(ring="make_interval(mins => p_ring_minutes)"))
    _allow("unfinished_calls(integer)")
    op.execute("DELETE FROM alerts WHERE source = 'referral'")
    for table, column, _ in COLUMNS:
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {column}")

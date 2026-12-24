"""A mother invites the person CareLine rings for her with a link. They need no code by SMS.

An invited person sees only the mother who invited them. Whoever proves a phone number by SMS sees everybody who gave that number.

Revision ID: 0009

Safe on a new database too, where 0001 already created the columns from the live models.
"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

APP_ROLE = "careline_app"
MINE = "(phone_index = app_mother_index() OR guest_index = app_mother_index())"
OPEN = """
CREATE FUNCTION open_family_invite(p_hash text, p_guest text) RETURNS text
LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
  UPDATE emergency_contacts c SET invite_hash = NULL, invite_until = NULL, guest_index = coalesce(c.guest_index, p_guest),
         joined_at = coalesce(c.joined_at, now())
  FROM patients p, hospitals h
  WHERE c.invite_hash = p_hash AND c.invite_until > now()
    AND p.id = c.patient_id AND h.id = c.hospital_id AND p.status = 'active' AND h.status = 'approved'
  RETURNING c.guest_index
$$"""
JOINED = """
CREATE FUNCTION family_joined(p_index text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public AS $$
  UPDATE emergency_contacts SET joined_at = now() WHERE phone_index = p_index AND joined_at IS NULL
$$"""


def _policies(whose: str) -> None:
    op.execute("DROP POLICY IF EXISTS family_read ON calls")
    op.execute("DROP POLICY IF EXISTS family_read ON emergency_contacts")
    op.execute(f"CREATE POLICY family_read ON emergency_contacts FOR SELECT TO {APP_ROLE} USING (app_scope() = 'family' AND {whose})")
    op.execute(f"""CREATE POLICY family_read ON calls FOR SELECT TO {APP_ROLE}
                   USING (app_scope() = 'family' AND call_type = 'family_alert' AND patient_id IN
                          (SELECT patient_id FROM emergency_contacts WHERE {whose}))""")


def upgrade() -> None:
    for column, spec in (("invite_hash", "varchar(64) UNIQUE"), ("invite_until", "timestamptz"), ("guest_index", "varchar(64) UNIQUE"),
                         ("joined_at", "timestamptz")):
        op.execute(f"ALTER TABLE emergency_contacts ADD COLUMN IF NOT EXISTS {column} {spec}")
    _policies(MINE)
    op.execute(OPEN)
    op.execute(JOINED)
    for function in ("open_family_invite(text, text)", "family_joined(text)"):
        op.execute(f"REVOKE ALL ON FUNCTION {function} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {function} TO {APP_ROLE}")


def downgrade() -> None:
    _policies("phone_index = app_mother_index()")
    op.execute("DROP FUNCTION IF EXISTS open_family_invite(text, text)")
    op.execute("DROP FUNCTION IF EXISTS family_joined(text)")
    for column in ("invite_hash", "invite_until", "guest_index", "joined_at"):
        op.execute(f"ALTER TABLE emergency_contacts DROP COLUMN IF EXISTS {column}")

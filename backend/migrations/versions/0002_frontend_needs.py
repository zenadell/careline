"""Appointments management, assignments, facility settings, alert notes and mother requests.

Revision ID: 0002

0001 creates tables from the live models, so on a new database these columns already
exist when this runs. Every step is therefore safe to run in both cases.
"""
from alembic import op

from app.models import Base

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

APP_ROLE = "careline_app"

COLUMNS = [
    ("hospitals", "checkin_time", "time NOT NULL DEFAULT '10:00'"),
    ("hospitals", "languages", """jsonb NOT NULL DEFAULT '["pcm", "en", "yo", "ha", "ig"]'"""),
    ("hospitals", "sms_escalation", "boolean NOT NULL DEFAULT true"),
    ("patients", "assigned_to", "uuid REFERENCES users(id)"),
    ("appointments", "scheduled_time", "time"),
    ("follow_ups", "assigned_to", "uuid REFERENCES users(id)"),
    ("follow_ups", "appointment_id", "uuid REFERENCES appointments(id) ON DELETE SET NULL"),
    ("alerts", "source", "varchar(20) NOT NULL DEFAULT 'call'"),
    ("alerts", "request_reason", "text"),
]


def upgrade() -> None:
    for table, column, spec in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {spec}")
    # A mother's callback request is an alert that did not come from a call.
    op.execute("ALTER TABLE alerts ALTER COLUMN call_id DROP NOT NULL")
    op.execute("ALTER TABLE alerts ALTER COLUMN assessment_id DROP NOT NULL")
    op.execute("""ALTER TABLE alerts ADD CONSTRAINT ck_alerts_call_source
                  CHECK (source <> 'call' OR (call_id IS NOT NULL AND assessment_id IS NOT NULL))""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_follow_ups_appointment_id ON follow_ups (appointment_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_appointments_day ON appointments (hospital_id, scheduled_for)")

    Base.metadata.tables["alert_notes"].create(op.get_bind(), checkfirst=True)
    op.execute("ALTER TABLE alert_notes ENABLE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY tenant_isolation ON alert_notes TO {APP_ROLE}
                   USING (hospital_id = app_hospital_id()) WITH CHECK (hospital_id = app_hospital_id())""")
    op.execute(f"GRANT SELECT, INSERT ON alert_notes TO {APP_ROLE}")  # notes are never edited or deleted

    # A signed-in mother may also read her own upcoming calls and emergency contact.
    for t in ("follow_ups", "emergency_contacts"):
        op.execute(f"""CREATE POLICY mother_read ON {t} FOR SELECT TO {APP_ROLE}
                       USING (app_scope() = 'mother' AND patient_id IN
                              (SELECT id FROM patients WHERE phone_index = app_mother_index()))""")

    # Link existing check-in calls to the visit they remind about (two days before it).
    op.execute("""UPDATE follow_ups f SET appointment_id = a.id FROM appointments a
                  WHERE f.appointment_id IS NULL AND f.call_type = 'checkin' AND f.patient_id = a.patient_id
                    AND a.kind = 'anc'
                    AND f.reason = 'Routine antenatal check-in'
                    AND (f.scheduled_at AT TIME ZONE 'Africa/Lagos')::date = a.scheduled_for - 2""")


def downgrade() -> None:
    for t in ("follow_ups", "emergency_contacts"):
        op.execute(f"DROP POLICY IF EXISTS mother_read ON {t}")
    op.execute("DROP TABLE IF EXISTS alert_notes")
    op.execute("ALTER TABLE alerts DROP CONSTRAINT IF EXISTS ck_alerts_call_source")
    for table, column, _ in reversed(COLUMNS):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {column}")

"""Initial schema, row-level security, grants and narrowly scoped cross-tenant functions.

Revision ID: 0001
"""
from alembic import op

from app.models import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APP_ROLE = "careline_app"

# Tables that belong to one hospital. RLS: a request only sees its own hospital's rows.
TENANT_TABLES = [
    "patients", "patient_consents", "emergency_contacts", "pregnancies", "appointments",
    "follow_ups", "calls", "symptom_observations", "clinical_assessments", "alerts", "notifications",
]
# Clinical records are never deleted by the application (retention is a separate, audited process).
NO_DELETE = {"patients", "patient_consents", "calls", "symptom_observations", "clinical_assessments",
             "alerts", "notifications"}
# What a signed-in mother can read: her own records, matched by phone index, in any hospital.
MOTHER_READ_BY_PATIENT = ["pregnancies", "appointments", "calls", "clinical_assessments"]

SQL_HELPERS = """
CREATE FUNCTION app_hospital_id() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT nullif(current_setting('app.hospital_id', true), '')::uuid $$;
CREATE FUNCTION app_scope() RETURNS text LANGUAGE sql STABLE AS
  $$ SELECT coalesce(current_setting('app.scope', true), '') $$;
CREATE FUNCTION app_mother_index() RETURNS text LANGUAGE sql STABLE AS
  $$ SELECT nullif(current_setting('app.mother_index', true), '') $$;
"""

# SECURITY DEFINER functions run as the owner (which is not subject to RLS) and return only
# the minimum needed. They are the ONLY ways the app can look across hospitals.
SQL_DEFINER = """
CREATE FUNCTION voice_find_patients(p_index text)
RETURNS TABLE(patient_id uuid, hospital_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT p.id, p.hospital_id FROM patients p JOIN hospitals h ON h.id = p.hospital_id
  WHERE p.phone_index = p_index AND p.status = 'active' AND h.status = 'approved'
  ORDER BY p.created_at DESC
$$;

CREATE FUNCTION mother_record_count(p_index text) RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT count(*)::int FROM patients p JOIN hospitals h ON h.id = p.hospital_id
  WHERE p.phone_index = p_index AND h.status = 'approved'
$$;

CREATE FUNCTION claim_due_follow_ups(p_limit integer)
RETURNS TABLE(id uuid, hospital_id uuid)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public AS $$
  UPDATE follow_ups f SET status = 'dispatching', attempts = f.attempts + 1
  WHERE f.id IN (
    SELECT f2.id FROM follow_ups f2 JOIN hospitals h ON h.id = f2.hospital_id
    WHERE f2.status = 'scheduled' AND f2.scheduled_at <= now() AND h.status = 'approved'
    ORDER BY f2.scheduled_at LIMIT p_limit FOR UPDATE OF f2 SKIP LOCKED)
  RETURNING f.id, f.hospital_id
$$;

CREATE FUNCTION call_hospital(p_call_id uuid) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT hospital_id FROM calls WHERE id = p_call_id
$$;

-- De-identified platform metrics: counts only, no patient fields.
CREATE FUNCTION platform_stats() RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT jsonb_build_object(
    'hospitals', (SELECT jsonb_object_agg(status, n) FROM (SELECT status, count(*) n FROM hospitals GROUP BY status) s),
    'patients_active', (SELECT count(*) FROM patients WHERE status = 'active'),
    'pregnancies_active', (SELECT count(*) FROM pregnancies WHERE status = 'active'),
    'follow_ups', (SELECT jsonb_object_agg(status, n) FROM (SELECT status, count(*) n FROM follow_ups GROUP BY status) s),
    'calls', (SELECT jsonb_object_agg(status, n) FROM (SELECT status, count(*) n FROM calls GROUP BY status) s),
    'alerts', (SELECT jsonb_object_agg(severity || ':' || status, n)
               FROM (SELECT severity, status, count(*) n FROM alerts GROUP BY severity, status) s),
    'calls_last_24h', (SELECT count(*) FROM calls WHERE created_at > now() - interval '24 hours'),
    'median_minutes_to_ack', (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM acknowledged_at - created_at) / 60)
                              FROM alerts WHERE acknowledged_at IS NOT NULL)
  )
$$;

CREATE FUNCTION hospital_activity() RETURNS TABLE(hospital_id uuid, patients bigint, open_alerts bigint, calls bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT h.id,
    (SELECT count(*) FROM patients p WHERE p.hospital_id = h.id),
    (SELECT count(*) FROM alerts a WHERE a.hospital_id = h.id AND a.status <> 'resolved'),
    (SELECT count(*) FROM calls c WHERE c.hospital_id = h.id)
  FROM hospitals h
$$;

CREATE FUNCTION audit_last_hash() RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT coalesce((SELECT hash FROM audit_logs ORDER BY id DESC LIMIT 1), repeat('0', 64))
$$;

-- The ONLY way the app can write to the audit log. The entry must chain onto the current
-- last hash (callers hold the advisory lock), so the chain cannot be forked or rewritten.
CREATE FUNCTION audit_append(p_at timestamptz, p_actor_type text, p_actor_id text, p_hospital_id uuid,
  p_action text, p_entity_type text, p_entity_id text, p_ip text, p_details jsonb, p_prev_hash text, p_hash text)
RETURNS void LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public AS $$
BEGIN
  IF p_prev_hash IS DISTINCT FROM (SELECT coalesce((SELECT hash FROM audit_logs ORDER BY id DESC LIMIT 1), repeat('0', 64))) THEN
    RAISE EXCEPTION 'audit chain mismatch';
  END IF;
  INSERT INTO audit_logs (at, actor_type, actor_id, hospital_id, action, entity_type, entity_id, ip, details, prev_hash, hash)
  VALUES (p_at, p_actor_type, p_actor_id, p_hospital_id, p_action, p_entity_type, p_entity_id, p_ip, p_details, p_prev_hash, p_hash);
END $$;

CREATE FUNCTION audit_all(p_limit integer) RETURNS SETOF audit_logs
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT * FROM audit_logs ORDER BY id DESC LIMIT p_limit
$$;

CREATE FUNCTION audit_chain() RETURNS SETOF audit_logs
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT * FROM audit_logs ORDER BY id
$$;
"""

DEFINER_FUNCS = ["voice_find_patients(text)", "mother_record_count(text)", "claim_due_follow_ups(integer)",
                 "call_hospital(uuid)", "platform_stats()", "hospital_activity()", "audit_last_hash()",
                 "audit_all(integer)", "audit_chain()",
                 "audit_append(timestamptz, text, text, uuid, text, text, text, text, jsonb, text, text)"]


def _exec_functions(block: str) -> None:
    """asyncpg runs one statement per call; every statement in these blocks ends with '$$;'."""
    for stmt in block.split("$$;"):
        if stmt.strip():
            op.execute(stmt + "$$")


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind)
    _exec_functions(SQL_HELPERS)

    for t in TENANT_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_isolation ON {t} TO {APP_ROLE}
                       USING (hospital_id = app_hospital_id()) WITH CHECK (hospital_id = app_hospital_id())""")
        privs = "SELECT, INSERT, UPDATE" + ("" if t in NO_DELETE else ", DELETE")
        op.execute(f"GRANT {privs} ON {t} TO {APP_ROLE}")

    op.execute(f"""CREATE POLICY mother_read ON patients FOR SELECT TO {APP_ROLE}
                   USING (app_scope() = 'mother' AND phone_index = app_mother_index())""")
    for t in MOTHER_READ_BY_PATIENT:
        op.execute(f"""CREATE POLICY mother_read ON {t} FOR SELECT TO {APP_ROLE}
                       USING (app_scope() = 'mother' AND patient_id IN
                              (SELECT id FROM patients WHERE phone_index = app_mother_index()))""")

    # Memberships: own hospital, or the platform admin scope (no patient data in this table).
    op.execute("ALTER TABLE hospital_memberships ENABLE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY membership_access ON hospital_memberships TO {APP_ROLE}
                   USING (hospital_id = app_hospital_id() OR app_scope() IN ('platform', 'auth'))
                   WITH CHECK (hospital_id = app_hospital_id() OR app_scope() = 'platform')""")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON hospital_memberships TO {APP_ROLE}")

    # Platform tables without patient data.
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON hospitals, users TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON sessions, mother_otps TO {APP_ROLE}")

    # Audit log: the app can only append through audit_append(). No UPDATE or DELETE, ever.
    op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY audit_read ON audit_logs FOR SELECT TO {APP_ROLE}
                   USING (hospital_id = app_hospital_id())""")
    op.execute(f"GRANT SELECT ON audit_logs TO {APP_ROLE}")  # writes only via audit_append()

    _exec_functions(SQL_DEFINER)
    for f in DEFINER_FUNCS:
        op.execute(f"REVOKE ALL ON FUNCTION {f} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {f} TO {APP_ROLE}")


def downgrade() -> None:
    for f in DEFINER_FUNCS:
        op.execute(f"DROP FUNCTION IF EXISTS {f}")
    Base.metadata.drop_all(op.get_bind())
    op.execute("DROP FUNCTION IF EXISTS app_hospital_id(), app_scope(), app_mother_index()")

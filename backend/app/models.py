"""Database tables. Every hospital-owned table has hospital_id and is protected by
PostgreSQL row-level security (see migrations). Sensitive text uses Encrypted*."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from .crypto import cipher


class EncryptedText(TypeDecorator):
    """Encrypted at rest with AES-GCM; the column name is the associated data."""

    impl = Text
    cache_ok = True

    def __init__(self, context: str):
        super().__init__()
        self.context = context

    def process_bind_param(self, value, dialect):
        return None if value is None else cipher().encrypt(str(value), self.context)

    def process_result_value(self, value, dialect):
        return None if value is None else cipher().decrypt(value, self.context)


class Base(DeclarativeBase):
    pass


ALL_LANGUAGES = ("pcm", "en", "yo", "ha", "ig")


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _hospital_fk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("hospitals.id", ondelete="RESTRICT"), nullable=False, index=True)


# --- platform -------------------------------------------------------------------

class Hospital(Base):
    __tablename__ = "hospitals"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|approved|suspended|rejected
    facility_type: Mapped[str] = mapped_column(String(40), default="primary_health_centre")
    address: Mapped[str] = mapped_column(String(300), default="")
    state: Mapped[str] = mapped_column(String(60), default="")
    lga: Mapped[str] = mapped_column(String(80), default="")
    phone: Mapped[str] = mapped_column(String(30), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = _created()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Facility settings (West Africa Time)
    checkin_time: Mapped[time] = mapped_column(Time, default=time(10, 0), server_default="10:00")
    languages: Mapped[list] = mapped_column(JSONB, default=lambda: list(ALL_LANGUAGES),
                                            server_default='["pcm", "en", "yo", "ha", "ig"]')
    sms_escalation: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str] = mapped_column(String(254), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20), default="hospital_staff")  # platform_admin|hospital_staff
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret: Mapped[str | None] = mapped_column(EncryptedText("users.mfa_secret"))
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class Membership(Base):
    __tablename__ = "hospital_memberships"
    __table_args__ = (UniqueConstraint("user_id", "hospital_id"),)
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    role: Mapped[str] = mapped_column(String(30))  # hospital_admin|clinician|nurse|viewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _created()


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = _id()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    portal: Mapped[str] = mapped_column(String(20))  # hospital|admin|mother
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    mother_phone_index: Mapped[str | None] = mapped_column(String(64))
    mfa_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(300), default="")


class MotherOtp(Base):
    __tablename__ = "mother_otps"
    id: Mapped[uuid.UUID] = _id()
    phone_index: Mapped[str] = mapped_column(String(64), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


# --- patients (tenant data) --------------------------------------------------------

class Patient(Base):
    __tablename__ = "patients"
    __table_args__ = (UniqueConstraint("hospital_id", "hospital_number"),)
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    hospital_number: Mapped[str] = mapped_column(String(50))
    full_name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(EncryptedText("patients.phone"))
    phone_index: Mapped[str] = mapped_column(String(64), index=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    language: Mapped[str] = mapped_column(String(10), default="pcm")
    address: Mapped[str | None] = mapped_column(EncryptedText("patients.address"))
    landmark: Mapped[str | None] = mapped_column(EncryptedText("patients.landmark"))
    status: Mapped[str] = mapped_column(String(20), default="active")
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _created()


class Consent(Base):
    __tablename__ = "patient_consents"
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    consent_type: Mapped[str] = mapped_column(String(30))  # automated_calls|sms|call_recording|data_processing
    granted: Mapped[bool] = mapped_column(Boolean)
    method: Mapped[str] = mapped_column(String(20), default="verbal")  # verbal|written|portal
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    recorded_at: Mapped[datetime] = _created()


class EmergencyContact(Base):
    __tablename__ = "emergency_contacts"
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    relationship: Mapped[str] = mapped_column(String(40), default="")
    phone: Mapped[str] = mapped_column(EncryptedText("emergency_contacts.phone"))
    language: Mapped[str] = mapped_column(String(10), default="pcm")


class Pregnancy(Base):
    __tablename__ = "pregnancies"
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    lmp: Mapped[date] = mapped_column(Date)
    edd: Mapped[date] = mapped_column(Date)
    gravida: Mapped[int | None] = mapped_column(Integer)
    parity: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active|delivered|closed
    delivery_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _created()


class Appointment(Base):
    __tablename__ = "appointments"
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    pregnancy_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("pregnancies.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10), default="anc")  # anc|pnc
    contact_number: Mapped[int | None] = mapped_column(Integer)
    gestational_week: Mapped[int | None] = mapped_column(Integer)
    scheduled_for: Mapped[date] = mapped_column(Date)
    scheduled_time: Mapped[time | None] = mapped_column(Time)  # None until staff set one
    status: Mapped[str] = mapped_column(String(20), default="scheduled")  # scheduled|attended|missed|cancelled
    created_at: Mapped[datetime] = _created()


class FollowUp(Base):
    __tablename__ = "follow_ups"
    __table_args__ = (Index("ix_follow_ups_due", "status", "scheduled_at"),)
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="CASCADE"), index=True)
    call_type: Mapped[str] = mapped_column(String(20), default="checkin")  # checkin|family_alert
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="scheduled")
    # scheduled|dispatching|in_progress|completed|no_answer|failed|cancelled|blocked
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    reason: Mapped[str] = mapped_column(String(300), default="")
    last_error: Mapped[str] = mapped_column(String(300), default="")
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(  # the clinic visit this call reminds about
        UUID(as_uuid=True), ForeignKey("appointments.id", ondelete="SET NULL"), index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = _created()


class Call(Base):
    __tablename__ = "calls"
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    patient_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="SET NULL"), index=True)
    follow_up_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("follow_ups.id", ondelete="SET NULL"))
    direction: Mapped[str] = mapped_column(String(10))  # outbound|inbound
    call_type: Mapped[str] = mapped_column(String(20))  # checkin|family_alert|emergency
    status: Mapped[str] = mapped_column(String(20), default="queued")
    # queued|ringing|in_progress|completed|no_answer|failed
    provider: Mapped[str] = mapped_column(String(20), default="simulated")
    caller_phone: Mapped[str | None] = mapped_column(EncryptedText("calls.caller_phone"))
    language: Mapped[str] = mapped_column(String(10), default="pcm")
    summary: Mapped[str | None] = mapped_column(EncryptedText("calls.summary"))
    transcript: Mapped[str | None] = mapped_column(EncryptedText("calls.transcript"))  # JSON list
    location: Mapped[str | None] = mapped_column(EncryptedText("calls.location"))
    location_matched: Mapped[bool | None] = mapped_column(Boolean)
    outcome: Mapped[str] = mapped_column(String(30), default="")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class SymptomObservation(Base):
    __tablename__ = "symptom_observations"
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    present: Mapped[bool] = mapped_column(Boolean)
    confidence: Mapped[float] = mapped_column(Float)
    patient_words: Mapped[str | None] = mapped_column(EncryptedText("symptom_observations.patient_words"))
    created_at: Mapped[datetime] = _created()


class Assessment(Base):
    """A deterministic rules-engine result, with its explanation and rules version."""

    __tablename__ = "clinical_assessments"
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    call_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    patient_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="SET NULL"))
    level: Mapped[str] = mapped_column(String(10))  # green|amber|red
    rules_version: Mapped[str] = mapped_column(String(40))
    matched_rules: Mapped[list] = mapped_column(JSONB, default=list)
    explanation: Mapped[list] = mapped_column(JSONB, default=list)
    clarify: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = _created()


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (Index("ix_alerts_open", "hospital_id", "status"),)
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    patient_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id", ondelete="SET NULL"), index=True)
    source: Mapped[str] = mapped_column(String(20), default="call", server_default="call")  # call|callback_request
    # Always set for alerts from a call; empty when a mother asks for a callback.
    call_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("calls.id", ondelete="CASCADE"))
    assessment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("clinical_assessments.id"))
    request_reason: Mapped[str | None] = mapped_column(EncryptedText("alerts.request_reason"))  # her own words
    severity: Mapped[str] = mapped_column(String(10))  # red|amber
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|acknowledged|resolved
    explanation: Mapped[list] = mapped_column(JSONB, default=list)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_action: Mapped[str] = mapped_column(String(40), default="")
    resolution_note: Mapped[str | None] = mapped_column(EncryptedText("alerts.resolution_note"))
    created_at: Mapped[datetime] = _created()


class AlertNote(Base):
    """Progress notes on an alert. Append-only."""

    __tablename__ = "alert_notes"
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    alert_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("alerts.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(EncryptedText("alert_notes.text"))
    created_at: Mapped[datetime] = _created()


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = _id()
    hospital_id: Mapped[uuid.UUID] = _hospital_fk()
    alert_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("alerts.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(20))  # dashboard|sms|call
    recipient: Mapped[str] = mapped_column(String(200))  # role or name; never a raw phone number
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|sent|failed|simulated
    created_at: Mapped[datetime] = _created()


class AuditLog(Base):
    """Append-only and hash-chained: each row stores the hash of the previous row."""

    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actor_type: Mapped[str] = mapped_column(String(20))  # user|service|system|mother
    actor_id: Mapped[str] = mapped_column(String(64), default="")
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    action: Mapped[str] = mapped_column(String(60))
    entity_type: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str] = mapped_column(String(64), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))

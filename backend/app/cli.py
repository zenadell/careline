"""Admin commands.

    uv run python -m app.cli create-admin --email you@example.org --name "Your Name"
    uv run python -m app.cli seed-demo       # dev only: two fictional facilities, staff, patients
"""

from __future__ import annotations

import argparse
import asyncio
import secrets
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select

from .config import get_settings
from .crypto import hash_password, phone_index
from .db import TenantContext, transaction
from .models import (
    Appointment,
    Consent,
    EmergencyContact,
    FollowUp,
    Hospital,
    Membership,
    Patient,
    Pregnancy,
    User,
)
from .rules import pregnancy as preg
from .services.appointments import LAGOS

DEMO_PASSWORD = "CareLine-Demo-2026!"  # dev seed only; refused in production


async def create_admin(email: str, name: str) -> None:
    pw = secrets.token_urlsafe(14) + "aA1!"
    async with transaction(TenantContext(scope="platform")) as db:
        if (await db.execute(select(User).where(func.lower(User.email) == email.lower()))).first():
            raise SystemExit("A user with that email already exists")
        db.add(User(email=email.lower(), full_name=name, password_hash=hash_password(pw), kind="platform_admin",
                    must_change_password=True))
    print(f"Platform admin created: {email}\nTemporary password (shown once): {pw}\n"
          "Sign in to the admin portal: you will be asked to set up MFA and change the password.")


# Fictional facilities, so that there is a nearest one wherever a demo patient says she is.
PLACES = {"abakpa-phc": (6.483, 7.527), "bodija-hc": (7.421, 3.906), "tudun-wada-maternity": (10.507, 7.429)}
MORE_CLINICS = [
    ("nsukka-demo-hospital", "Nsukka Demo Hospital", "Enugu Road, Nsukka", "Enugu", "Nsukka", (6.857, 7.396), "Uche Ani (Nurse)"),
    ("ikeja-demo-hospital", "Ikeja Demo Hospital", "Allen Avenue, Ikeja", "Lagos", "Ikeja", (6.601, 3.351), None),
    ("lekki-demo-clinic", "Lekki Demo Clinic", "Admiralty Way, Lekki", "Lagos", "Eti-Osa", (6.447, 3.472), None),
    ("wuse-demo-hospital", "Wuse Demo Hospital", "Wuse Zone 3, Abuja", "FCT", "Abuja Municipal", (9.076, 7.470), None),
    ("owerri-demo-hospital", "Owerri Demo Hospital", "Wetheral Road, Owerri", "Imo", "Owerri Municipal", (5.485, 7.035), None),
    ("port-harcourt-demo-hospital", "Port Harcourt Demo Hospital", "Aba Road, Port Harcourt", "Rivers", "Port Harcourt",
     (4.816, 7.050), None),
    ("awka-demo-hospital", "Awka Demo Hospital", "Zik Avenue, Awka", "Anambra", "Awka South", (6.210, 7.070), None),
]


async def seed_more_clinics() -> None:
    async with transaction(TenantContext(scope="platform")) as db:
        have = {h.slug: h for h in (await db.execute(select(Hospital))).scalars()}
        for slug, spot in PLACES.items():
            if slug in have and have[slug].latitude is None:
                have[slug].latitude, have[slug].longitude = spot
        for i, (slug, name, address, state, lga, spot, nurse) in enumerate(MORE_CLINICS):
            if slug in have:
                continue
            h = Hospital(name=name, slug=slug, status="approved", facility_type="general_hospital", address=address, state=state,
                         lga=lga, phone=f"+23480000001{i:02}", email=f"{slug}@example.org", latitude=spot[0], longitude=spot[1],
                         approved_at=datetime.now(timezone.utc))
            db.add(h)
            await db.flush()
            if nurse:
                u = User(email=f"nurse.{lga.lower()}@demo.careline.ng", full_name=nurse, password_hash=hash_password(DEMO_PASSWORD))
                db.add(u)
                await db.flush()
                db.add(Membership(user_id=u.id, hospital_id=h.id, role="nurse"))


async def seed_demo() -> None:
    if get_settings().is_prod:
        raise SystemExit("seed-demo is for development only")
    today = date.today()
    async with transaction(TenantContext(scope="platform")) as db:
        there = (await db.execute(select(Hospital).where(Hospital.slug == "abakpa-phc"))).first()
    if there:
        await seed_more_clinics()
        print("Demo data already present.")
        return
    async with transaction(TenantContext(scope="platform")) as db:
        h1 = Hospital(name="Abakpa Primary Health Centre", slug="abakpa-phc", status="approved",
                      address="Abakpa Nike Road, Enugu", state="Enugu", lga="Enugu East", phone="+2348000000090",
                      email="abakpa-phc@example.org", approved_at=datetime.now(timezone.utc))
        h2 = Hospital(name="Bodija Health Centre", slug="bodija-hc", status="approved", address="Bodija, Ibadan",
                      state="Oyo", lga="Ibadan North", phone="+2348000000091", email="bodija-hc@example.org",
                      approved_at=datetime.now(timezone.utc))
        h3 = Hospital(name="Tudun Wada Maternity (awaiting approval)", slug="tudun-wada-maternity", status="pending",
                      address="Tudun Wada, Kaduna", state="Kaduna", phone="+2348000000092", email="tw@example.org")
        admin = User(email="admin@demo.careline.ng", full_name="Platform Admin", kind="platform_admin",
                     password_hash=hash_password(DEMO_PASSWORD))
        users = {
            "nurse.abakpa@demo.careline.ng": ("Ngozi Eze (Nurse)", h1, "nurse"),
            "admin.abakpa@demo.careline.ng": ("Dr. Obi (Facility admin)", h1, "hospital_admin"),
            "nurse.bodija@demo.careline.ng": ("Bisi Ade (Nurse)", h2, "nurse"),
            "admin.tudunwada@demo.careline.ng": ("Musa Bello (Pending facility)", h3, "hospital_admin"),
        }
        db.add_all([h1, h2, h3, admin])
        await db.flush()
        for email, (name, h, role) in users.items():
            u = User(email=email, full_name=name, password_hash=hash_password(DEMO_PASSWORD))
            db.add(u)
            await db.flush()
            db.add(Membership(user_id=u.id, hospital_id=h.id, role=role))

    patients = [
        (h1.id, "ABK/0001", "Amaka Okafor", "+2348000000001", "pcm", "12 Ugwuaji Street, Abakpa, Enugu",
         "opposite the Mobil filling station, Abakpa", today - timedelta(weeks=29),
         ("Chinedu Okafor", "husband", "+2348000000002")),
        (h1.id, "ABK/0002", "Hauwa Musa", "+2348000000005", "pcm", "Abakpa Market Road, Enugu",
         "near Abakpa central market", today - timedelta(weeks=36), ("Aisha Musa", "sister", "+2348000000006")),
        (h2.id, "BDJ/0001", "Funke Adeyemi", "+2348000000003", "en", "4 Bodija Market Road, Ibadan",
         "behind Bodija market, near Christ Apostolic Church", today - timedelta(weeks=14),
         ("Tunde Adeyemi", "husband", "+2348000000004")),
    ]
    for hid, num, name, phone, lang, addr, landmark, lmp, (cname, rel, cphone) in patients:
        async with transaction(TenantContext(hospital_id=hid, scope="hospital")) as db:
            pt = Patient(hospital_id=hid, hospital_number=num, full_name=name, phone=phone,
                         phone_index=phone_index(phone), language=lang, address=addr, landmark=landmark)
            db.add(pt)
            await db.flush()
            pg = Pregnancy(hospital_id=hid, patient_id=pt.id, lmp=lmp, edd=preg.edd_from_lmp(lmp))
            db.add(pg)
            await db.flush()
            for n, wk, d in preg.anc_schedule(lmp, today):
                visit = Appointment(hospital_id=hid, patient_id=pt.id, pregnancy_id=pg.id, contact_number=n,
                                    gestational_week=wk, scheduled_for=d, scheduled_time=time(9, 0))
                db.add(visit)
                await db.flush()
                if d - timedelta(days=2) > today + timedelta(days=2):
                    db.add(FollowUp(hospital_id=hid, patient_id=pt.id, call_type="checkin", appointment_id=visit.id,
                                    scheduled_at=datetime.combine(d - timedelta(days=2), time(10, 0), LAGOS),
                                    reason="Routine antenatal check-in"))
            for ct in ("data_processing", "automated_calls", "sms"):
                db.add(Consent(hospital_id=hid, patient_id=pt.id, consent_type=ct, granted=True, method="written"))
            db.add(EmergencyContact(hospital_id=hid, patient_id=pt.id, name=cname, relationship=rel, phone=cphone,
                                    phone_index=phone_index(cphone), language=lang))
            db.add(FollowUp(hospital_id=hid, patient_id=pt.id, call_type="checkin",
                            scheduled_at=datetime.now(timezone.utc) + timedelta(days=2), reason="Routine check-in"))
    await seed_more_clinics()
    print("Demo data created (fictional). All demo accounts use the password:", DEMO_PASSWORD)
    print("  Admin portal:    admin@demo.careline.ng (MFA setup on first sign-in)")
    print("  Hospital portal: nurse.abakpa@demo.careline.ng, admin.abakpa@demo.careline.ng (Abakpa PHC)")
    print("                   nurse.bodija@demo.careline.ng (Bodija HC, a different tenant)")
    print("                   nurse.nsukka@demo.careline.ng (Nsukka Demo Hospital, receives patients who are near it)")
    print("  Mother portal:   +2348000000001 (Amaka); her code is shown on the screen, because the number is made up")
    print("  Family screen:   /family with +2348000000002 (Chinedu, her husband)")


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("create-admin")
    a.add_argument("--email", required=True)
    a.add_argument("--name", required=True)
    sub.add_parser("seed-demo")
    args = p.parse_args()
    if args.cmd == "create-admin":
        asyncio.run(create_admin(args.email, args.name))
    else:
        asyncio.run(seed_demo())


if __name__ == "__main__":
    main()

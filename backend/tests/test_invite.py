"""The mother sends the person CareLine rings for her a link. They need no code by SMS, and they see only her."""

from app.config import get_settings
from tests.conftest import by_sms, find_patient, new_patient_body
from tests.test_help import danger, family_call, help_her
from tests.test_sign_up import HUSBAND, H, M, sign_up

F = "/api/v1/family"
HIM = HUSBAND | {"phone": "+2348035559100"}


async def link_of(c):
    r = await c.post(f"{M}/family/invite")
    assert r.status_code == 201, r.text
    return r.json()


async def join(c, token):
    return await c.post(f"{F}/join", {"token": token}, csrf=False)


async def test_he_joins_with_her_link_and_without_any_sms(client):
    she, he = client(), client()
    assert (await sign_up(she, "+2348035559001", "Amina Bello", contact=HIM)).status_code == 201
    assert (await she.get(f"{M}/me")).json()["records"][0]["contact"] == {"first_name": "Obinna", "joined": False}
    link = await link_of(she)
    assert link["name"] == "Obinna" and link["phone"] == HIM["phone"]
    assert not get_settings().twilio_verify_sid  # no SMS sender is connected here at all
    assert (await join(he, link["token"])).status_code == 201
    who = (await he.get(f"{F}/me")).json()
    assert who["name"] == "Obinna Eze" and [x["first_name"] for x in who["for"]] == ["Amina"]
    assert (await he.get(f"{F}/call")).json()["ringing"] is False
    assert (await she.get(f"{M}/me")).json()["records"][0]["contact"]["joined"] is True


async def test_the_link_works_once_and_a_new_one_replaces_it(client, owner_db):
    she, he, other = client(), client(), client()
    await sign_up(she, "+2348035559002", "Bisi Ade", contact=HIM)
    first, second = (await link_of(she))["token"], (await link_of(she))["token"]
    assert (await join(other, first)).status_code == 410  # replaced
    assert (await join(he, second)).status_code == 201
    assert (await join(other, second)).status_code == 410  # used
    assert (await join(other, "x" * 43)).status_code == 410 and (await other.get(f"{F}/me")).status_code == 401
    # A new phone: she sends a new link, and his old one stays signed in.
    assert (await join(other, (await link_of(she))["token"])).status_code == 201
    assert (await he.get(f"{F}/me")).status_code == 200
    late = (await link_of(she))["token"]
    await owner_db.execute("UPDATE emergency_contacts SET invite_until = now() - interval '1 minute' WHERE invite_until IS NOT NULL")
    assert (await join(client(), late)).status_code == 410


async def test_a_link_never_opens_the_case_of_another_mother_with_the_same_number(client, nurse, voice):
    """Anybody can write a stranger's number as their contact. Their link must not show them that stranger's wife."""
    pid, call, number = await danger(nurse, voice, "Real Wife")
    nosy, spy, he = client(), client(), client()
    await sign_up(nosy, "+2348035559003", "Nosy Person", contact=HUSBAND | {"phone": number})
    assert (await join(spy, (await link_of(nosy))["token"])).status_code == 201
    assert [x["first_name"] for x in (await spy.get(f"{F}/me")).json()["for"]] == ["Nosy"]
    await help_her(voice, call, can_go=False)
    assert len(await family_call(nurse, pid)) == 1  # the stranger's phone rings, the spy's page does not
    assert (await spy.get(f"{F}/call")).json() == {"ringing": False, "about": None, "last": None}
    # Whoever proves the number itself with a code sees both.
    assert (await by_sms(he, number, "family")).status_code == 200
    assert {x["first_name"] for x in (await he.get(f"{F}/me")).json()["for"]} >= {"Nosy", "Real"}


async def test_his_phone_rings_when_she_is_in_danger(client, nurse, voice):
    """The same as with a code: he joined with the link, she says she cannot come, and his page rings."""
    pid, call, number = await danger(nurse, voice, "Rings Him")
    she, he = client(), client()
    phone = (await nurse.get(f"{H}/patients/{pid}")).json()["patient"]["phone"]
    assert (await by_sms(she, phone)).json()["account"] is True
    assert (await join(he, (await link_of(she))["token"])).status_code == 201
    assert (await he.get(f"{F}/call")).json()["ringing"] is False
    await help_her(voice, call, can_go=False)
    assert len(await family_call(nurse, pid)) == 1
    assert (await he.get(f"{F}/call")).json() == {"ringing": True, "about": "Rings"}
    assert (await he.post(f"{F}/call/decline")).status_code == 200


async def test_who_cannot_make_a_link(client, nurse):
    assert (await client().post(f"{M}/family/invite", csrf=False)).status_code in (401, 403)
    body = new_patient_body(phone="+2348035559005", full_name="Alone Mother")
    body.pop("emergency_contact")
    assert (await nurse.post(f"{H}/patients", body)).status_code == 201
    assert await find_patient(nurse, "Alone Mother")
    she = client()
    assert (await by_sms(she, "+2348035559005")).json()["account"] is True
    assert (await she.post(f"{M}/family/invite")).status_code == 409

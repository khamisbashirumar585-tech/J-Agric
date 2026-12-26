"""Farm records, market prices, weather, outbreak early warning, visits/feedback and input requests."""
import json
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api import weather
from app.core.ai import AIProvider
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.security import create_access_token
from app.main import app
from app.models import Base
from app.models.entities import (
    Complaint, ComplaintStatus, ExtensionOfficer, FarmerProfile, LocalGovernmentArea, Notification, User, UserRole, Ward,
)

Base.metadata.create_all(bind=engine)
client = TestClient(app)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


def uniq() -> str:
    return uuid.uuid4().hex[:8]


def head(user_id, role) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id, role)}"}


class World:
    """One LGA with a ward, an LGA admin, an officer, plus a state admin; farmers are added on demand."""

    def __init__(self, with_state_admin: bool = True) -> None:
        db = SessionLocal()
        self.lga = LocalGovernmentArea(id=uuid.uuid4(), name=f"F2 LGA {uniq()}", code=f"F2-{uniq()}", is_active=True)
        self.ward = Ward(id=uuid.uuid4(), lga=self.lga, name=f"F2 Ward {uniq()}")
        self.admin = self._user(UserRole.LGA_ADMIN, managed_lga_id=self.lga.id)
        self.officer_user = self._user(UserRole.EXTENSION_OFFICER)
        self.state = self._user(UserRole.STATE_ADMIN) if with_state_admin else None
        db.add_all([self.lga, self.ward])
        db.flush()
        db.add_all([self.admin, self.officer_user] + ([self.state] if self.state else []))
        db.flush()
        self.officer = ExtensionOfficer(id=uuid.uuid4(), user_id=self.officer_user.id, employee_number=f"EX-{uniq()}", lga_id=self.lga.id)
        db.add(self.officer)
        db.commit()
        db.close()
        self.admin_h = head(self.admin.id, "lga_admin")
        self.officer_h = head(self.officer_user.id, "extension_officer")
        self.state_h = head(self.state.id, "state_admin") if self.state else None
        self.lga_id = str(self.lga.id)

    @staticmethod
    def _user(role, **extra) -> User:
        return User(id=uuid.uuid4(), full_name=f"F2 {role.value}", phone=f"+23471{uuid.uuid4().int % 100000000:08d}",
                    password_hash="unused", role=role, **extra)

    def farmer(self, with_profile: bool = True) -> dict:
        db = SessionLocal()
        user = self._user(UserRole.FARMER)
        db.add(user)
        db.flush()
        profile = None
        if with_profile:
            profile = FarmerProfile(id=uuid.uuid4(), user_id=user.id, farmer_number=f"JIGF2-{uniq()}", lga_id=self.lga.id,
                                    ward_id=self.ward.id, community="F2 Community", farming_type="Crop")
            db.add(profile)
        db.commit()
        out = {"id": user.id, "headers": head(user.id, "farmer"), "profile_id": profile.id if profile else None}
        db.close()
        return out

    def complaint(self, farmer: dict, assign: bool = True) -> str:
        created = client.post("/complaints", headers=farmer["headers"], json={
            "title": "Visit test complaint", "category": "Irrigation infrastructure",
            "description": "The irrigation channel has stopped supplying water to farm plots.",
            "lga_id": self.lga_id, "ward_id": str(self.ward.id), "community": "F2 Community"})
        assert created.status_code == 201, created.text
        cid = created.json()["id"]
        if assign:
            r = client.post(f"/officer/complaints/{cid}/assign", headers=self.admin_h, json={"officer_id": str(self.officer.id)})
            assert r.status_code == 200, r.text
        return cid

    def notes(self, user_id, type_: str) -> int:
        db = SessionLocal()
        n = db.query(Notification).filter(Notification.user_id == user_id, Notification.type == type_).count()
        db.close()
        return n


class FakeAI(AIProvider):
    name = "fake"

    def __init__(self, answer: str) -> None:
        self.answer = answer

    def reply(self, message, history, language):
        return self.answer

    def generate(self, system, prompt, image=None, max_tokens=1600):
        return self.answer


# --------------------------------------------------------------------------- farm records

def test_farm_records_and_profit_figures() -> None:
    w = World(False)
    f = w.farmer()
    other = w.farmer()
    made = client.post("/farm/fields", headers=f["headers"], json={"name": "Home plot", "crop_key": "maize", "area_ha": 2, "season": "2026 rainy"})
    assert made.status_code == 201, made.text
    fid = made.json()["id"]
    add = lambda body: client.post(f"/farm/fields/{fid}/entries", headers=f["headers"], json=body)
    assert add({"kind": "expense", "category": "seed", "amount_naira": 30000}).status_code == 201
    assert add({"kind": "expense", "category": "fertilizer", "amount_naira": 70000}).status_code == 201
    assert add({"kind": "harvest", "quantity_kg": 4000}).status_code == 201
    assert add({"kind": "sale", "quantity_kg": 1000, "amount_naira": 600000}).status_code == 201
    detail = client.get(f"/farm/fields/{fid}", headers=f["headers"]).json()
    assert detail["spent_naira"] == 100000 and detail["income_naira"] == 600000 and detail["profit_naira"] == 500000
    assert detail["yield_kg_per_ha"] == 2000 and detail["cost_per_kg"] == 25.0 and detail["unsold_kg"] == 3000
    assert detail["average_price_per_kg"] == 600.0 and detail["expenses_by_category"] == {"seed": 30000, "fertilizer": 70000}
    total = client.get("/farm/summary", headers=f["headers"]).json()
    assert total["profit_naira"] == 500000 and total["fields"] == 1 and total["best_field"] == "Home plot"

    # incomplete or invalid entries are refused
    assert add({"kind": "sale", "quantity_kg": 10}).status_code == 422
    assert add({"kind": "expense", "amount_naira": 0}).status_code == 422
    assert add({"kind": "expense", "category": "bribes", "amount_naira": 5}).status_code == 422
    assert client.post("/farm/fields", headers=f["headers"], json={"name": "X plot", "crop_key": "nope", "area_ha": 1, "season": "2026"}).status_code == 422

    # records are private to the owner
    assert client.get(f"/farm/fields/{fid}", headers=other["headers"]).status_code == 404
    assert client.post(f"/farm/fields/{fid}/entries", headers=other["headers"], json={"kind": "harvest", "quantity_kg": 5}).status_code == 404
    assert client.get("/farm/fields", headers=other["headers"]).json() == []
    entry_id = detail["entries"][0]["id"]
    assert client.delete(f"/farm/entries/{entry_id}", headers=other["headers"]).status_code == 404
    assert client.delete(f"/farm/entries/{entry_id}", headers=f["headers"]).status_code == 204

    advice = client.post(f"/farm/fields/{fid}/advice", headers=f["headers"])
    assert advice.status_code == 200 and advice.json()["demo_mode"] is True and advice.json()["tips"]
    assert client.delete(f"/farm/fields/{fid}", headers=f["headers"]).status_code == 204
    assert client.get("/farm/fields", headers=f["headers"]).json() == []
    assert client.get("/farm/fields").status_code == 401


def test_farm_advice_uses_real_ai_answer(monkeypatch) -> None:
    w = World(False)
    f = w.farmer()
    fid = client.post("/farm/fields", headers=f["headers"], json={"name": "AI plot", "crop_key": "millet", "area_ha": 1, "season": "2026 rainy"}).json()["id"]
    monkeypatch.setattr("app.api.farm.get_ai_provider", lambda: FakeAI(json.dumps({"summary": "Fine.", "tips": ["Tip one", "Tip two"]})))
    body = client.post(f"/farm/fields/{fid}/advice", headers=f["headers"]).json()
    assert body["demo_mode"] is False and body["tips"] == ["Tip one", "Tip two"]


# --------------------------------------------------------------------------- markets

def test_market_prices_validation_and_median() -> None:
    w = World(False)
    crop = "sorghum"
    farmers = [w.farmer() for _ in range(3)]
    post = lambda f, price, **extra: client.post("/markets/prices", headers=f["headers"], json={
        "market_name": "Test Market", "crop_key": crop, "price": price, **extra})
    assert post(farmers[0], 500).status_code == 201
    assert post(farmers[1], 60000, unit="bag_100kg").status_code == 201  # = 600 per kg
    assert post(farmers[2], 700).status_code == 201
    assert post(farmers[0], 520).status_code == 409                          # same crop, market and day
    assert post(farmers[1], 1, unit="kg").status_code == 422                 # implausibly low
    assert post(farmers[1], 9_000_000, unit="kg").status_code == 422
    assert post(farmers[1], 500, reported_on=str(date.today() - timedelta(days=30))).status_code == 422
    assert client.post("/markets/prices", headers=farmers[1]["headers"], json={"market_name": "M", "crop_key": "zzz", "price": 5}).status_code == 422
    rows = client.get(f"/markets/prices?crop_key={crop}&lga_id={w.lga_id}", headers=farmers[0]["headers"]).json()["prices"]
    assert len(rows) == 1
    row = rows[0]
    assert row["median_price_per_kg"] == 600.0 and row["reports"] == 3 and row["low"] == 500.0 and row["high"] == 700.0
    assert "user" not in json.dumps(rows).lower() and "reporter" not in json.dumps(rows).lower()
    nolga = w.farmer(with_profile=False)
    assert client.post("/markets/prices", headers=nolga["headers"], json={"market_name": "M", "crop_key": crop, "price": 500}).status_code == 422


# --------------------------------------------------------------------------- weather

SAMPLE = {"daily": {
    "time": ["2026-07-01", "2026-07-02", "2026-07-03", "2026-07-04", "2026-07-05", "2026-07-06", "2026-07-07"],
    "temperature_2m_max": [39, 38, 33, 32, 31, 30, 34], "temperature_2m_min": [26, 25, 24, 24, 23, 23, 24],
    "precipitation_sum": [0, 0, 35, 8, 0, 0, 0], "precipitation_probability_max": [5, 10, 90, 80, 20, 10, 5],
    "wind_speed_10m_max": [12, 40, 15, 14, 10, 9, 11]}}


def test_weather_advice_rules() -> None:
    days = weather.build_days(SAMPLE)
    text = " ".join(a["text"] for a in weather.advice_for(days, date(2026, 7, 1)))
    assert len(days) == 7 and days[2]["rain_mm"] == 35
    assert "Heavy rain" in text and "Very hot" in text and "Strong wind" in text and "fertiliser" in text
    dry = weather.build_days({"daily": {**SAMPLE["daily"], "precipitation_sum": [0] * 7, "precipitation_probability_max": [0] * 7, "temperature_2m_max": [30] * 7, "wind_speed_10m_max": [5] * 7}})
    assert "No rain is forecast" in weather.advice_for(dry, date(2026, 11, 1))[0]["text"]


def test_weather_endpoint_caches_and_handles_outage(monkeypatch) -> None:
    w = World(False)
    f = w.farmer()
    weather._cache.clear()
    calls = {"n": 0}

    def fake_forecast(lat, lon):
        calls["n"] += 1
        return SAMPLE

    monkeypatch.setattr(weather, "locate", lambda name: (12.0, 9.0, True))
    monkeypatch.setattr(weather, "fetch_forecast", fake_forecast)
    first = client.get("/weather/forecast", headers=f["headers"])
    assert first.status_code == 200 and first.json()["lga_name"] == w.lga.name and len(first.json()["days"]) == 7
    client.get("/weather/forecast", headers=f["headers"])
    assert calls["n"] == 1  # second call came from the cache
    plan = client.post("/weather/plan?crop=maize", headers=f["headers"])
    assert plan.status_code == 200 and plan.json()["demo_mode"] is True and plan.json()["this_week"]

    weather._cache.clear()

    def boom(lat, lon):
        raise OSError("network down")

    monkeypatch.setattr(weather, "fetch_forecast", boom)
    assert client.get("/weather/forecast", headers=f["headers"]).status_code == 503
    nolga = w.farmer(with_profile=False)
    assert client.get("/weather/forecast", headers=nolga["headers"]).status_code == 422
    weather._cache.clear()


# --------------------------------------------------------------------------- outbreaks

def report(f, cause="Fall armyworm", crop="maize"):
    return client.post("/outbreaks/report", headers=f["headers"], json={"crop_text": crop, "cause_name": cause})


def test_outbreak_alert_needs_distinct_farmers_and_notifies_once() -> None:
    w = World()
    a, b, c, d = (w.farmer() for _ in range(4))
    assert report(a).json()["alert_raised"] is False
    assert report(a).status_code == 409                     # same farmer, same day
    assert report(b, "Fall armyworm (caterpillars in the funnel)").json()["alert_raised"] is False
    listing = client.get("/outbreaks", headers=w.admin_h).json()
    assert [x for x in listing["alerts"] if x["lga_id"] == w.lga_id] == []
    third = report(c, "fall ARMYWORM")
    assert third.json()["alert_raised"] is True
    alerts = [x for x in client.get("/outbreaks", headers=w.admin_h).json()["alerts"]]
    assert len(alerts) == 1 and alerts[0]["farmers"] == 3 and alerts[0]["lga_name"] == w.lga.name
    assert w.notes(w.admin.id, "outbreak_alert") == 1 and w.notes(w.state.id, "outbreak_alert") >= 1
    before_state = w.notes(w.state.id, "outbreak_alert")
    report(d)                                               # a 4th farmer updates the same alert, no second notification
    again = client.get("/outbreaks", headers=w.admin_h).json()["alerts"]
    assert len(again) == 1 and again[0]["farmers"] == 4
    assert w.notes(w.admin.id, "outbreak_alert") == 1 and w.notes(w.state.id, "outbreak_alert") == before_state

    near = client.get("/outbreaks/nearby", headers=a["headers"]).json()["alerts"]
    assert len(near) == 1 and "farmers" not in near[0]


def test_outbreak_scoping_resolve_and_reopen() -> None:
    w1, w2 = World(), World()
    for f in [w1.farmer() for _ in range(3)]:
        report(f, "Striga (witchweed)", "sorghum")
    alert = client.get("/outbreaks", headers=w1.admin_h).json()["alerts"][0]
    assert client.get("/outbreaks", headers=w2.admin_h).json()["alerts"] == []           # other LGA sees nothing
    assert client.post(f"/outbreaks/{alert['id']}/status", headers=w2.admin_h, json={"status": "resolved"}).status_code == 403
    assert client.get("/outbreaks", headers=w1.officer_h).status_code == 200              # officers may read their LGA
    assert client.get("/outbreaks", headers=w1.farmer()["headers"]).status_code == 403
    assert any(x["id"] == alert["id"] for x in client.get("/outbreaks", headers=w1.state_h).json()["alerts"])
    done = client.post(f"/outbreaks/{alert['id']}/status", headers=w1.admin_h, json={"status": "resolved", "note": "Sprayed by team"})
    assert done.status_code == 200 and done.json()["status"] == "resolved"
    assert client.get("/outbreaks", headers=w1.admin_h).json()["alerts"] == []
    # one new report after resolving is below the threshold, so it stays resolved
    report(w1.farmer(), "Striga (witchweed)", "sorghum")
    assert client.get("/outbreaks?status_filter=resolved", headers=w1.admin_h).json()["alerts"][0]["status"] == "resolved"
    # three new farmers after resolving reopen it
    report(w1.farmer(), "Striga", "sorghum")
    report(w1.farmer(), "Striga", "sorghum")
    assert client.get("/outbreaks", headers=w1.admin_h).json()["alerts"][0]["status"] == "open"


def test_outbreak_threshold_setting_and_unprofiled_farmer(monkeypatch) -> None:
    monkeypatch.setattr(settings, "outbreak_min_farmers", 2)
    w = World()
    assert report(w.farmer(with_profile=False)).status_code == 422
    report(w.farmer(), "Downy mildew")
    assert report(w.farmer(), "Downy mildew").json()["alert_raised"] is True


def test_crop_doctor_feeds_outbreaks_only_for_real_ai(monkeypatch) -> None:
    w = World()
    farmers = [w.farmer() for _ in range(3)]
    ask = lambda f: client.post("/ai/crop-doctor", headers=f["headers"], data={"crop": "maize", "symptoms": "ragged holes in the young leaves with droppings"})
    for f in farmers:                                         # demo answers never count
        assert ask(f).json()["demo_mode"] is True
    assert client.get("/outbreaks", headers=w.admin_h).json()["alerts"] == []
    answer = json.dumps({"summary": "Looks like armyworm.", "possible_causes": [{"name": "Fall armyworm", "likelihood": "high", "why": "x", "what_to_check": "y"}],
                         "immediate_actions": [], "prevention": [], "avoid": [], "see_officer_if": []})
    monkeypatch.setattr("app.api.ai_tools.get_ai_provider", lambda: FakeAI(answer))
    for f in farmers:
        assert ask(f).json()["demo_mode"] is False
    alerts = client.get("/outbreaks", headers=w.admin_h).json()["alerts"]
    assert len(alerts) == 1 and alerts[0]["cause_name"] == "Fall armyworm" and alerts[0]["farmers"] == 3


# --------------------------------------------------------------------------- visits and feedback

def test_visits_feedback_and_officer_performance() -> None:
    w = World()
    f = w.farmer()
    cid = w.complaint(f)
    when = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    body = {"complaint_id": cid, "scheduled_for": when, "purpose": "Inspect the irrigation channel"}

    assert client.post("/visits", headers=f["headers"], json=body).status_code == 403           # farmers cannot schedule
    stranger = World()
    assert client.post("/visits", headers=stranger.admin_h, json=body).status_code == 403       # another LGA's admin
    assert client.post("/visits", headers=w.admin_h, json={**body, "scheduled_for": "2020-01-01T10:00:00+00:00"}).status_code == 422
    unassigned = w.complaint(w.farmer(), assign=False)
    assert client.post("/visits", headers=w.admin_h, json={**body, "complaint_id": unassigned}).status_code == 409

    made = client.post("/visits", headers=w.officer_h, json=body)                                # the assigned officer may
    assert made.status_code == 201, made.text
    vid = made.json()["id"]
    assert w.notes(f["id"], "visit_scheduled") == 1
    mine = client.get("/visits/mine", headers=f["headers"]).json()
    assert len(mine) == 1 and mine[0]["status"] == "scheduled" and mine[0]["officer_name"]
    assert len(client.get("/visits/assigned", headers=w.officer_h).json()) == 1
    assert len(client.get(f"/visits/complaint/{cid}", headers=f["headers"]).json()) == 1
    assert client.get(f"/visits/complaint/{cid}", headers=w.farmer()["headers"]).status_code == 403
    assert client.get("/visits", headers=stranger.admin_h).json() == []
    assert len(client.get("/visits", headers=w.admin_h).json()) == 1

    assert client.patch(f"/visits/{vid}", headers=stranger.admin_h, json={"status": "completed", "outcome": "x"}).status_code == 404
    assert client.patch(f"/visits/{vid}", headers=w.officer_h, json={"status": "completed"}).status_code == 422
    done = client.patch(f"/visits/{vid}", headers=w.officer_h, json={"status": "completed", "outcome": "Channel blocked with silt; cleared."})
    assert done.status_code == 200 and done.json()["status"] == "completed" and w.notes(f["id"], "visit_update") == 1
    assert client.patch(f"/visits/{vid}", headers=w.officer_h, json={"status": "cancelled"}).status_code == 409

    # feedback only after resolution, by the owner, once
    rate = {"complaint_id": cid, "rating": 5, "comment": "Very helpful"}
    assert client.post("/feedback", headers=f["headers"], json=rate).status_code == 409
    db = SessionLocal()
    db.get(Complaint, uuid.UUID(cid)).status = ComplaintStatus.RESOLVED
    db.commit()
    db.close()
    assert client.post("/feedback", headers=w.farmer()["headers"], json=rate).status_code == 404
    assert client.post("/feedback", headers=f["headers"], json={**rate, "rating": 6}).status_code == 422
    assert client.post("/feedback", headers=f["headers"], json=rate).status_code == 201
    assert client.post("/feedback", headers=f["headers"], json=rate).status_code == 409
    assert client.get(f"/feedback/complaint/{cid}", headers=f["headers"]).json() == {"given": True, "rating": 5, "comment": "Very helpful"}
    assert client.get(f"/feedback/complaint/{cid}", headers=w.officer_h).json()["comment"] is None

    perf = client.get("/feedback/officers", headers=w.admin_h).json()["officers"]
    assert len(perf) == 1 and perf[0]["average_rating"] == 5.0 and perf[0]["ratings"] == 1
    assert perf[0]["visits_completed"] == 1 and perf[0]["open_cases"] == 0
    assert client.get("/feedback/officers", headers=w.officer_h).status_code == 403
    assert client.get("/feedback/officers", headers=stranger.admin_h).json()["officers"][0]["ratings"] == 0


# --------------------------------------------------------------------------- input requests

def test_input_requests_flow_and_scoping() -> None:
    w, other = World(), World()
    f = w.farmer()
    body = {"input_type": "fertilizer", "item": "NPK 15-15-15", "quantity_kg": 50, "season": "2026 rainy", "reason": "Two hectares of maize"}
    made = client.post("/inputs", headers=f["headers"], json=body)
    assert made.status_code == 201 and made.json()["status"] == "pending"
    rid = made.json()["id"]
    assert w.notes(w.admin.id, "input_request") == 1
    assert client.post("/inputs", headers=w.admin_h, json=body).status_code == 403
    assert client.post("/inputs", headers=f["headers"], json={**body, "quantity_kg": 0}).status_code == 422
    assert client.post("/inputs", headers=w.farmer(with_profile=False)["headers"], json=body).status_code == 422
    assert len(client.get("/inputs/mine", headers=f["headers"]).json()) == 1

    pending = client.get("/inputs", headers=w.admin_h).json()
    assert len(pending) == 1 and pending[0]["farmer_name"]
    assert client.get("/inputs", headers=other.admin_h).json() == []                       # another LGA sees nothing
    assert client.get("/inputs", headers=f["headers"]).status_code == 403
    assert client.get("/inputs", headers=w.officer_h).status_code == 403
    assert client.patch(f"/inputs/{rid}", headers=other.admin_h, json={"status": "approved"}).status_code == 404
    assert client.patch(f"/inputs/{rid}", headers=w.admin_h, json={"status": "distributed"}).status_code == 409   # must approve first
    assert client.patch(f"/inputs/{rid}", headers=w.admin_h, json={"status": "approved", "note": "Collect Monday"}).status_code == 200
    assert client.get("/inputs/summary", headers=w.admin_h).json()["approved"] == {"requests": 1, "kg": 50}
    assert client.patch(f"/inputs/{rid}", headers=w.admin_h, json={"status": "distributed"}).json()["status"] == "distributed"
    assert client.patch(f"/inputs/{rid}", headers=w.admin_h, json={"status": "rejected", "note": "late"}).status_code == 409
    assert w.notes(f["id"], "input_update") == 2

    second = client.post("/inputs", headers=f["headers"], json=body).json()["id"]
    assert client.patch(f"/inputs/{second}", headers=w.admin_h, json={"status": "rejected"}).status_code == 422   # needs a reason
    assert client.patch(f"/inputs/{second}", headers=w.admin_h, json={"status": "rejected", "note": "Out of stock"}).json()["decision_note"] == "Out of stock"


def test_input_request_open_limit() -> None:
    w = World(False)
    f = w.farmer()
    body = {"input_type": "seed", "item": "Millet seed", "quantity_kg": 5, "season": "2026 rainy"}
    for _ in range(5):
        assert client.post("/inputs", headers=f["headers"], json=body).status_code == 201
    assert client.post("/inputs", headers=f["headers"], json=body).status_code == 429

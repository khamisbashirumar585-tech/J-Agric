"""Weather by the farmer's own position, and the staff field map (privacy-safe points)."""
from fastapi.testclient import TestClient

from app.api import weather
from app.core.database import SessionLocal
from app.main import app
from app.models.entities import FarmerProfile
from tests.test_features2 import SAMPLE, World, report

client = TestClient(app)


def _place(farmer: dict, lat: float, lng: float) -> None:
    db = SessionLocal()
    try:
        profile = db.query(FarmerProfile).filter(FarmerProfile.user_id == farmer["id"]).one()
        profile.latitude, profile.longitude = lat, lng
        db.commit()
    finally:
        db.close()


def test_weather_uses_the_farmers_own_rounded_position(monkeypatch) -> None:
    w = World(False)
    f = w.farmer()
    _place(f, 11.756412, 9.336688)
    weather._cache.clear()
    seen = []
    monkeypatch.setattr(weather, "locate", lambda name: (1.0, 1.0, True))
    monkeypatch.setattr(weather, "fetch_forecast", lambda lat, lon: seen.append((lat, lon)) or SAMPLE)
    mine = client.get("/weather/forecast", headers=f["headers"])
    assert mine.status_code == 200 and mine.json()["based_on"] == "your_location"
    assert seen == [(11.76, 9.34)]                                   # rounded to ~1 km before leaving the server
    other = client.get(f"/weather/forecast?lga_id={w.lga_id}", headers=f["headers"])
    assert other.json()["based_on"] == "lga" and seen[-1] == (1.0, 1.0)  # choosing an area uses that LGA
    staff = client.get(f"/weather/forecast?lga_id={w.lga_id}", headers=w.admin_h)
    assert staff.json()["based_on"] == "lga"
    weather._cache.clear()


def test_weather_without_a_saved_position_uses_the_lga(monkeypatch) -> None:
    w = World(False)
    f = w.farmer()
    weather._cache.clear()
    monkeypatch.setattr(weather, "locate", lambda name: (12.0, 9.0, True))
    monkeypatch.setattr(weather, "fetch_forecast", lambda lat, lon: SAMPLE)
    assert client.get("/weather/forecast", headers=f["headers"]).json()["based_on"] == "lga"
    weather._cache.clear()


def test_field_map_scope_rounding_and_no_identities() -> None:
    w = World()
    other = World(False)
    a, b = w.farmer(), w.farmer()
    far = other.farmer()
    _place(a, 11.756412, 9.336688)
    _place(b, 11.9, 9.5)
    _place(far, 12.3, 8.9)
    assert report(a).status_code == 200
    assert report(far).status_code == 200
    no_place = w.farmer()
    assert report(no_place, "Rust").status_code == 200           # no saved position: still counted, just not mapped

    mine = client.get("/outbreaks/map", headers=w.admin_h)
    assert mine.status_code == 200
    data = mine.json()
    assert [(r["lat"], r["lng"]) for r in data["reports"]] == [(11.76, 9.34)]   # only this LGA, rounded to ~1 km
    assert sum(s["farmers"] for s in data["farmer_squares"]) == 2
    text = mine.text
    for secret in (str(a["id"]), "11.756412", "F2 farmer"):
        assert secret not in text
    assert set(data["reports"][0]) == {"lat", "lng", "cause_name", "crop_text", "lga_name", "reported_at", "in_open_alert"}
    assert set(data["farmer_squares"][0]) == {"lat", "lng", "farmers"}

    officer = client.get("/outbreaks/map", headers=w.officer_h)
    assert officer.status_code == 200 and len(officer.json()["reports"]) == 1
    # an LGA admin cannot widen the view by asking for another LGA
    sneaky = client.get(f"/outbreaks/map?lga_id={other.lga_id}", headers=w.admin_h).json()
    assert [(r["lat"], r["lng"]) for r in sneaky["reports"]] == [(11.76, 9.34)]
    state = client.get(f"/outbreaks/map?lga_id={other.lga_id}", headers=w.state_h).json()
    assert [(r["lat"], r["lng"]) for r in state["reports"]] == [(12.3, 8.9)]


def test_field_map_is_staff_only_and_alerts_flag_reports() -> None:
    w = World()
    farmers = [w.farmer() for _ in range(3)]
    for i, f in enumerate(farmers):
        _place(f, 11.7 + i * 0.01, 9.3)
        report(f, "Fall armyworm")
    assert client.get("/outbreaks/map", headers=farmers[0]["headers"]).status_code == 403
    assert client.get("/outbreaks/map").status_code == 401
    data = client.get("/outbreaks/map", headers=w.admin_h).json()
    assert len(data["reports"]) == 3 and all(r["in_open_alert"] for r in data["reports"])
    assert len(data["open_alerts"]) == 1 and data["open_alerts"][0]["farmers"] == 3

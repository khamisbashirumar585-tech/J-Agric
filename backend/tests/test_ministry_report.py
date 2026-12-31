"""Ministry report: scoped totals, no personal data, CSV that matches the screen."""
import csv
import io
import json

from tests.test_features2 import World, client
from app.core.database import SessionLocal
from app.models.entities import FarmerProfile, InputRequest


def _table(report: dict, key: str) -> dict:
    return next(s for s in report["sections"] if s["key"] == key)


def _row(report: dict, key: str, lga_name: str) -> list:
    return next(r for r in _table(report, key)["rows"] if r[0] == lga_name)


def _setup() -> tuple[World, World]:
    mine, other = World(), World()
    for world, n in ((mine, 3), (other, 2)):
        for _ in range(n):
            f = world.farmer()
            world.complaint(f)
    db = SessionLocal()
    first = db.query(FarmerProfile).filter(FarmerProfile.lga_id == mine.lga.id).first()
    first.gender = "Female"
    first.primary_crops = "Millet, Rice"
    db.add(InputRequest(user_id=first.user_id, lga_id=mine.lga.id, input_type="seed", item="millet seed", quantity_kg=50, season="2027 wet", status="approved"))
    db.commit()
    db.close()
    return mine, other


def test_lga_admin_gets_only_their_own_area() -> None:
    mine, other = _setup()
    r = client.get("/reports/ministry", headers=mine.admin_h)
    assert r.status_code == 200, r.text
    report = r.json()
    assert report["area"] == mine.lga.name
    farmers = _table(report, "farmers")["rows"]
    assert [row[0] for row in farmers] == [mine.lga.name]
    assert farmers[0][1] == 3 and farmers[0][4] == 1 and farmers[0][5] == 1   # farmers, women, officers
    assert _row(report, "complaints_lga", mine.lga.name)[1] == 3
    assert other.lga.name not in json.dumps(report)
    inputs = _table(report, "inputs")["rows"]
    assert inputs[0][0] == "Millet Seed" and inputs[0][5] == 50
    crops = dict(_table(report, "crops")["rows"])
    assert crops["Millet"] == 1 and crops["Rice"] == 1


def test_state_admin_sees_every_area_and_can_pick_one() -> None:
    mine, other = _setup()
    report = client.get("/reports/ministry", headers=mine.state_h).json()
    names = [row[0] for row in _table(report, "farmers")["rows"]]
    assert mine.lga.name in names and other.lga.name in names and report["area"] == "All of Jigawa State"
    one = client.get(f"/reports/ministry?lga_id={other.lga_id}", headers=mine.state_h).json()
    assert [row[0] for row in _table(one, "farmers")["rows"]] == [other.lga.name]
    assert _row(one, "complaints_lga", other.lga.name)[1] == 2
    # an LGA admin cannot widen their view by asking for another area
    sneaky = client.get(f"/reports/ministry?lga_id={other.lga_id}", headers=mine.admin_h).json()
    assert [row[0] for row in _table(sneaky, "farmers")["rows"]] == [mine.lga.name]


def test_period_filter_and_bad_input() -> None:
    mine, _ = _setup()
    future = client.get("/reports/ministry?date_from=2999-01-01", headers=mine.admin_h).json()
    assert _row(future, "complaints_lga", mine.lga.name)[1] == 0
    assert _row(future, "farmers", mine.lga.name)[1] == 3 and _row(future, "farmers", mine.lga.name)[2] == 0   # total stays, "new" is 0
    assert client.get("/reports/ministry?date_from=2027-02-01&date_to=2027-01-01", headers=mine.admin_h).status_code == 422
    assert client.get("/reports/ministry?lga_id=not-a-uuid", headers=mine.state_h).status_code == 422
    assert client.get("/reports/ministry?lga_id=00000000-0000-0000-0000-000000000001", headers=mine.state_h).status_code == 404


def test_only_admins_and_no_personal_data() -> None:
    mine, _ = _setup()
    assert client.get("/reports/ministry").status_code == 401
    assert client.get("/reports/ministry", headers=mine.officer_h).status_code == 403
    assert client.get("/reports/ministry", headers=mine.farmer()["headers"]).status_code == 403
    text = client.get("/reports/ministry", headers=mine.admin_h).text
    assert "Visit test complaint" not in text and "+2347" not in text and "F2 farmer" not in text


def test_csv_matches_the_screen_and_is_safe() -> None:
    mine, _ = _setup()
    r = client.get("/reports/ministry.csv", headers=mine.admin_h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text.lstrip("\ufeff"))))
    assert rows[0][1] == mine.lga.name
    assert ["Registered farmers", "3"] in rows
    assert [mine.lga.name, "3"] == next(row for row in rows if row and row[0] == mine.lga.name)[:2]
    assert not any(cell.startswith(("=", "+", "-", "@")) for row in rows for cell in row[:1] if cell)

"""Weather forecast and plain farming advice for an LGA, using the free Open-Meteo service."""
import json
import logging
import time
import urllib.parse
import urllib.request
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.ai import AGRICULTURAL_SYSTEM_PROMPT, AIUnavailableError, get_ai_provider, parse_json_object
from app.core.ai_quota import use_ai_tool
from app.core.config import settings
from app.core.database import get_db
from app.models.entities import FarmerProfile, LocalGovernmentArea, User, UserRole

logger = logging.getLogger("jagric.weather")
router = APIRouter(prefix="/weather", tags=["Weather"])

DUTSE = (11.7564, 9.3388)  # used if an LGA cannot be found by name
TIMEOUT = 6
_cache: dict[str, tuple[float, dict]] = {}
DISCLAIMER = "Forecasts can be wrong. Confirm important decisions such as planting dates with an extension officer."


def _get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "J-Agric-AI/1.0"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 - fixed https hosts only
        return json.loads(response.read().decode("utf-8"))


def locate(name: str) -> tuple[float, float, bool]:
    """Coordinates of the LGA from Open-Meteo's place search; falls back to Dutse (flag False)."""
    try:
        query = urllib.parse.urlencode({"name": name.replace(" LGA", ""), "count": 10, "country_code": "NG", "language": "en"})
        data = _get_json(f"https://geocoding-api.open-meteo.com/v1/search?{query}")
        for place in data.get("results") or []:
            if "jigawa" in str(place.get("admin1", "")).lower():
                return float(place["latitude"]), float(place["longitude"]), True
    except Exception as error:  # network or parsing trouble must not break the page
        logger.info("geocoding failed for %s: %s", name, error)
    return DUTSE[0], DUTSE[1], False


def fetch_forecast(lat: float, lon: float) -> dict:
    query = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "timezone": "Africa/Lagos", "forecast_days": 7,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max,wind_speed_10m_max",
    })
    return _get_json(f"https://api.open-meteo.com/v1/forecast?{query}")


def build_days(raw: dict) -> list[dict]:
    daily = raw.get("daily") or {}
    times = daily.get("time") or []

    def pick(key: str, i: int):
        values = daily.get(key) or []
        return values[i] if i < len(values) else None

    return [{
        "date": times[i], "temp_max_c": pick("temperature_2m_max", i), "temp_min_c": pick("temperature_2m_min", i),
        "rain_mm": pick("precipitation_sum", i), "rain_chance_pct": pick("precipitation_probability_max", i),
        "wind_kmh": pick("wind_speed_10m_max", i),
    } for i in range(len(times))]


def advice_for(days: list[dict], today: date | None = None) -> list[dict]:
    """Rule-based advice, so it works without AI. Each item: {level, text}."""
    today = today or date.today()
    tips: list[dict] = []
    rainy = [d for d in days if (d["rain_mm"] or 0) >= 5 or (d["rain_chance_pct"] or 0) >= 70]
    heavy = [d for d in days if (d["rain_mm"] or 0) >= 30]
    hot = [d for d in days if (d["temp_max_c"] or 0) >= 38]
    windy = [d for d in days if (d["wind_kmh"] or 0) >= 35]
    dry_spell = len(days) >= 5 and not [d for d in days if (d["rain_mm"] or 0) >= 1]
    first_rain = rainy[0]["date"] if rainy else None
    if heavy:
        tips.append({"level": "warning", "text": f"Heavy rain is forecast around {heavy[0]['date']}. Open drains so water does not stand in the field, and keep harvested grain under cover."})
    if rainy:
        tips.append({"level": "info", "text": f"Rain is likely from {first_rain}. Do not spread fertiliser or spray just before rain because it washes away. Do not dry grain outside on rainy days."})
    if hot:
        tips.append({"level": "warning", "text": f"Very hot days (38 °C or more) are forecast. Water young plants early in the morning or late in the evening, and give animals shade and water."})
    if windy:
        tips.append({"level": "info", "text": "Strong wind is forecast on some days. Do not spray on windy days, and protect seedlings and young trees."})
    if dry_spell:
        tips.append({"level": "info", "text": "No rain is forecast this week. Good for drying and harvesting grain and for field work. Check soil moisture before irrigating, and keep fresh harvest dry and clean."})
    if today.month in (4, 5, 6) and rainy:
        tips.append({"level": "info", "text": "Early rains can be followed by dry spells. Plant only after the rains are well established (several wet days in a row), then check with an extension officer for your area."})
    if not tips:
        tips.append({"level": "ok", "text": "No special weather warnings this week. Check the forecast again in a few days."})
    return tips


def _resolve_lga(db: Session, user: User, lga_id: UUID | None) -> LocalGovernmentArea:
    if lga_id is None:
        if user.managed_lga_id:
            lga_id = user.managed_lga_id
        else:
            profile = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == user.id))
            lga_id = profile.lga_id if profile else None
    lga = db.get(LocalGovernmentArea, lga_id) if lga_id else None
    if lga is None:
        raise HTTPException(status_code=422, detail="Choose an LGA to see its weather.")
    return lga


def _own_position(db: Session, user: User) -> tuple[float, float] | None:
    """A farmer's own saved position, rounded to about 1 km. Only this rounded value is ever sent to the weather service."""
    profile = db.scalar(select(FarmerProfile).where(FarmerProfile.user_id == user.id))
    if profile is None or profile.latitude is None or profile.longitude is None:
        return None
    return round(profile.latitude, 2), round(profile.longitude, 2)


@router.get("/forecast")
def forecast(lga_id: UUID | None = Query(default=None), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    # A farmer who did not pick another area gets the forecast for where their phone is, not the middle of their LGA.
    own = _own_position(db, user) if lga_id is None and user.role == UserRole.FARMER else None
    lga = _resolve_lga(db, user, lga_id)
    key = f"pos:{own[0]},{own[1]}" if own else str(lga.id)
    cached = _cache.get(key)
    if cached and time.time() - cached[0] < settings.weather_cache_minutes * 60:
        return cached[1]
    if own:
        (lat, lon), exact = own, True
    else:
        lat, lon, exact = locate(lga.name)
    try:
        days = build_days(fetch_forecast(lat, lon))
    except Exception as error:
        logger.warning("forecast failed for %s: %s", lga.name, error)
        if cached:  # an older forecast is better than none, and we say so
            return {**cached[1], "stale": True}
        raise HTTPException(status_code=503, detail="The weather service could not be reached. Please try again later.")
    if not days:
        raise HTTPException(status_code=503, detail="The weather service returned no forecast. Please try again later.")
    result = {
        "lga_id": str(lga.id), "lga_name": lga.name, "days": days, "advice": advice_for(days),
        "based_on": "your_location" if own else "lga",
        "location_note": "" if exact else f"Exact location of {lga.name} was not found, so the forecast for Dutse is shown.",
        "source": "Open-Meteo", "stale": False, "disclaimer": DISCLAIMER,
    }
    _cache[key] = (time.time(), result)
    return result


class PlanResponse(BaseModel):
    summary: str
    this_week: list[str]
    demo_mode: bool
    provider: str
    disclaimer: str = DISCLAIMER


@router.post("/plan", response_model=PlanResponse)
def weekly_plan(
    request: Request,
    crop: str = Query(default="", max_length=60),
    lga_id: UUID | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    data = forecast(lga_id, db, user)
    use_ai_tool(db, user, "ai.weather_plan", request, {"crop": crop})
    provider = get_ai_provider()
    system = (
        f"{AGRICULTURAL_SYSTEM_PROMPT}\n\nTurn a 7-day forecast into a short farm work plan for a smallholder. Return ONLY one "
        "JSON object with keys summary (1-2 sentences) and this_week (up to 6 short practical actions). Use only the forecast given. "
        "Never give chemical doses."
    )
    lines = [f"{d['date']}: max {d['temp_max_c']}C, min {d['temp_min_c']}C, rain {d['rain_mm']}mm ({d['rain_chance_pct']}%), wind {d['wind_kmh']}km/h" for d in data["days"]]
    prompt = f"Crop: {crop or 'not stated'}. Place: {data['lga_name']}, Jigawa State, Nigeria.\n" + "\n".join(lines)
    try:
        raw = provider.generate(system, prompt, None, max_tokens=700)
    except AIUnavailableError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error))
    if raw is None:
        db.commit()
        return PlanResponse(
            summary="This is a built-in demo plan made from the forecast rules, not AI advice.",
            this_week=[a["text"] for a in data["advice"]][:6], demo_mode=True, provider="stub",
        )
    try:
        parsed = parse_json_object(raw)
    except AIUnavailableError as error:
        db.commit()
        raise HTTPException(status_code=503, detail=str(error))
    db.commit()
    return PlanResponse(
        summary=str(parsed.get("summary", "")).strip()[:600] or "No summary was returned.",
        this_week=[str(t).strip()[:300] for t in (parsed.get("this_week") or []) if str(t).strip()][:6],
        demo_mode=False, provider=provider.name,
    )

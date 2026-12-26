"""Crop storage knowledge base and the rules that judge temperature/humidity readings.

IMPORTANT: the ranges below are typical post-harvest guidance values for the crop (general
agricultural references), not official Jigawa State figures. The app says so wherever it shows
them, and tells farmers to confirm with an extension officer.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class CropProfile:
    key: str
    name: str
    hausa: str
    category: str  # "grain" | "legume" | "oilseed" | "fresh"
    # Safe air temperature range in degrees C. min is None where cold is not a problem.
    temp_min: float | None
    temp_max: float
    # Safe relative humidity range in %. min is None where dry air is not a problem.
    rh_min: float | None
    rh_max: float
    # Highest safe moisture of the stored product in %, for dry crops. None for fresh produce.
    max_moisture: float | None
    bulk_density: int  # kg per cubic metre of stored product
    risks: list[str] = field(default_factory=list)
    tips: list[str] = field(default_factory=list)

    @property
    def is_fresh(self) -> bool:
        return self.category == "fresh"


_GRAIN_TIPS = [
    "Dry the crop well in the sun on a clean sheet or raised rack before storing; never store damp grain.",
    "Clean the store, remove old grain and sweep out cracks before the new harvest goes in.",
    "Keep sacks off the floor and away from walls; check for insects, mould smell and rodents every week.",
]

CROPS: dict[str, CropProfile] = {
    p.key: p
    for p in [
        CropProfile(
            "maize", "Maize", "Masara", "grain", None, 27, None, 65, 13, 750,
            ["Weevils and the larger grain borer", "Mould and aflatoxin when grain is damp", "Rodents"],
            _GRAIN_TIPS,
        ),
        CropProfile(
            "sorghum", "Sorghum", "Dawa", "grain", None, 27, None, 65, 13, 750,
            ["Weevils and grain moths", "Mould in damp grain", "Birds and rodents in open stores"],
            _GRAIN_TIPS,
        ),
        CropProfile(
            "millet", "Millet", "Gero", "grain", None, 27, None, 65, 12, 750,
            ["Grain moths and weevils", "Mould in damp grain", "Rodents"],
            _GRAIN_TIPS,
        ),
        CropProfile(
            "rice", "Rice (paddy)", "Shinkafa", "grain", None, 27, None, 70, 14, 580,
            ["Rice weevils and moths", "Mould and discolouration when damp", "Rodents"],
            _GRAIN_TIPS,
        ),
        CropProfile(
            "wheat", "Wheat", "Alkama", "grain", None, 25, None, 65, 13, 770,
            ["Weevils and flour beetles", "Mould in damp grain"],
            _GRAIN_TIPS,
        ),
        CropProfile(
            "cowpea", "Cowpea (beans)", "Wake", "legume", None, 27, None, 65, 10, 780,
            ["Cowpea bruchid (the main storage pest)", "Mould when damp"],
            [
                "Dry beans until they snap when bitten, then seal them in airtight (hermetic) bags or containers.",
                "Do not open sealed bags often; opening lets new insects and damp air in.",
            ],
        ),
        CropProfile(
            "groundnut", "Groundnut (in shell)", "Gyaɗa", "oilseed", None, 27, None, 65, 9, 300,
            ["Aflatoxin: a poison from mould that you cannot see or smell", "Weevils and rodents"],
            [
                "Dry pods thoroughly right after harvest and store them in the shell if possible.",
                "Throw away any shrivelled, mouldy or discoloured nuts; never feed them to people or animals.",
            ],
        ),
        CropProfile(
            "sesame", "Sesame", "Ridi", "oilseed", None, 27, None, 60, 7, 640,
            ["Rancidity and mould if not fully dry", "Insects in damp stores"],
            _GRAIN_TIPS,
        ),
        CropProfile(
            "onion", "Onion (cured bulbs)", "Albasa", "fresh", None, 30, 60, 70, None, 550,
            ["Rotting from damp and poor airflow", "Sprouting in warm, humid air"],
            [
                "Cure bulbs in a shaded, airy place until the necks are dry before storing.",
                "Store in thin layers on slatted racks with plenty of air movement; remove soft or sprouting bulbs often.",
            ],
        ),
        CropProfile(
            "tomato", "Tomato", "Tumatir", "fresh", 12, 20, 85, 95, None, 550,
            ["Quick softening and rotting in heat", "Wilting and shrivelling in very dry air", "Chilling damage below about 10 °C"],
            [
                "Harvest firm tomatoes in the cool of the morning and handle them gently; bruised fruit rots first.",
                "Keep them shaded and cool; an evaporative (wet-sand) cooler works best in the dry season.",
            ],
        ),
        CropProfile(
            "potato", "Irish potato", "Dankalin turawa", "fresh", 8, 18, 85, 95, None, 650,
            ["Greening and sprouting in light and warmth", "Rot in wet storage"],
            ["Store in the dark; light turns potatoes green and bitter (do not eat green ones)."],
        ),
        CropProfile(
            "sweet_potato", "Sweet potato (cured)", "Dankalin hausa", "fresh", 13, 20, 80, 90, None, 600,
            ["Rot after bruising", "Chilling damage in cold air"],
            ["Handle gently and cure the roots for several days before storing."],
        ),
    ]
}


def crop_or_none(key: str) -> CropProfile | None:
    return CROPS.get(key)


def profile_dict(crop: CropProfile) -> dict:
    return {
        "key": crop.key,
        "name": crop.name,
        "hausa": crop.hausa,
        "category": crop.category,
        "temp_min": crop.temp_min,
        "temp_max": crop.temp_max,
        "rh_min": crop.rh_min,
        "rh_max": crop.rh_max,
        "max_moisture": crop.max_moisture,
        "risks": crop.risks,
        "tips": crop.tips,
    }


STATUS_ORDER = {"unknown": 0, "ok": 1, "warning": 2, "danger": 3}


def evaluate_reading(
    crop: CropProfile,
    temperature_c: float | None,
    humidity_pct: float | None,
    grain_moisture_pct: float | None,
) -> tuple[str, list[str]]:
    """Judge one reading against the crop's safe ranges. Returns (status, messages)."""
    status = "ok"
    messages: list[str] = []

    def raise_to(level: str) -> None:
        nonlocal status
        if STATUS_ORDER[level] > STATUS_ORDER[status]:
            status = level

    if humidity_pct is not None:
        if humidity_pct > crop.rh_max:
            over = humidity_pct - crop.rh_max
            raise_to("danger" if over > 5 else "warning")
            messages.append(
                f"Humidity {humidity_pct:.0f}% is above the safe limit of {crop.rh_max:.0f}% for {crop.name.lower()}. "
                "Damp air causes mould and spoilage: improve ventilation or seal the store against moist air."
            )
        elif crop.rh_min is not None and humidity_pct < crop.rh_min:
            under = crop.rh_min - humidity_pct
            raise_to("danger" if under > 10 else "warning")
            messages.append(
                f"Humidity {humidity_pct:.0f}% is below {crop.rh_min:.0f}%, so {crop.name.lower()} will dry out and lose weight. "
                "Raise humidity (for example with a damp sand layer or wet cloth) and keep produce covered."
            )

    if temperature_c is not None:
        if temperature_c > crop.temp_max:
            over = temperature_c - crop.temp_max
            raise_to("danger" if over > 5 else "warning")
            messages.append(
                f"Temperature {temperature_c:.1f} °C is above the safe limit of {crop.temp_max:.0f} °C. "
                "Heat speeds up insects, mould and spoilage: shade the store, ventilate at night, and keep it out of direct sun."
            )
        elif crop.temp_min is not None and temperature_c < crop.temp_min:
            raise_to("warning")
            messages.append(
                f"Temperature {temperature_c:.1f} °C is below {crop.temp_min:.0f} °C, which can damage {crop.name.lower()} (chilling injury)."
            )

    if grain_moisture_pct is not None and crop.max_moisture is not None:
        if grain_moisture_pct > crop.max_moisture:
            over = grain_moisture_pct - crop.max_moisture
            raise_to("danger" if over > 1 else "warning")
            messages.append(
                f"Crop moisture {grain_moisture_pct:.1f}% is above the safe level of {crop.max_moisture:.0f}%. "
                "Re-dry the crop in the sun before it goes mouldy."
            )

    if not messages:
        messages.append("Conditions are within the safe range for this crop.")
    return status, messages

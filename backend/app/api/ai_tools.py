"""AI tools: Crop Doctor (diagnose a crop problem) and Storage Designer (plan a store)."""
import json
import logging
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.complaints import detect_content_type
from app.api.dependencies import get_current_user
from app.api.outbreaks import record_case
from app.core.ai import AGRICULTURAL_SYSTEM_PROMPT, AIUnavailableError, get_ai_provider, parse_json_object
from app.core.ai_quota import use_ai_tool
from app.core.config import settings
from app.core.crops import CROPS, profile_dict
from app.core.database import get_db
from app.core.storage_design import build_design
from app.models.entities import User

logger = logging.getLogger("jagric.ai.tools")
router = APIRouter(prefix="/ai", tags=["AI tools"])

DISCLAIMER = (
    "This is general guidance from an AI tool, not an official diagnosis or government advice. "
    "Confirm with an agricultural extension officer before spending money or using any chemical."
)
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


def _strings(value, limit: int = 8, size: int = 400) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip()[:size] for item in value if str(item).strip()][:limit]


# --------------------------------------------------------------------------- Crop Doctor

class Cause(BaseModel):
    name: str
    likelihood: Literal["high", "medium", "low"] = "medium"
    why: str = ""
    what_to_check: str = ""


class CropDoctorResponse(BaseModel):
    summary: str
    possible_causes: list[Cause]
    immediate_actions: list[str]
    prevention: list[str]
    avoid: list[str]
    see_officer_if: list[str]
    photo_note: str = ""
    demo_mode: bool
    provider: str
    disclaimer: str = DISCLAIMER


DEMO_RULES = [
    {
        "words": ("armyworm", "ragged", "chewed", "holes in leaves", "frass", "whorl", "sawdust"),
        "name": "Fall armyworm (caterpillars feeding in the leaf funnel)",
        "why": "Ragged holes and sawdust-like droppings in the young leaves of maize, sorghum or millet are typical.",
        "check": "Look inside the funnel of young plants early in the morning for small green-brown caterpillars.",
    },
    {
        "words": ("purple flower", "striga", "witchweed", "parasitic", "weed with flowers"),
        "name": "Striga (witchweed)",
        "why": "A parasitic weed that attaches to cereal roots, causing stunting and yellowing even when water is enough.",
        "check": "Look for small purple or pink flowering weeds close to the stems, and pull a stunted plant to see roots.",
    },
    {
        "words": ("mildew", "white powder", "green ear", "downy"),
        "name": "Downy mildew",
        "why": "Pale streaks, white fuzz under leaves and leafy, deformed heads are signs of this disease in millet and sorghum.",
        "check": "Check underside of leaves in the morning for white growth, and see whether it spreads in wet weather.",
    },
    {
        "words": ("rosette", "stunted groundnut", "groundnut yellow", "mosaic"),
        "name": "Virus disease (such as groundnut rosette)",
        "why": "Stunting with yellow or mottled, curled leaves is typical for virus problems spread by small insects such as aphids.",
        "check": "Look for clusters of tiny insects under the leaves and see whether affected plants are scattered or in patches.",
    },
    {
        "words": ("aphid", "whitefly", "sticky", "curl", "curled", "tiny insects"),
        "name": "Sap-sucking insects (aphids or whiteflies)",
        "why": "Curled, sticky or yellowing leaves with tiny insects on the underside suggest sap-sucking pests, which can also spread viruses.",
        "check": "Turn leaves over and look for clusters of tiny insects, ants or sticky honeydew.",
    },
    {
        "words": ("wilt", "wilting", "collapse", "suddenly dried", "drooping"),
        "name": "Water stress or a root/stem disease (such as bacterial wilt)",
        "why": "Plants that droop even when the soil is moist may have rotting roots or a wilt disease. Drooping in hot afternoons that recovers at night is usually water stress.",
        "check": "Check soil moisture around roots, then cut a wilted stem near the base to see if it is brown inside or oozes slime.",
    },
    {
        "words": ("blast", "diamond", "spots on rice", "brown spot", "leaf spot", "spots", "spot"),
        "name": "Fungal leaf spot or blast",
        "why": "Eye-shaped or brown spots with darker edges are commonly caused by fungi, especially in humid weather and on crowded plants.",
        "check": "See whether spots are spreading upward, on many plants, and worse after rain or heavy dew.",
    },
    {
        "words": ("yellow", "yellowing", "pale", "light green"),
        "name": "Nutrient shortage (often nitrogen) or waterlogging",
        "why": "Even yellowing that starts on older, lower leaves often means low nutrients; yellowing across the whole plant after heavy rain can be waterlogged roots.",
        "check": "Compare healthy and yellow patches for soil type, drainage and fertiliser use, and check if roots are rotten.",
    },
]


def _demo_doctor(crop: str, symptoms: str, has_image: bool) -> CropDoctorResponse:
    text = f"{crop} {symptoms}".lower()
    causes = [
        Cause(name=rule["name"], likelihood="medium", why=rule["why"], what_to_check=rule["check"])
        for rule in DEMO_RULES
        if any(word in text for word in rule["words"])
    ][:3]
    if not causes:
        causes = [Cause(
            name="Cannot tell from the description",
            likelihood="low",
            why="The description is too general for a likely cause.",
            what_to_check="Note which plant parts are affected, how many plants, how fast it spreads, and any insects, spots or droppings.",
        )]
    return CropDoctorResponse(
        summary=(
            "This is a built-in demo answer, not a real AI diagnosis. The descriptions below are general possibilities "
            "based on common signs; connect the AI service for a proper look at your problem and photo."
        ),
        possible_causes=causes,
        immediate_actions=[
            "Walk through the field and note how many plants are affected and where.",
            "Remove and bury or burn badly affected plants and weeds around them so a problem does not spread.",
            "Take clear photos of leaves, stems and roots in daylight and show them to an extension officer.",
        ],
        prevention=[
            "Rotate crops and use clean, healthy seed.",
            "Keep the field free of weeds and crop residues that carry pests and diseases.",
            "Check the field every few days so problems are found early.",
        ],
        avoid=["Do not spray any chemical until the problem is identified. Never mix or use a pesticide without reading the label."],
        see_officer_if=["The problem is spreading quickly.", "More than a few plants are affected.", "You are unsure what the problem is."],
        photo_note="A photo was received but the demo mode cannot look at it." if has_image else "",
        demo_mode=True,
        provider="stub",
    )


@router.post("/crop-doctor", response_model=CropDoctorResponse)
def crop_doctor(
    request: Request,
    crop: str = Form(default="", max_length=100),
    symptoms: str = Form(min_length=10, max_length=2000),
    growth_stage: str = Form(default="", max_length=100),
    language: str = Form(default="en", pattern="^(en|ha)$"),
    image: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    image_data: tuple[bytes, str] | None = None
    if image is not None and image.filename:
        content = image.file.read(settings.max_attachment_bytes + 1)
        if len(content) > settings.max_attachment_bytes:
            raise HTTPException(status_code=413, detail="The photo is too large. Please use a photo under 5 MB.")
        detected = detect_content_type(content)
        if detected not in IMAGE_TYPES:
            raise HTTPException(status_code=422, detail="Please upload a JPEG, PNG or WEBP photo.")
        image_data = (content, detected)

    use_ai_tool(db, current_user, "ai.crop_doctor", request, {"has_image": image_data is not None})

    provider = get_ai_provider()
    system = (
        f"{AGRICULTURAL_SYSTEM_PROMPT}\n\n"
        "You are acting as a crop doctor for a smallholder farmer. Return ONLY one JSON object, with no other text, "
        "with exactly these keys: summary (1-3 plain sentences), possible_causes (up to 4 objects with keys name, "
        "likelihood [high|medium|low], why, what_to_check), immediate_actions (list), prevention (list), avoid (list), "
        "see_officer_if (list), photo_note (say whether the photo helped or was unclear; empty text if no photo). "
        "Put cultural and mechanical measures first. Never give chemical doses or mixing rates. Do not claim certainty "
        "from a photo; say what else to check. If nothing in the description or photo shows a crop problem, say so in summary. "
        f"Write all text values in {'Hausa' if language == 'ha' else 'English'}."
    )
    prompt = (
        f"Crop: {crop or 'not stated'}\nGrowth stage: {growth_stage or 'not stated'}\n"
        f"What the farmer sees: {symptoms}\nLocation: Jigawa State, Nigeria (semi-arid Sahel)."
    )
    try:
        raw = provider.generate(system, prompt, image_data, max_tokens=1500)
    except AIUnavailableError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error))

    if raw is None:
        db.commit()
        return _demo_doctor(crop, symptoms, image_data is not None)

    try:
        data = parse_json_object(raw)
    except AIUnavailableError as error:
        db.commit()
        raise HTTPException(status_code=503, detail=str(error))
    db.commit()  # keep the quota record whatever happens next

    causes: list[Cause] = []
    for item in (data.get("possible_causes") or [])[:4]:
        if not isinstance(item, dict) or not str(item.get("name", "")).strip():
            continue
        likelihood = str(item.get("likelihood", "medium")).lower()
        causes.append(Cause(
            name=str(item["name"])[:200],
            likelihood=likelihood if likelihood in {"high", "medium", "low"} else "medium",
            why=str(item.get("why", ""))[:600],
            what_to_check=str(item.get("what_to_check", ""))[:600],
        ))
    # Real AI answers feed the early-warning counter (demo answers never do). Failure here must not hide the diagnosis.
    top = causes[0] if causes else None
    if top and top.likelihood in {"high", "medium"} and "cannot tell" not in top.name.lower():
        try:
            record_case(db, current_user, crop, top.name, "crop_doctor")
        except Exception:
            logger.exception("could not record crop case")
            db.rollback()
        else:
            db.commit()
    return CropDoctorResponse(
        summary=str(data.get("summary", "")).strip()[:1200] or "The AI could not summarise this problem. Please add more detail.",
        possible_causes=causes,
        immediate_actions=_strings(data.get("immediate_actions")),
        prevention=_strings(data.get("prevention")),
        avoid=_strings(data.get("avoid")),
        see_officer_if=_strings(data.get("see_officer_if")),
        photo_note=str(data.get("photo_note", ""))[:400],
        demo_mode=False,
        provider=provider.name,
    )


# --------------------------------------------------------------------------- Storage Designer

class DesignItem(BaseModel):
    crop_key: str
    quantity_kg: int = Field(ge=50, le=500000)


class StorageDesignRequest(BaseModel):
    items: list[DesignItem] = Field(min_length=1, max_length=4)
    budget: Literal["low", "medium", "high"] = "low"
    power: Literal["none", "solar", "grid"] = "none"
    materials: list[str] = Field(default_factory=list, max_length=12)
    duration_months: int = Field(default=6, ge=1, le=12)
    notes: str = Field(default="", max_length=500)
    language: Literal["en", "ha"] = "en"


class AiTailoring(BaseModel):
    overview: str = ""
    local_adaptation: str = ""
    tips: list[str] = []
    mistakes_to_avoid: list[str] = []


class DesignResult(BaseModel):
    crop: dict
    design: dict
    ai: AiTailoring


class StorageDesignResponse(BaseModel):
    designs: list[DesignResult]
    demo_mode: bool
    provider: str
    note: str = (
        "Sizes are calculated by the app from the crop's bulk density with 20% spare space. They are starting-point "
        "designs: have a local builder or an extension officer check them before you build."
    )
    disclaimer: str = DISCLAIMER


def _demo_tailoring(crop, design: dict, materials: list[str], budget: str) -> AiTailoring:
    available = ", ".join(m.lower() for m in materials) if materials else "locally available materials"
    return AiTailoring(
        overview=(
            f"For {crop.name.lower()} this plan uses a {design['title'].lower()}, chosen for your quantity and a "
            f"{budget} budget. This is a built-in demo summary; connect the AI service for advice tailored to your farm."
        ),
        local_adaptation=f"Try to build with {available}. Keep the store shaded, dry and closed against rats and termites.",
        tips=list(crop.tips)[:4],
        mistakes_to_avoid=[],  # the design's own watch-outs are already listed with it
    )


@router.post("/storage-design", response_model=StorageDesignResponse)
def storage_design(
    payload: StorageDesignRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    built = []
    for item in payload.items:
        crop = CROPS.get(item.crop_key)
        if crop is None:
            raise HTTPException(status_code=422, detail=f"Unknown crop: {item.crop_key}.")
        design = build_design(crop, item.quantity_kg, payload.budget, payload.power, payload.materials).as_dict()
        built.append((crop, item.quantity_kg, design))

    use_ai_tool(db, current_user, "ai.storage_design", request, {"crops": [i.crop_key for i in payload.items]})
    provider = get_ai_provider()
    materials = [m.strip()[:40] for m in payload.materials if m.strip()]

    system = (
        f"{AGRICULTURAL_SYSTEM_PROMPT}\n\n"
        "You are advising a Jigawa farmer on a crop storage plan whose type and sizes were already calculated by the app. "
        "Do not change the type or any dimension. Return ONLY one JSON object: {\"designs\": [ {crop_key, overview, "
        "local_adaptation, tips, mistakes_to_avoid} ]} with one entry per crop given. overview: 2-3 plain sentences on why "
        "this design suits the crop, quantity, budget and power. local_adaptation: how to adapt it using the materials the "
        "farmer has and to local risks (harmattan dust, heat, rainy-season damp, rats, termites, flooding). tips and "
        "mistakes_to_avoid: up to 5 short items each. Never invent prices, suppliers or government schemes. Never give "
        "chemical doses. "
        f"Write in {'Hausa' if payload.language == 'ha' else 'English'}."
    )
    prompt = json.dumps({
        "budget": payload.budget,
        "power": payload.power,
        "materials_available": materials,
        "storage_duration_months": payload.duration_months,
        "farmer_notes": payload.notes,
        "calculated_designs": [
            {"crop_key": crop.key, "crop": crop.name, "quantity_kg": qty, "design": {k: design[k] for k in ("type", "title", "dimensions", "summary")}}
            for crop, qty, design in built
        ],
    })

    try:
        raw = provider.generate(system, prompt, None, max_tokens=2200)
    except AIUnavailableError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error))

    tailored: dict[str, AiTailoring] = {}
    demo = raw is None
    if raw is not None:
        try:
            data = parse_json_object(raw)
        except AIUnavailableError as error:
            db.commit()
            raise HTTPException(status_code=503, detail=str(error))
        for entry in data.get("designs") or []:
            if isinstance(entry, dict) and entry.get("crop_key") in CROPS:
                tailored[entry["crop_key"]] = AiTailoring(
                    overview=str(entry.get("overview", ""))[:900],
                    local_adaptation=str(entry.get("local_adaptation", ""))[:900],
                    tips=_strings(entry.get("tips"), 5),
                    mistakes_to_avoid=_strings(entry.get("mistakes_to_avoid"), 5),
                )
    db.commit()

    results = []
    for crop, _qty, design in built:
        results.append(DesignResult(
            crop=profile_dict(crop),
            design=design,
            ai=tailored.get(crop.key) or _demo_tailoring(crop, design, materials, payload.budget),
        ))
    return StorageDesignResponse(designs=results, demo_mode=demo, provider=provider.name)

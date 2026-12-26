"""Storage design engine.

The app (not the AI) chooses the storage type and calculates sizes from the crop's bulk density,
so the numbers are always consistent and checkable. The AI only adds plain-language tailoring on
top (see app/api/ai_tools.py). These are starting-point designs: a local builder or an extension
officer should confirm them before construction.
"""
import math
from dataclasses import dataclass

from app.core.crops import CropProfile

HEADSPACE = 1.2  # 20% extra volume so product is never packed to the brim

DESIGN_TITLES = {
    "hermetic_bags": "Airtight (hermetic) bags on pallets",
    "metal_silo": "Airtight metal silo",
    "raised_granary": "Raised, roofed granary",
    "ventilated_store": "Ventilated store with pallets",
    "rack_shed": "Ventilated rack shed",
    "evaporative_cooler": "Evaporative (wet-sand) cooling chamber",
    "solar_cold_room": "Cold room (solar or grid powered)",
}


@dataclass
class Design:
    type: str
    title: str
    dimensions: dict[str, float | int | str]
    summary: list[str]
    components: list[str]
    build_steps: list[str]
    sensor_placement: str
    operating_rules: list[str]
    watch_out: list[str]

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def target_text(crop: CropProfile) -> str:
    """One plain sentence stating the safe conditions for the crop."""
    if crop.temp_min is None:
        temperature = f"below {crop.temp_max:.0f} °C"
    else:
        temperature = f"between {crop.temp_min:.0f} and {crop.temp_max:.0f} °C"
    if crop.rh_min is None:
        humidity = f"below {crop.rh_max:.0f}%"
    else:
        humidity = f"between {crop.rh_min:.0f} and {crop.rh_max:.0f}%"
    text = f"Keep {crop.name.lower()} {temperature} and {humidity} humidity"
    if crop.max_moisture is not None:
        text += f", with crop moisture at or below {crop.max_moisture:.0f}%"
    return text + "."


def choose_type(crop: CropProfile, quantity_kg: int, budget: str, power: str) -> str:
    if crop.is_fresh:
        if crop.key == "tomato" or crop.key in {"potato", "sweet_potato"}:
            if quantity_kg > 400 and (power in {"solar", "grid"}) and budget != "low":
                return "solar_cold_room"
            if quantity_kg > 400 and budget == "high":
                return "solar_cold_room"
            return "evaporative_cooler"
        # onion
        if quantity_kg > 5000 and budget == "high" and power in {"solar", "grid"}:
            return "solar_cold_room"
        return "rack_shed"
    # dry grains, legumes and oilseeds
    if budget == "low":
        return "hermetic_bags" if quantity_kg <= 3000 else "raised_granary"
    if budget == "medium":
        return "metal_silo" if quantity_kg <= 6000 else "ventilated_store"
    return "metal_silo" if quantity_kg <= 3000 else "ventilated_store"


def _round(value: float, step: float = 0.1) -> float:
    return round(round(value / step) * step, 2)


def build_design(crop: CropProfile, quantity_kg: int, budget: str, power: str, materials: list[str]) -> Design:
    kind = choose_type(crop, quantity_kg, budget, power)
    volume = quantity_kg / crop.bulk_density * HEADSPACE  # cubic metres, with headspace
    target = target_text(crop)

    if kind == "hermetic_bags":
        bags = math.ceil(quantity_kg / 100)
        layers = 5
        floor = max(1.0, bags / layers * 0.5 * 1.4)
        return Design(
            kind, DESIGN_TITLES[kind],
            {"bags_100kg": bags, "pallets": math.ceil(bags / 20), "floor_area_m2": _round(floor), "stack_height_bags": layers},
            [f"{bags} airtight bags of 100 kg hold {quantity_kg:,} kg of {crop.name.lower()}.", target],
            [
                "Triple-layer airtight (hermetic) storage bags, or one airtight liner bag inside a normal sack",
                "Wooden or plastic pallets, 10–15 cm high",
                "A dry, shaded room with a sound roof, closed walls and a cement or well-sealed floor",
                "Rodent-proof door and no holes in walls",
            ],
            [
                "Dry the crop fully (see the safe moisture level above) before filling.",
                "Fill each bag to about the top, squeeze out the air, twist the neck tight and tie it tightly (a double fold, then tie).",
                "Stack on pallets at most five bags high, with a hand's width gap from the walls.",
                "Label each bag with the date and crop. Do not open a bag until you need it; reseal it tightly every time.",
            ],
            "Put one sensor in the middle of the room at the height of the stack, away from the door and window.",
            [target, "Check bags every two weeks for holes, insect dust or a damp smell.", "Patch small holes at once with strong tape and move the grain if holes are large."],
            ["Mice and rats chew bags: keep the room closed and clean.", "Never put damp grain in a sealed bag. It will mould quickly."],
        )

    if kind == "metal_silo":
        count = max(1, math.ceil(volume / 4.0))
        each = volume / count
        diameter = _round((4 * each / (math.pi * 1.2)) ** (1 / 3))
        height = _round(each / (math.pi * (diameter / 2) ** 2))
        return Design(
            kind, DESIGN_TITLES[kind],
            {"silos": count, "diameter_m": diameter, "height_m": height, "volume_each_m3": _round(each, 0.01), "capacity_each_kg": int(quantity_kg / count)},
            [
                f"{count} airtight metal silo{'s' if count > 1 else ''}, each about {diameter} m wide and {height} m tall, hold {quantity_kg:,} kg of {crop.name.lower()} with 20% spare space.",
                target,
            ],
            [
                "Galvanised steel sheet, rolled into a cylinder with a sealed base and a conical lid",
                "Loading hatch on top and a small unloading door at the bottom, both with rubber seals",
                "Stand of cement blocks or steel legs, about 30–50 cm above the ground",
                "Rust-protective paint on the outside and a shade or roof over the silo",
            ],
            [
                "Pick a flat, dry, shaded place and build the stand from cement blocks; check it is level.",
                "Have the silo made or bought from a trained metal worker; check every seam is sealed and the lid seals fully.",
                "Test it empty: close it and look inside in a dark room for any light coming through holes.",
                "Fill with fully dry crop, leave a small gap at the top, and close and seal the lid. Open only to take out grain.",
            ],
            "Put a sensor in a short pipe or sleeve through the lid, with the tip in the upper third of the grain.",
            [target, "Keep the silo shaded; metal heats quickly in the sun.", "Check seals every month and after storms."],
            ["Do not store damp grain: sealed damp grain still moulds.", "A silo that is not truly airtight loses most of its benefit."],
        )

    if kind == "raised_granary":
        diameter = _round(max(1.5, (4 * volume / (math.pi * 1.0)) ** (1 / 3)))
        height = _round(volume / (math.pi * (diameter / 2) ** 2))
        return Design(
            kind, DESIGN_TITLES[kind],
            {"diameter_m": diameter, "height_m": height, "platform_height_m": 0.6, "volume_m3": _round(volume, 0.01)},
            [
                f"One round granary about {diameter} m wide and {height} m high holds {quantity_kg:,} kg of {crop.name.lower()} with 20% spare space.",
                target,
            ],
            [
                "Platform of stone or cement-block piers about 60 cm high, with flat rat guards (metal discs) on each pier",
                "Plastered mud or cement-block wall with a smooth inside, or a woven wall plastered with mud and cement",
                "A roof that overhangs the wall and sheds rain well (metal sheet or thick thatch on a frame)",
                "A small, tight-fitting door and a raised floor of planks or sealed mud",
            ],
            [
                "Choose high ground where water cannot collect, and build the piers level.",
                "Fit the metal rat guards, then build the floor and walls; smooth the inside so insects cannot hide.",
                "Make the roof overhang the walls by about 40 cm to keep rain off.",
                "Let the plaster dry completely before storing. Place a layer of dry sacks or mats on the floor before the crop.",
                "Store only fully dry crop. Put crop for seed or long storage in airtight bags inside the granary.",
            ],
            "Place a sensor about halfway up the crop, in the centre, on a string you can pull out to read.",
            [target, "Clean and repair before each harvest and re-plaster cracks.", "Check weekly for insects, damp spots and rats."],
            ["Open granaries let in damp air in the rainy season: use airtight bags for crops you keep through the rains."],
        )

    if kind == "ventilated_store":
        bags = math.ceil(quantity_kg / 100)
        floor = _round(max(6.0, quantity_kg / 1200 * 1.6), 0.5)
        side = _round(math.sqrt(floor), 0.5)
        return Design(
            kind, DESIGN_TITLES[kind],
            {"floor_area_m2": floor, "approx_length_m": side, "approx_width_m": _round(floor / side, 0.5), "wall_height_m": 3.0, "bags_100kg": bags},
            [
                f"A store about {side} m × {_round(floor / side, 0.5)} m holds roughly {bags} bags (100 kg) of {crop.name.lower()}, stacked on pallets with walking space.",
                target,
            ],
            [
                "Raised cement floor with a damp-proof layer, and strong walls with a roof that overhangs",
                "Small, screened vents high on opposite walls (covered with fine mesh) to let hot air out",
                "Wooden or plastic pallets so bags never touch the floor",
                "Metal door that closes tightly, with a threshold to keep rats out",
                "Shading from trees or a veranda on the sunny side if possible",
            ],
            [
                "Build on raised ground with a drain around the building so water runs away.",
                "Lay a damp-proof layer under the floor, then a smooth cement floor.",
                "Fit screened vents high on two opposite walls; open them at night and in dry weather and close them when it is humid or rainy.",
                "Stack bags on pallets in blocks no higher than six bags, leaving a metre between the stacks and the walls.",
                "Fumigation or any chemical treatment must be done only by a trained, licensed operator.",
            ],
            "Put one sensor in the middle of the store at mid-stack height and a second near the vent wall.",
            [target, "Open vents at night when it is cooler and drier; close them in the rainy season.", "Inspect stacks weekly for heat, damp and insects."],
            ["A big store needs good record keeping: note dates, lots and any problems for each stack."],
        )

    if kind == "rack_shed":
        trays = quantity_kg / 25  # 25 kg per tray / layer segment
        rack_area = _round(max(2.0, quantity_kg / 60), 0.5)  # roughly 60 kg per square metre of rack
        return Design(
            kind, DESIGN_TITLES[kind],
            {"rack_area_m2": rack_area, "layers": 3, "layer_spacing_m": 0.5, "approx_floor_area_m2": _round(rack_area / 3 * 1.8, 0.5)},
            [
                f"About {rack_area} m² of slatted rack (usually three layers) holds {quantity_kg:,} kg of {crop.name.lower()} in thin layers.",
                target,
            ],
            [
                "Open-sided shed with a good roof and plenty of cross-breezes, out of direct sun and rain",
                "Slatted wooden or bamboo racks with gaps for air, three layers about 50 cm apart",
                "Raised floor or a clean, dry ground surface, with rat guards on the legs",
                "Shade net or reed mats for the sunny side in the hot season",
            ],
            [
                "Build the shed so the wind passes through; open sides on the two long walls work best.",
                "Make the racks from slats 2–3 cm apart; keep each layer of bulbs no more than two or three bulbs deep.",
                "Cure the crop in shade first, then move it to the racks.",
                "Every week, remove soft, sprouting or rotting bulbs so they do not spoil the rest.",
            ],
            "Put a sensor on the middle rack, in the shade, away from the open edge.",
            [target, "Keep the shed shaded and aired; close sides against rain.", "Sort and remove bad bulbs at least weekly."],
            ["Damp is the enemy: never pile onions in deep heaps or leave them in rain."],
        )

    if kind == "evaporative_cooler":
        units = max(1, math.ceil(quantity_kg / 100))
        return Design(
            kind, DESIGN_TITLES[kind],
            {"chambers": units, "inner_length_m": 1.65, "inner_width_m": 1.15, "inner_height_m": 0.67, "sand_gap_cm": 7.5, "capacity_each_kg": 100},
            [
                f"{units} chamber{'s' if units > 1 else ''} (a double brick wall filled with wet sand, about 1.65 m × 1.15 m inside) keep up to {units * 100:,} kg of {crop.name.lower()} cool.",
                target,
                "Works best in the dry season (harmattan), when dry air makes the wet sand cool strongly. It does little in humid rainy-season weather.",
            ],
            [
                "Fired bricks, river sand and cement for a double wall with a 7.5 cm gap between the inner and outer wall",
                "A floor of bricks laid on a base, with a layer of sand and a sloped, waterproof surface",
                "A cover made of bamboo or reed mats on a light frame, kept wet",
                "A thatched or metal roof or shade over the whole chamber",
                "A bucket, a watering can and a clean source of water",
            ],
            [
                "Choose a shaded spot with free wind flow, away from standing water, and level the ground.",
                "Build the inner wall of bricks about 67 cm high, then the outer wall at a 7.5 cm gap all around, leaving the gap open at the top.",
                "Fill the gap with clean sand packed firmly. Pour water on until the sand is soaked.",
                "Water the sand and the cover mat twice a day (morning and evening), more if it is very hot and dry.",
                "Place produce in clean, ventilated crates inside, and cover with the wet mat. Keep a shade roof over everything.",
            ],
            "Hang one sensor inside the chamber at crate height, away from the wet wall, and one outside in the shade for comparison.",
            [target, "Keep the sand wet at all times; check twice a day.", "Remove rotting produce right away."],
            ["Use clean water. Dirty water can spread rot.", "In the rainy season the air is humid, and the cooler works much less well."],
        )

    # solar_cold_room
    floor = _round(max(4.0, volume * 1.8 / 2.2), 0.5)
    return Design(
        kind, DESIGN_TITLES[kind],
        {"internal_volume_m3": _round(volume * 1.8, 0.5), "floor_area_m2": floor, "height_m": 2.2, "power": power},
        [
            f"An insulated room of about {floor} m² floor area (2.2 m high) holds {quantity_kg:,} kg of {crop.name.lower()} in crates with air space between them.",
            target,
            "The cooling unit, solar panels and batteries must be sized and installed by a qualified refrigeration and solar installer.",
        ],
        [
            "Insulated walls, roof and door (insulated panels or double-skinned walls) with a tight door seal",
            "A cooling unit chosen by a refrigeration installer for the room volume and your hot climate",
            "Power: solar panels and batteries, or grid power with a backup" + (" (you said power is " + power + ")" if power else ""),
            "A thermostat and a humidity controller (or a humidifier) so conditions follow the crop's range",
            "Shelves or pallets for ventilated crates",
        ],
        [
            "Ask two or three qualified installers to quote, and give them the target conditions above.",
            "Build the room in the shade, with an anteroom or curtain so warm air does not rush in when the door opens.",
            "Cool the room before loading, and load crops cooled and dry.",
            "Leave air gaps between crates and around the cooling unit.",
        ],
        "Fit a sensor in the centre of the room at crate height, plus one near the door.",
        [target, "Load in the cool morning; open the door as little as possible.", "Have a plan for power cuts (backup power or shade and wet cloth)."],
        ["Running cost and repairs matter as much as the build cost: ask for maintenance and parts support before buying."],
    )

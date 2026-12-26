export type CropInfo = {
  key: string;
  name: string;
  hausa: string;
  category: string;
  temp_min: number | null;
  temp_max: number;
  rh_min: number | null;
  rh_max: number;
  max_moisture: number | null;
  risks: string[];
  tips: string[];
};

export type Condition = "ok" | "warning" | "danger" | "unknown";

export type Reading = {
  id: string;
  temperature_c: number | null;
  humidity_pct: number | null;
  grain_moisture_pct: number | null;
  source: string;
  status: Condition;
  created_at: string;
};

export type StorageUnit = {
  id: string;
  name: string;
  crop_key: string;
  crop_name: string;
  quantity_kg: number;
  storage_type: string | null;
  notes: string | null;
  status: Condition;
  messages: string[];
  last_reading: Reading | null;
  last_reading_at: string | null;
  has_sensor: boolean;
  created_at: string;
};

export type StorageUnitDetail = StorageUnit & { crop: CropInfo; readings: Reading[] };

export const STORAGE_TYPES = [
  "Airtight (hermetic) bags",
  "Metal silo",
  "Raised granary",
  "Store room or warehouse",
  "Rack shed",
  "Evaporative cooler",
  "Cold room",
  "Other",
];

export const CONDITION_LABELS: Record<Condition, string> = {
  ok: "Safe",
  warning: "Needs attention",
  danger: "Danger",
  unknown: "No readings",
};

export function safeRange(crop: CropInfo): { temperature: string; humidity: string; moisture: string | null } {
  return {
    temperature: crop.temp_min === null ? `below ${crop.temp_max} °C` : `${crop.temp_min}–${crop.temp_max} °C`,
    humidity: crop.rh_min === null ? `below ${crop.rh_max}%` : `${crop.rh_min}–${crop.rh_max}%`,
    moisture: crop.max_moisture === null ? null : `${crop.max_moisture}% or less`,
  };
}

export type DesignData = {
  type: string;
  title: string;
  dimensions: Record<string, number | string>;
  summary: string[];
  components: string[];
  build_steps: string[];
  sensor_placement: string;
  operating_rules: string[];
  watch_out: string[];
};

export const DIMENSION_LABELS: Record<string, string> = {
  bags_100kg: "Bags (100 kg each)",
  pallets: "Pallets",
  floor_area_m2: "Floor area (m²)",
  stack_height_bags: "Stack height (bags)",
  silos: "Number of silos",
  diameter_m: "Width across (m)",
  height_m: "Height (m)",
  volume_each_m3: "Volume of each (m³)",
  capacity_each_kg: "Capacity of each (kg)",
  platform_height_m: "Platform height (m)",
  volume_m3: "Volume (m³)",
  approx_length_m: "Length (m)",
  approx_width_m: "Width (m)",
  wall_height_m: "Wall height (m)",
  rack_area_m2: "Rack area (m²)",
  layers: "Rack layers",
  layer_spacing_m: "Space between layers (m)",
  approx_floor_area_m2: "Floor area of shed (m²)",
  chambers: "Number of chambers",
  inner_length_m: "Inside length (m)",
  inner_width_m: "Inside width (m)",
  inner_height_m: "Inside height (m)",
  sand_gap_cm: "Sand gap between walls (cm)",
  internal_volume_m3: "Inside volume (m³)",
  power: "Power",
};

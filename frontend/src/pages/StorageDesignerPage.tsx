import { FormEvent, useState } from "react";
import { Plus, Printer, Warehouse, X } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import StorageDiagram from "../components/StorageDiagram";
import StoragePicture from "../components/StoragePicture";
import { Alert, SignInPrompt, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { DIMENSION_LABELS, safeRange, type CropInfo, type DesignData } from "../lib/storage";

type Tailoring = { overview: string; local_adaptation: string; tips: string[]; mistakes_to_avoid: string[] };
type DesignResult = { crop: CropInfo; design: DesignData; ai: Tailoring };
type DesignResponse = { designs: DesignResult[]; demo_mode: boolean; note: string; disclaimer: string };
type Item = { crop_key: string; quantity_kg: string };

const MATERIALS = ["Mud bricks", "Cement blocks", "Corrugated metal sheets", "Wood or bamboo", "Thatch or grass", "Metal or plastic drums", "Airtight bags available"];

function Bullets({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return <div className="result-block"><h3>{title}</h3><ul>{items.map((item) => <li key={item}>{item}</li>)}</ul></div>;
}

export default function StorageDesignerPage() {
  const t = useT();
  const { user, loading: authLoading } = useAuth();
  const navigate = useNavigate();
  const crops = useLoad(() => api.publicGet<CropInfo[]>("/storage/crops"), []);
  const [items, setItems] = useState<Item[]>([{ crop_key: "", quantity_kg: "" }]);
  const [budget, setBudget] = useState<"low" | "medium" | "high">("low");
  const [power, setPower] = useState<"none" | "solar" | "grid">("none");
  const [materials, setMaterials] = useState<string[]>([]);
  const [months, setMonths] = useState("6");
  const [notes, setNotes] = useState("");
  const [language, setLanguage] = useState<"en" | "ha">("en");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<DesignResponse | null>(null);

  function updateItem(index: number, patch: Partial<Item>) {
    setItems((current) => current.map((item, position) => (position === index ? { ...item, ...patch } : item)));
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setResult(null);
    try {
      setResult(await api.post<DesignResponse>("/ai/storage-design", {
        items: items.map((item) => ({ crop_key: item.crop_key, quantity_kg: Number(item.quantity_kg) })),
        budget,
        power,
        materials,
        duration_months: Number(months),
        notes,
        language,
      }));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  if (authLoading) return <Spinner />;
  if (!user) return <SignInPrompt message="Sign in to design a store. Tell the AI your crop and quantity and get a storage plan with sizes and a drawing." />;

  return (
    <section className="registration-page">
      <div className="registration-card wide-card">
        <div className="registration-heading print-hide">
          <span className="stage-icon"><Warehouse size={28} /></span>
          <div><p className="eyebrow">AI tool</p><h1>Storage designer</h1></div>
        </div>
        <p className="muted print-hide">Tell us what you will store. The app calculates the right type and size of store for each crop, and the AI explains how to build it with the materials you have.</p>

        <form className="registration-form print-hide" onSubmit={handleSubmit}>
          <fieldset>
            <legend>What will you store?</legend>
            {items.map((item, index) => (
              <div className="form-grid item-row" key={index}>
                <label>Crop
                  <select value={item.crop_key} onChange={(event) => updateItem(index, { crop_key: event.target.value })} required>
                    <option value="">Select crop</option>
                    {crops.data?.map((crop) => <option key={crop.key} value={crop.key}>{crop.name} ({crop.hausa})</option>)}
                  </select>
                </label>
                <label>Quantity (kg)
                  <span className="inline-row">
                    <input type="number" min={50} max={500000} value={item.quantity_kg} onChange={(event) => updateItem(index, { quantity_kg: event.target.value })} required />
                    {items.length > 1 && <button type="button" className="icon-button" aria-label="Remove this crop" onClick={() => setItems(items.filter((_, position) => position !== index))}><X size={18} /></button>}
                  </span>
                </label>
              </div>
            ))}
            {items.length < 4 && <button type="button" className="link-button" onClick={() => setItems([...items, { crop_key: "", quantity_kg: "" }])}><Plus size={14} /> Add another crop</button>}
          </fieldset>

          <fieldset>
            <legend>Your situation</legend>
            <div className="form-grid">
              <label>Budget
                <select value={budget} onChange={(event) => setBudget(event.target.value as typeof budget)}>
                  <option value="low">Low: use cheap, local materials</option>
                  <option value="medium">Medium</option>
                  <option value="high">High: can invest in a better store</option>
                </select>
              </label>
              <label>Electricity
                <select value={power} onChange={(event) => setPower(event.target.value as typeof power)}>
                  <option value="none">None</option>
                  <option value="solar">Solar</option>
                  <option value="grid">Grid (with cuts)</option>
                </select>
              </label>
              <label>How long will you store it?
                <select value={months} onChange={(event) => setMonths(event.target.value)}>
                  {[1, 2, 3, 6, 9, 12].map((value) => <option key={value} value={value}>{value} {t(value > 1 ? "months" : "month")}</option>)}
                </select>
              </label>
              <label>Answer language
                <select value={language} onChange={(event) => setLanguage(event.target.value as "en" | "ha")}>
                  <option value="en">English</option>
                  <option value="ha">Hausa</option>
                </select>
              </label>
            </div>
            <div className="checkbox-group" role="group" aria-label="Materials you can get">
              <p>Materials you can get</p>
              {MATERIALS.map((material) => (
                <label key={material} className="checkbox-label">
                  <input type="checkbox" checked={materials.includes(material)} onChange={(event) => setMaterials(event.target.checked ? [...materials, material] : materials.filter((item) => item !== material))} />
                  {material}
                </label>
              ))}
            </div>
            <label className="stacked-label">Anything else? (optional)
              <textarea value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={500} placeholder="e.g. Flood-prone area, many rats, store is inside the compound" />
            </label>
          </fieldset>

          <Alert kind="error">{error}</Alert>
          <button className="button button-primary registration-submit" disabled={busy}>{busy ? "Designing…" : "Design my store"}</button>
        </form>

        {result && (
          <div className="ai-result" aria-live="polite">
            {result.demo_mode && <Alert kind="info">Demo mode: sizes and steps are calculated by the app, but the written advice is a built-in summary, not a real AI.</Alert>}
            <div className="hero-actions print-hide">
              <button type="button" className="button button-secondary" onClick={() => window.print()}><Printer size={16} /> Print or save as PDF</button>
            </div>
            {result.designs.map(({ crop, design, ai }) => {
              const range = safeRange(crop);
              return (
                <article className="design-card" key={crop.key}>
                  <h2>{crop.name}: {design.title}</h2>
                  <StorageDiagram type={design.type} dims={design.dimensions} title={design.title} />
                  <StoragePicture
                    cropKey={crop.key}
                    quantityKg={Number(items.find((item) => item.crop_key === crop.key)?.quantity_kg) || undefined}
                    budget={budget}
                    power={power}
                    materials={materials}
                    name={`${crop.name}: ${design.title}`}
                  />
                  {ai.overview && <p>{ai.overview}</p>}
                  <div className="result-block">
                    <h3>Calculated sizes</h3>
                    <dl className="case-grid">
                      {Object.entries(design.dimensions).map(([key, value]) => (
                        <div key={key}><dt>{DIMENSION_LABELS[key] ?? key}</dt><dd>{String(value)}</dd></div>
                      ))}
                    </dl>
                    <ul>{design.summary.map((line) => <li key={line}>{line}</li>)}</ul>
                    <p className="muted">Safe conditions: {range.temperature}, humidity {range.humidity}{range.moisture ? `, crop moisture ${range.moisture}` : ""}.</p>
                  </div>
                  {ai.local_adaptation && <div className="result-block"><h3>Using your materials and local conditions</h3><p>{ai.local_adaptation}</p></div>}
                  <Bullets title="What you need" items={design.components} />
                  <div className="result-block"><h3>How to build and use it</h3><ol>{design.build_steps.map((step) => <li key={step}>{step}</li>)}</ol></div>
                  <div className="result-block"><h3>Where to put a temperature and humidity sensor</h3><p>{design.sensor_placement}</p></div>
                  <Bullets title="Daily and weekly care" items={design.operating_rules} />
                  <Bullets title="Tips" items={ai.tips} />
                  <Bullets title="Mistakes to avoid" items={Array.from(new Set([...design.watch_out, ...ai.mistakes_to_avoid]))} />
                  <div className="hero-actions print-hide">
                    <button
                      type="button"
                      className="button button-primary"
                      onClick={() => navigate("/storage", { state: { create: { crop_key: crop.key, quantity_kg: Number(items.find((item) => item.crop_key === crop.key)?.quantity_kg) || undefined, storage_type: storeTypeLabel(design.type) } } })}
                    >
                      Monitor this store
                    </button>
                  </div>
                </article>
              );
            })}
            <p className="muted">{result.note}</p>
            <p className="muted">{result.disclaimer}</p>
            <p className="print-hide"><Link to="/storage">Go to my stores</Link></p>
          </div>
        )}
      </div>
    </section>
  );
}

function storeTypeLabel(type: string): string {
  switch (type) {
    case "hermetic_bags": return "Airtight (hermetic) bags";
    case "metal_silo": return "Metal silo";
    case "raised_granary": return "Raised granary";
    case "ventilated_store": return "Store room or warehouse";
    case "rack_shed": return "Rack shed";
    case "evaporative_cooler": return "Evaporative cooler";
    case "solar_cold_room": return "Cold room";
    default: return "Other";
  }
}

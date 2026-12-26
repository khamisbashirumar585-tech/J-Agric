import { FormEvent, useEffect, useState } from "react";
import { Droplets, Plus, Thermometer, Warehouse } from "lucide-react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Alert, Modal, SignInPrompt, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLoad } from "../lib/hooks";
import { CONDITION_LABELS, STORAGE_TYPES, safeRange, type Condition, type CropInfo, type StorageUnit } from "../lib/storage";
import { formatDate } from "../lib/types";

export function ConditionPill({ status }: { status: Condition }) {
  return <span className={`condition-pill condition-${status}`}>{CONDITION_LABELS[status]}</span>;
}

type Prefill = { crop_key?: string; quantity_kg?: number; storage_type?: string };

export default function StoragePage() {
  const { user, loading: authLoading } = useAuth();
  const navigate = useNavigate();
  const prefill = ((useLocation().state ?? {}) as { create?: Prefill }).create;
  const crops = useLoad(() => api.publicGet<CropInfo[]>("/storage/crops"), []);
  const units = useLoad(() => api.get<StorageUnit[]>("/storage/units"), [user?.id]);
  const [adding, setAdding] = useState(Boolean(prefill));
  const [form, setForm] = useState({
    name: "",
    crop_key: prefill?.crop_key ?? "",
    quantity_kg: prefill?.quantity_kg ? String(prefill.quantity_kg) : "",
    storage_type: prefill?.storage_type ?? "",
    notes: "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (prefill) navigate("/storage", { replace: true, state: null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function createUnit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const created = await api.post<StorageUnit>("/storage/units", {
        name: form.name,
        crop_key: form.crop_key,
        quantity_kg: Number(form.quantity_kg),
        storage_type: form.storage_type || null,
        notes: form.notes || null,
      });
      setAdding(false);
      navigate(`/storage/${created.id}`);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  if (authLoading) return <Spinner />;
  if (!user) return <SignInPrompt message="Sign in to register your stores and track temperature and humidity against safe ranges for each crop." />;

  const selectedCrop = crops.data?.find((item) => item.key === form.crop_key);

  return (
    <section className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">AI tool</p>
          <h1>Storage monitor</h1>
          <p className="muted">Track temperature and humidity in each store and get warned before crops spoil.</p>
        </div>
        <div className="dashboard-actions">
          <button type="button" className="button button-primary" onClick={() => setAdding(true)}><Plus size={18} /> Add a store</button>
          <Link className="button button-secondary" to="/storage/design"><Warehouse size={18} /> Design a store</Link>
        </div>
      </div>

      <Alert kind="error">{units.error}</Alert>
      {units.loading && <Spinner />}
      {units.data && units.data.length === 0 && (
        <div className="table-card">
          <h2>No stores yet</h2>
          <p>Add the place where you keep your harvest. Then enter readings by hand, or connect a low-cost sensor that reports by itself.</p>
          <p><Link to="/storage/design">Not built yet? Let the AI design a store for your crop and quantity.</Link></p>
        </div>
      )}

      <div className="unit-grid">
        {units.data?.map((unit) => (
          <Link key={unit.id} to={`/storage/${unit.id}`} className={`unit-card unit-${unit.status}`}>
            <div className="unit-card-head">
              <strong>{unit.name}</strong>
              <ConditionPill status={unit.status} />
            </div>
            <p>{unit.crop_name} · {unit.quantity_kg.toLocaleString()} kg{unit.storage_type ? ` · ${unit.storage_type}` : ""}</p>
            {unit.last_reading ? (
              <p className="unit-reading">
                {unit.last_reading.temperature_c !== null && <span><Thermometer size={15} aria-hidden="true" /> {unit.last_reading.temperature_c} °C</span>}
                {unit.last_reading.humidity_pct !== null && <span><Droplets size={15} aria-hidden="true" /> {unit.last_reading.humidity_pct}%</span>}
              </p>
            ) : <p className="muted">No readings yet</p>}
            <small className="muted">{unit.last_reading_at ? `Last reading ${formatDate(unit.last_reading_at)}` : "Waiting for the first reading"}{unit.has_sensor ? " · sensor connected" : ""}</small>
          </Link>
        ))}
      </div>

      {adding && (
        <Modal title="Add a store" onClose={() => setAdding(false)}>
          <form className="registration-form" onSubmit={createUnit}>
            <div className="form-grid">
              <label className="full-width">Name of the store
                <input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} minLength={2} maxLength={120} required placeholder="e.g. Main store, Back room" />
              </label>
              <label>Crop
                <select value={form.crop_key} onChange={(event) => setForm({ ...form, crop_key: event.target.value })} required>
                  <option value="">Select crop</option>
                  {crops.data?.map((item) => <option key={item.key} value={item.key}>{item.name} ({item.hausa})</option>)}
                </select>
              </label>
              <label>Quantity stored (kg)
                <input type="number" min={1} max={1000000} value={form.quantity_kg} onChange={(event) => setForm({ ...form, quantity_kg: event.target.value })} required />
              </label>
              <label className="full-width">Type of store
                <select value={form.storage_type} onChange={(event) => setForm({ ...form, storage_type: event.target.value })}>
                  <option value="">Not sure</option>
                  {STORAGE_TYPES.map((item) => <option key={item}>{item}</option>)}
                </select>
              </label>
              <label className="full-width">Notes (optional)
                <textarea value={form.notes} onChange={(event) => setForm({ ...form, notes: event.target.value })} maxLength={1000} />
              </label>
            </div>
            {selectedCrop && (
              <p className="muted">Safe range for {selectedCrop.name.toLowerCase()}: {safeRange(selectedCrop).temperature}, humidity {safeRange(selectedCrop).humidity}{safeRange(selectedCrop).moisture ? `, crop moisture ${safeRange(selectedCrop).moisture}` : ""}. These are typical guidance values: confirm with an extension officer.</p>
            )}
            <Alert kind="error">{error}</Alert>
            <button className="button button-primary registration-submit" disabled={busy}>{busy ? "Saving…" : "Save store"}</button>
          </form>
        </Modal>
      )}
    </section>
  );
}

import { FormEvent, useState } from "react";
import { ArrowLeft, Cpu, Sparkles, Trash2 } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Alert, Modal, SignInPrompt, Spinner } from "../components/ui";
import { API_URL, api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLoad } from "../lib/hooks";
import { postOrQueue } from "../lib/offline";
import { safeRange, type StorageUnitDetail } from "../lib/storage";
import { formatDate } from "../lib/types";
import { ConditionPill } from "./StoragePage";

type Advice = { assessment: string; actions: string[]; demo_mode: boolean; disclaimer: string };
type DeviceKey = { device_key: string; header: string; note: string };

function numberOrNull(value: string): number | null {
  return value.trim() === "" ? null : Number(value);
}

export default function StorageDetailPage() {
  const { unitId } = useParams();
  const navigate = useNavigate();
  const { user, loading: authLoading } = useAuth();
  const unit = useLoad(() => api.get<StorageUnitDetail>(`/storage/units/${unitId}?limit=60`), [unitId, user?.id]);
  const [reading, setReading] = useState({ temperature_c: "", humidity_pct: "", grain_moisture_pct: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [advice, setAdvice] = useState<Advice | null>(null);
  const [adviceBusy, setAdviceBusy] = useState(false);
  const [deviceKey, setDeviceKey] = useState<DeviceKey | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);

  async function addReading(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setSaved("");
    try {
      const outcome = user ? await postOrQueue(user.id, `/storage/units/${unitId}/readings`, {
        temperature_c: numberOrNull(reading.temperature_c),
        humidity_pct: numberOrNull(reading.humidity_pct),
        grain_moisture_pct: numberOrNull(reading.grain_moisture_pct),
      }, "Storage reading") : "sent";
      setReading({ temperature_c: "", humidity_pct: "", grain_moisture_pct: "" });
      setSaved(outcome === "queued" ? "No connection. Reading saved on this phone; it will be sent (and time-stamped) when you are back online." : "Reading saved.");
      setAdvice(null);
      if (outcome === "sent") unit.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function getAdvice() {
    setAdviceBusy(true);
    setError("");
    try {
      setAdvice(await api.post<Advice>(`/storage/units/${unitId}/advice`));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setAdviceBusy(false);
    }
  }

  async function createKey() {
    setError("");
    try {
      setDeviceKey(await api.post<DeviceKey>(`/storage/units/${unitId}/device-key`));
      unit.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  async function removeUnit() {
    try {
      await api.del(`/storage/units/${unitId}`);
      navigate("/storage");
    } catch (caught) {
      setError(errorMessage(caught));
      setConfirmRemove(false);
    }
  }

  if (authLoading) return <Spinner />;
  if (!user) return <SignInPrompt message="Sign in to see your storage." />;
  if (unit.loading && !unit.data) return <Spinner />;
  if (!unit.data) return <section className="notice-page"><div className="notice-card"><h1>Store not found</h1><Alert kind="error">{unit.error}</Alert><Link className="button button-primary" to="/storage">Back to my stores</Link></div></section>;

  const data = unit.data;
  const range = safeRange(data.crop);
  const chart = [...data.readings].reverse().map((item) => ({
    time: new Date(item.created_at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }),
    temperature: item.temperature_c,
    humidity: item.humidity_pct,
  }));
  const ingestUrl = `${new URL(API_URL, window.location.origin).toString().replace(/\/+$/, "")}/storage/ingest`;

  return (
    <section className="dashboard-page">
      <Link className="back-link" to="/storage"><ArrowLeft size={16} /> My stores</Link>
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">{data.crop_name} · {data.quantity_kg.toLocaleString()} kg{data.storage_type ? ` · ${data.storage_type}` : ""}</p>
          <h1>{data.name} <ConditionPill status={data.status} /></h1>
        </div>
      </div>

      <Alert kind="error">{error}</Alert>

      <div className={`table-card condition-panel unit-${data.status}`}>
        <h2>Right now</h2>
        {data.messages.map((message) => <p key={message}>{message}</p>)}
        {data.last_reading_at && <p className="muted">Last reading: {formatDate(data.last_reading_at)}</p>}
      </div>

      <div className="two-column">
        <div className="table-card">
          <h2>Safe range for {data.crop.name.toLowerCase()}</h2>
          <dl className="case-grid">
            <div><dt>Temperature</dt><dd>{range.temperature}</dd></div>
            <div><dt>Humidity</dt><dd>{range.humidity}</dd></div>
            {range.moisture && <div><dt>Crop moisture</dt><dd>{range.moisture}</dd></div>}
          </dl>
          <p className="muted">Typical guidance values, not official Jigawa figures. Confirm with an extension officer.</p>
          {data.crop.risks.length > 0 && <><h3>Main risks</h3><ul>{data.crop.risks.map((risk) => <li key={risk}>{risk}</li>)}</ul></>}
        </div>

        <form className="table-card registration-form" onSubmit={addReading}>
          <h2>Add a reading</h2>
          <div className="form-grid">
            <label>Temperature (°C)
              <input type="number" step="0.1" min={-20} max={80} inputMode="decimal" value={reading.temperature_c} onChange={(event) => setReading({ ...reading, temperature_c: event.target.value })} />
            </label>
            <label>Humidity (%)
              <input type="number" step="1" min={0} max={100} inputMode="decimal" value={reading.humidity_pct} onChange={(event) => setReading({ ...reading, humidity_pct: event.target.value })} />
            </label>
            {data.crop.max_moisture !== null && (
              <label className="full-width">Crop moisture (%), if you have a moisture meter
                <input type="number" step="0.1" min={0} max={60} inputMode="decimal" value={reading.grain_moisture_pct} onChange={(event) => setReading({ ...reading, grain_moisture_pct: event.target.value })} />
              </label>
            )}
          </div>
          <Alert kind="success">{saved}</Alert>
          <button className="button button-primary" disabled={busy}>{busy ? "Saving…" : "Save reading"}</button>
        </form>
      </div>

      {chart.length > 1 && (
        <div className="chart-card" style={{ marginTop: 16 }}>
          <h2>Temperature and humidity</h2>
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <LineChart data={chart} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e1eae3" />
                <XAxis dataKey="time" tick={{ fontSize: 11 }} minTickGap={40} />
                <YAxis yAxisId="t" tick={{ fontSize: 11 }} unit="°" width={36} />
                <YAxis yAxisId="h" orientation="right" tick={{ fontSize: 11 }} unit="%" domain={[0, 100]} width={40} />
                <Tooltip />
                <Legend />
                <ReferenceLine yAxisId="t" y={data.crop.temp_max} stroke="#c2540a" strokeDasharray="4 4" label={{ value: "max °C", fontSize: 10, fill: "#c2540a" }} />
                <ReferenceLine yAxisId="h" y={data.crop.rh_max} stroke="#1f5fa8" strokeDasharray="4 4" label={{ value: "max %", fontSize: 10, fill: "#1f5fa8" }} />
                <Line yAxisId="t" type="monotone" dataKey="temperature" name="Temperature (°C)" stroke="#c2540a" dot={false} connectNulls />
                <Line yAxisId="h" type="monotone" dataKey="humidity" name="Humidity (%)" stroke="#1f5fa8" dot={false} connectNulls />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <div className="table-card">
        <div className="card-head">
          <h2><Sparkles size={20} aria-hidden="true" /> AI storage advice</h2>
          <button type="button" className="button button-secondary" onClick={() => void getAdvice()} disabled={adviceBusy || !data.last_reading}>{adviceBusy ? "Thinking…" : "Get advice"}</button>
        </div>
        {!data.last_reading && <p className="muted">Add a reading first. The advice uses your latest conditions.</p>}
        {advice && (
          <>
            {advice.demo_mode && <Alert kind="info">Demo mode: built-in advice, not a real AI.</Alert>}
            <p>{advice.assessment}</p>
            <ol>{advice.actions.map((action) => <li key={action}>{action}</li>)}</ol>
            <p className="muted">{advice.disclaimer}</p>
          </>
        )}
      </div>

      <div className="table-card">
        <div className="card-head">
          <h2><Cpu size={20} aria-hidden="true" /> Automatic sensor {data.has_sensor && <span className="status-pill status-published">connected</span>}</h2>
          <button type="button" className="button button-secondary" onClick={() => void createKey()}>{data.has_sensor ? "Replace sensor key" : "Connect a sensor"}</button>
        </div>
        <p className="muted">A low-cost temperature and humidity sensor (for example an ESP32 with a DHT22 or SHT31) can send readings by itself. You will get a key that identifies this store only.</p>
      </div>

      {data.readings.length > 0 && (
        <div className="table-card">
          <h2>Recent readings</h2>
          <div className="responsive-table">
            <table>
              <thead><tr><th>When</th><th>Temp</th><th>Humidity</th><th>Crop moisture</th><th>Source</th><th>Status</th></tr></thead>
              <tbody>
                {data.readings.slice(0, 12).map((item) => (
                  <tr key={item.id}>
                    <td>{new Date(item.created_at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</td>
                    <td>{item.temperature_c ?? "—"}</td>
                    <td>{item.humidity_pct ?? "—"}</td>
                    <td>{item.grain_moisture_pct ?? "—"}</td>
                    <td>{item.source}</td>
                    <td><ConditionPill status={item.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="table-card">
        <h2>Tips for {data.crop.name.toLowerCase()}</h2>
        <ul>{data.crop.tips.map((tip) => <li key={tip}>{tip}</li>)}</ul>
        <button type="button" className="button button-secondary danger-button" onClick={() => setConfirmRemove(true)}><Trash2 size={16} /> Remove this store</button>
      </div>

      {deviceKey && (
        <Modal title="Your sensor key" onClose={() => setDeviceKey(null)}>
          <Alert kind="info">{deviceKey.note}</Alert>
          <p><strong>Key</strong></p>
          <pre className="code-block">{deviceKey.device_key}</pre>
          <p><strong>Your sensor should send</strong> an HTTP POST with the header <code>{deviceKey.header}</code> to:</p>
          <pre className="code-block">{ingestUrl}</pre>
          <p>with a JSON body like:</p>
          <pre className="code-block">{`{"temperature_c": 25.4, "humidity_pct": 48}`}</pre>
          <p className="muted">Send a reading every 10 to 30 minutes. Keep the key private: anyone with it can add readings to this store.</p>
        </Modal>
      )}
      {confirmRemove && (
        <Modal title="Remove this store?" onClose={() => setConfirmRemove(false)}>
          <p>This store will disappear from your list and its sensor key will stop working.</p>
          <div className="hero-actions">
            <button type="button" className="button button-secondary danger-button" onClick={() => void removeUnit()}>Yes, remove it</button>
            <button type="button" className="button button-secondary" onClick={() => setConfirmRemove(false)}>Keep it</button>
          </div>
        </Modal>
      )}
    </section>
  );
}

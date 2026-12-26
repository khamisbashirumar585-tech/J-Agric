import { FormEvent, useState } from "react";
import { Plus, Sprout, Trash2 } from "lucide-react";
import Listen from "../components/Listen";
import { Alert, Modal, SignInPrompt, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { postOrQueue } from "../lib/offline";
import { formatDate, label } from "../lib/types";

type Field = {
  id: string; name: string; crop_key: string; crop_name: string; area_ha: number; season: string; planted_on: string | null;
  spent_naira: number; income_naira: number; profit_naira: number; harvest_kg: number; sold_kg: number; unsold_kg: number;
  yield_kg_per_ha: number | null; cost_per_kg: number | null; average_price_per_kg: number | null; expenses_by_category: Record<string, number>;
};
type Entry = { id: string; kind: string; category: string | null; amount_naira: number | null; quantity_kg: number | null; entry_date: string; note: string | null };
type Detail = Field & { entries: Entry[] };
type Summary = { fields: number; area_ha: number; spent_naira: number; income_naira: number; profit_naira: number; harvest_kg: number; unsold_kg: number; best_field: string | null };
type Options = { crops: { key: string; name: string }[]; expense_categories: string[] };
type Advice = { summary: string; tips: string[]; demo_mode: boolean; disclaimer: string };

const naira = (value: number) => `₦${Math.round(value).toLocaleString()}`;
const today = () => new Date().toISOString().slice(0, 10);

export default function FarmPage() {
  const { user, loading: authLoading } = useAuth();
  const t = useT();
  const options = useLoad(() => api.get<Options>("/farm/options"), []);
  const fields = useLoad(() => api.get<Field[]>("/farm/fields"), [user?.id]);
  const summary = useLoad(() => api.get<Summary>("/farm/summary"), [user?.id]);
  const [openId, setOpenId] = useState("");
  const detail = useLoad(() => (openId ? api.get<Detail>(`/farm/fields/${openId}`) : Promise.resolve(null)), [openId]);
  const [addingField, setAddingField] = useState(false);
  const [addingEntry, setAddingEntry] = useState(false);
  const [advice, setAdvice] = useState<Advice | null>(null);
  const [adviceBusy, setAdviceBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [fieldForm, setFieldForm] = useState({ name: "", crop_key: "", area_ha: "", season: `${new Date().getFullYear()} rainy`, planted_on: "" });
  const [entryForm, setEntryForm] = useState({ kind: "expense", category: "seed", amount_naira: "", quantity_kg: "", entry_date: today(), note: "" });

  function reloadAll() {
    fields.reload();
    summary.reload();
    detail.reload();
  }

  async function createField(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const created = await api.post<Field>("/farm/fields", {
        name: fieldForm.name, crop_key: fieldForm.crop_key, area_ha: Number(fieldForm.area_ha), season: fieldForm.season,
        planted_on: fieldForm.planted_on || null,
      });
      setAddingField(false);
      setFieldForm({ ...fieldForm, name: "", area_ha: "" });
      fields.reload();
      summary.reload();
      setOpenId(created.id);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  async function addEntry(event: FormEvent) {
    event.preventDefault();
    if (!user) return;
    setError("");
    const kind = entryForm.kind;
    const body = {
      kind,
      category: kind === "expense" ? entryForm.category : null,
      amount_naira: kind === "harvest" ? null : Number(entryForm.amount_naira),
      quantity_kg: kind === "expense" ? null : Number(entryForm.quantity_kg),
      entry_date: entryForm.entry_date,
      note: entryForm.note || null,
    };
    try {
      const result = await postOrQueue(user.id, `/farm/fields/${openId}/entries`, body, `${t("Farm record")}: ${label(kind)}`);
      setAddingEntry(false);
      setEntryForm({ ...entryForm, amount_naira: "", quantity_kg: "", note: "" });
      setNotice(result === "queued" ? t("No connection. Saved on this phone and will be sent when you are online.") : "");
      if (result === "sent") reloadAll();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  async function removeEntry(id: string) {
    if (!window.confirm(t("Delete this record?"))) return;
    try {
      await api.del(`/farm/entries/${id}`);
      reloadAll();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  async function removeField(id: string) {
    if (!window.confirm(t("Remove this field and hide its records?"))) return;
    try {
      await api.del(`/farm/fields/${id}`);
      setOpenId("");
      fields.reload();
      summary.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  async function getAdvice() {
    setAdviceBusy(true);
    setError("");
    setAdvice(null);
    try {
      setAdvice(await api.post<Advice>(`/farm/fields/${openId}/advice`));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setAdviceBusy(false);
    }
  }

  if (authLoading) return <Spinner />;
  if (!user) return <SignInPrompt message={t("Sign in to keep records of your fields, costs, harvests and sales, and see your profit.")} />;
  const d = detail.data;

  return (
    <section className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">{t("My farm")}</p>
          <h1>{t("Farm records and profit")}</h1>
          <p className="muted">{t("Write down what you spend, harvest and sell. The app works out your yield and profit for each field.")}</p>
        </div>
        <div className="dashboard-actions">
          <button type="button" className="button button-primary" onClick={() => setAddingField(true)}><Plus size={18} /> {t("Add a field")}</button>
        </div>
      </div>

      <Alert kind="error">{error || fields.error}</Alert>
      <Alert kind="info">{notice}</Alert>
      {fields.loading && <Spinner />}

      {summary.data && summary.data.fields > 0 && (
        <div className="metric-grid">
          <div className="metric-card"><div><small>{t("Spent")}</small><strong>{naira(summary.data.spent_naira)}</strong></div></div>
          <div className="metric-card"><div><small>{t("Sales")}</small><strong>{naira(summary.data.income_naira)}</strong></div></div>
          <div className="metric-card"><div><small>{t("Profit")}</small><strong className={summary.data.profit_naira < 0 ? "loss" : ""}>{naira(summary.data.profit_naira)}</strong></div></div>
          <div className="metric-card"><div><small>{t("Unsold grain (kg)")}</small><strong>{summary.data.unsold_kg.toLocaleString()}</strong></div></div>
        </div>
      )}

      {fields.data && fields.data.length === 0 && (
        <div className="table-card">
          <h2>{t("No fields yet")}</h2>
          <p>{t("Add your first field, then record costs, harvests and sales as they happen.")}</p>
        </div>
      )}

      <div className="unit-grid">
        {fields.data?.map((field) => (
          <button key={field.id} type="button" className={`unit-card unit-ok field-card ${openId === field.id ? "is-open" : ""}`} onClick={() => { setOpenId(field.id); setAdvice(null); }}>
            <div className="unit-card-head"><strong>{field.name}</strong><Sprout size={18} aria-hidden="true" /></div>
            <p>{field.crop_name} · {field.area_ha} ha · {field.season}</p>
            <p className="unit-reading"><span>{t("Profit")}: <b className={field.profit_naira < 0 ? "loss" : ""}>{naira(field.profit_naira)}</b></span></p>
            <small className="muted">{field.yield_kg_per_ha ? `${t("Yield")}: ${field.yield_kg_per_ha.toLocaleString()} kg/ha` : t("No harvest recorded yet")}</small>
          </button>
        ))}
      </div>

      {openId && d && (
        <div className="table-card" aria-live="polite">
          <div className="card-head">
            <h2>{d.name} · {d.crop_name}</h2>
            <div className="dashboard-actions">
              <button type="button" className="button button-primary" onClick={() => setAddingEntry(true)}><Plus size={16} /> {t("Add a record")}</button>
              <button type="button" className="button button-secondary" onClick={() => void getAdvice()} disabled={adviceBusy}>{adviceBusy ? t("Thinking…") : t("Get advice")}</button>
              <button type="button" className="button button-secondary" onClick={() => void removeField(d.id)} aria-label={t("Remove field")}><Trash2 size={16} /></button>
            </div>
          </div>
          <dl className="case-grid">
            <div><dt>{t("Spent")}</dt><dd>{naira(d.spent_naira)}</dd></div>
            <div><dt>{t("Sales")}</dt><dd>{naira(d.income_naira)}</dd></div>
            <div><dt>{t("Harvest")}</dt><dd>{d.harvest_kg.toLocaleString()} kg</dd></div>
            <div><dt>{t("Sold")}</dt><dd>{d.sold_kg.toLocaleString()} kg</dd></div>
            <div><dt>{t("Cost per kg")}</dt><dd>{d.cost_per_kg ? naira(d.cost_per_kg) : "—"}</dd></div>
            <div><dt>{t("Average selling price per kg")}</dt><dd>{d.average_price_per_kg ? naira(d.average_price_per_kg) : "—"}</dd></div>
          </dl>
          {advice && (
            <div className="advice-box">
              {advice.demo_mode && <Alert kind="info">{t("Demo mode: this summary is built into the app. It is not AI advice.")}</Alert>}
              <p>{advice.summary}</p>
              <ul>{advice.tips.map((tip) => <li key={tip}>{tip}</li>)}</ul>
              <Listen text={`${advice.summary} ${advice.tips.join(". ")}`} />
              <small className="muted">{advice.disclaimer}</small>
            </div>
          )}
          <h3>{t("Records")}</h3>
          {d.entries.length === 0 ? <p className="muted">{t("No records yet.")}</p> : (
            <div className="table-scroll">
              <table className="data-table">
                <thead><tr><th>{t("Date")}</th><th>{t("Type")}</th><th>{t("Amount")}</th><th>{t("Kilograms")}</th><th>{t("Note")}</th><th /></tr></thead>
                <tbody>
                  {d.entries.map((entry) => (
                    <tr key={entry.id}>
                      <td>{formatDate(entry.entry_date)}</td>
                      <td>{entry.kind === "expense" ? `${t("Expense")}: ${label(entry.category ?? "other")}` : entry.kind === "harvest" ? t("Harvest") : t("Sale")}</td>
                      <td>{entry.amount_naira != null ? naira(entry.amount_naira) : "—"}</td>
                      <td>{entry.quantity_kg != null ? entry.quantity_kg.toLocaleString() : "—"}</td>
                      <td>{entry.note ?? ""}</td>
                      <td><button type="button" className="icon-button" onClick={() => void removeEntry(entry.id)} aria-label={t("Delete this record?")}><Trash2 size={16} /></button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {addingField && (
        <Modal title={t("Add a field")} onClose={() => setAddingField(false)}>
          <form className="registration-form" onSubmit={createField}>
            <div className="form-grid">
              <label className="full-width">{t("Name of the field")}
                <input value={fieldForm.name} onChange={(e) => setFieldForm({ ...fieldForm, name: e.target.value })} minLength={2} maxLength={120} required placeholder={t("e.g. Back farm")} />
              </label>
              <label>{t("Crop")}
                <select value={fieldForm.crop_key} onChange={(e) => setFieldForm({ ...fieldForm, crop_key: e.target.value })} required>
                  <option value="">{t("Select crop")}</option>
                  {options.data?.crops.map((crop) => <option key={crop.key} value={crop.key}>{crop.name}</option>)}
                </select>
              </label>
              <label>{t("Size (hectares)")}
                <input type="number" step="0.01" min="0.01" value={fieldForm.area_ha} onChange={(e) => setFieldForm({ ...fieldForm, area_ha: e.target.value })} required />
              </label>
              <label>{t("Season")}
                <input value={fieldForm.season} onChange={(e) => setFieldForm({ ...fieldForm, season: e.target.value })} minLength={3} maxLength={40} required />
              </label>
              <label>{t("Date planted (optional)")}
                <input type="date" value={fieldForm.planted_on} onChange={(e) => setFieldForm({ ...fieldForm, planted_on: e.target.value })} />
              </label>
            </div>
            <p className="muted">{t("One hectare is about two football pitches.")}</p>
            <Alert kind="error">{error}</Alert>
            <button className="button button-primary registration-submit">{t("Save field")}</button>
          </form>
        </Modal>
      )}

      {addingEntry && (
        <Modal title={t("Add a record")} onClose={() => setAddingEntry(false)}>
          <form className="registration-form" onSubmit={addEntry}>
            <div className="form-grid">
              <label className="full-width">{t("What happened?")}
                <select value={entryForm.kind} onChange={(e) => setEntryForm({ ...entryForm, kind: e.target.value })}>
                  <option value="expense">{t("I spent money")}</option>
                  <option value="harvest">{t("I harvested")}</option>
                  <option value="sale">{t("I sold grain")}</option>
                </select>
              </label>
              {entryForm.kind === "expense" && (
                <label className="full-width">{t("Spent on")}
                  <select value={entryForm.category} onChange={(e) => setEntryForm({ ...entryForm, category: e.target.value })}>
                    {options.data?.expense_categories.map((item) => <option key={item} value={item}>{label(item)}</option>)}
                  </select>
                </label>
              )}
              {entryForm.kind !== "harvest" && (
                <label>{entryForm.kind === "sale" ? t("Money received (₦)") : t("Amount spent (₦)")}
                  <input type="number" min="1" value={entryForm.amount_naira} onChange={(e) => setEntryForm({ ...entryForm, amount_naira: e.target.value })} required />
                </label>
              )}
              {entryForm.kind !== "expense" && (
                <label>{t("Kilograms")}
                  <input type="number" min="1" value={entryForm.quantity_kg} onChange={(e) => setEntryForm({ ...entryForm, quantity_kg: e.target.value })} required />
                </label>
              )}
              <label>{t("Date")}
                <input type="date" max={today()} value={entryForm.entry_date} onChange={(e) => setEntryForm({ ...entryForm, entry_date: e.target.value })} required />
              </label>
              <label className="full-width">{t("Note (optional)")}
                <input value={entryForm.note} maxLength={300} onChange={(e) => setEntryForm({ ...entryForm, note: e.target.value })} />
              </label>
            </div>
            <Alert kind="error">{error}</Alert>
            <button className="button button-primary registration-submit">{t("Save record")}</button>
          </form>
        </Modal>
      )}
    </section>
  );
}

import { FormEvent, useState } from "react";
import { ArrowDown, ArrowUp, Plus } from "lucide-react";
import { Alert, Modal, SignInPrompt, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLgas, useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { postOrQueue } from "../lib/offline";
import { formatDate } from "../lib/types";

type Row = {
  crop_key: string; crop_name: string; lga_id: string; lga_name: string; market_name: string; median_price_per_kg: number;
  low: number; high: number; reports: number; latest_report: string; change_pct_vs_previous_30_days: number | null;
};
type Options = { crops: { key: string; name: string }[] };

export default function MarketsPage() {
  const { user, loading: authLoading } = useAuth();
  const t = useT();
  const { lgas } = useLgas();
  const options = useLoad(() => api.get<Options>("/farm/options"), []);
  const [crop, setCrop] = useState("");
  const [lga, setLga] = useState("");
  const query = new URLSearchParams();
  if (crop) query.set("crop_key", crop);
  if (lga) query.set("lga_id", lga);
  const prices = useLoad(() => api.get<{ prices: Row[]; note: string }>(`/markets/prices?${query.toString()}`), [user?.id, crop, lga]);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ market_name: "", crop_key: "", price: "", unit: "kg", lga_id: "" });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!user) return;
    setError("");
    try {
      const body = { market_name: form.market_name, crop_key: form.crop_key, price: Number(form.price), unit: form.unit, lga_id: form.lga_id || null };
      const result = await postOrQueue(user.id, "/markets/prices", body, `${t("Market price")}: ${form.crop_key}`);
      setAdding(false);
      setNotice(result === "queued" ? t("No connection. Saved on this phone and will be sent when you are online.") : t("Thank you. Your price report was saved."));
      setForm({ ...form, price: "" });
      if (result === "sent") prices.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  if (authLoading) return <Spinner />;
  if (!user) return <SignInPrompt message={t("Sign in to see crop prices reported in Jigawa markets and to report prices you see.")} />;

  return (
    <section className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">{t("Markets")}</p>
          <h1>{t("Market prices")}</h1>
          <p className="muted">{t("Prices reported by farmers and officers in the last 30 days. They are not official prices.")}</p>
        </div>
        <div className="dashboard-actions">
          <button type="button" className="button button-primary" onClick={() => setAdding(true)}><Plus size={18} /> {t("Report a price")}</button>
        </div>
      </div>
      <div className="filter-bar">
        <select value={crop} onChange={(e) => setCrop(e.target.value)} aria-label={t("Crop")}>
          <option value="">{t("All crops")}</option>
          {options.data?.crops.map((item) => <option key={item.key} value={item.key}>{item.name}</option>)}
        </select>
        <select value={lga} onChange={(e) => setLga(e.target.value)} aria-label={t("Area")}>
          <option value="">{t("All areas")}</option>
          {lgas.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </div>
      <Alert kind="success">{notice}</Alert>
      <Alert kind="error">{prices.error}</Alert>
      {prices.loading && <Spinner />}
      {prices.data && prices.data.prices.length === 0 && (
        <div className="table-card"><h2>{t("No price reports yet")}</h2><p>{t("Be the first: tell others what a kilogram of your crop costs in your market.")}</p></div>
      )}
      {prices.data && prices.data.prices.length > 0 && (
        <div className="table-card table-scroll">
          <table className="data-table">
            <thead><tr><th>{t("Crop")}</th><th>{t("Market")}</th><th>{t("Price per kg")}</th><th>{t("Range")}</th><th>{t("Reports")}</th><th>{t("Change")}</th></tr></thead>
            <tbody>
              {prices.data.prices.map((row) => (
                <tr key={`${row.crop_key}-${row.lga_id}-${row.market_name}`}>
                  <td>{row.crop_name}</td>
                  <td>{row.market_name}<br /><small className="muted">{row.lga_name} · {formatDate(row.latest_report)}</small></td>
                  <td><strong>₦{row.median_price_per_kg.toLocaleString()}</strong></td>
                  <td>₦{row.low.toLocaleString()} – ₦{row.high.toLocaleString()}</td>
                  <td>{row.reports}{row.reports < 3 ? <small className="muted"> ({t("few reports")})</small> : null}</td>
                  <td>
                    {row.change_pct_vs_previous_30_days == null ? "—" : (
                      <span className={row.change_pct_vs_previous_30_days >= 0 ? "price-up" : "price-down"}>
                        {row.change_pct_vs_previous_30_days >= 0 ? <ArrowUp size={14} aria-hidden="true" /> : <ArrowDown size={14} aria-hidden="true" />}
                        {Math.abs(row.change_pct_vs_previous_30_days)}%
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <small className="muted">{prices.data.note}</small>
        </div>
      )}

      {adding && (
        <Modal title={t("Report a price")} onClose={() => setAdding(false)}>
          <form className="registration-form" onSubmit={submit}>
            <div className="form-grid">
              <label>{t("Crop")}
                <select value={form.crop_key} onChange={(e) => setForm({ ...form, crop_key: e.target.value })} required>
                  <option value="">{t("Select crop")}</option>
                  {options.data?.crops.map((item) => <option key={item.key} value={item.key}>{item.name}</option>)}
                </select>
              </label>
              <label>{t("Market")}
                <input value={form.market_name} onChange={(e) => setForm({ ...form, market_name: e.target.value })} minLength={2} maxLength={100} required placeholder={t("e.g. Dutse central market")} />
              </label>
              <label>{t("Price (₦)")}
                <input type="number" min="1" step="any" value={form.price} onChange={(e) => setForm({ ...form, price: e.target.value })} required />
              </label>
              <label>{t("Price is for")}
                <select value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })}>
                  <option value="kg">{t("one kilogram")}</option>
                  <option value="bag_100kg">{t("a 100 kg bag")}</option>
                </select>
              </label>
              <label className="full-width">{t("Area of the market (if not your own LGA)")}
                <select value={form.lga_id} onChange={(e) => setForm({ ...form, lga_id: e.target.value })}>
                  <option value="">{t("My own LGA")}</option>
                  {lgas.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                </select>
              </label>
            </div>
            <p className="muted">{t("Report only prices you saw in the last 7 days.")}</p>
            <Alert kind="error">{error}</Alert>
            <button className="button button-primary registration-submit">{t("Send report")}</button>
          </form>
        </Modal>
      )}
    </section>
  );
}

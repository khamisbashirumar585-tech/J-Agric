import { FormEvent, useEffect, useState } from "react";
import { Camera, Stethoscope, TriangleAlert } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Alert, SignInPrompt, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import Listen from "../components/Listen";
import { useI18n } from "../lib/i18n";
import type { CropInfo } from "../lib/storage";

type Cause = { name: string; likelihood: "high" | "medium" | "low"; why: string; what_to_check: string };
type Diagnosis = {
  summary: string;
  possible_causes: Cause[];
  immediate_actions: string[];
  prevention: string[];
  avoid: string[];
  see_officer_if: string[];
  photo_note: string;
  demo_mode: boolean;
  disclaimer: string;
};

const STAGES = ["Seedling", "Vegetative (growing)", "Flowering", "Grain or fruit filling", "Near harvest", "After harvest"];
const MAX_PHOTO = 5 * 1024 * 1024;

function List({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div className="result-block">
      <h3>{title}</h3>
      <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>
    </div>
  );
}

export default function CropDoctorPage() {
  const { user, loading: authLoading } = useAuth();
  const navigate = useNavigate();
  const [crops, setCrops] = useState<CropInfo[]>([]);
  const [crop, setCrop] = useState("");
  const [stage, setStage] = useState("");
  const [symptoms, setSymptoms] = useState("");
  const { lang, t } = useI18n();
  const [language, setLanguage] = useState<"en" | "ha">(lang);
  const [shared, setShared] = useState("");
  const [photo, setPhoto] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Diagnosis | null>(null);

  useEffect(() => {
    api.publicGet<CropInfo[]>("/storage/crops").then(setCrops).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!photo) return setPreview("");
    const url = URL.createObjectURL(photo);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  function choosePhoto(file: File | null) {
    setError("");
    if (file && !["image/jpeg", "image/png", "image/webp"].includes(file.type)) return setError("Please choose a JPEG, PNG or WEBP photo.");
    if (file && file.size > MAX_PHOTO) return setError("That photo is larger than 5 MB. Please choose a smaller one.");
    setPhoto(file);
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setResult(null);
    const form = new FormData();
    form.append("crop", crop);
    form.append("growth_stage", stage);
    form.append("symptoms", symptoms);
    form.append("language", language);
    if (photo) form.append("image", photo);
    try {
      setResult(await api.postForm<Diagnosis>("/ai/crop-doctor", form));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function reportToOfficer() {
    const top = result?.possible_causes[0]?.name;
    navigate("/complaints/new", {
      state: {
        title: `Crop problem${crop ? `: ${crop}` : ""}`.slice(0, 200),
        category: "Extension service",
        description: `${symptoms}${top ? `\n\nAI Crop Doctor suggested: ${top}.` : ""}\n\nI would like an extension officer to look at this.`,
      },
    });
  }

  async function shareOutbreak() {
    const top = result?.possible_causes[0]?.name;
    if (!top) return;
    setError("");
    try {
      const response = await api.post<{ detail: string }>("/outbreaks/report", { crop_text: crop, cause_name: top });
      setShared(response.detail);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  if (authLoading) return <Spinner />;
  if (!user) return <SignInPrompt message="Sign in to use the Crop Doctor. Describe what you see on your crop, add a photo, and get likely causes and safe next steps." />;

  return (
    <section className="registration-page">
      <div className="registration-card">
        <div className="registration-heading">
          <span className="stage-icon"><Stethoscope size={28} /></span>
          <div><p className="eyebrow">AI tool</p><h1>Crop Doctor</h1></div>
        </div>
        <p className="muted">Describe what is wrong with your crop and, if you can, add a clear daylight photo of the affected leaf, stem or fruit. You will get likely causes, what to check and safe first steps.</p>

        <form className="registration-form" onSubmit={handleSubmit}>
          <div className="form-grid">
            <label>Crop
              <input list="crop-names" value={crop} onChange={(event) => setCrop(event.target.value)} placeholder="e.g. Maize" maxLength={100} />
              <datalist id="crop-names">{crops.map((item) => <option key={item.key} value={item.name} />)}</datalist>
            </label>
            <label>Growth stage
              <select value={stage} onChange={(event) => setStage(event.target.value)}>
                <option value="">Not sure</option>
                {STAGES.map((item) => <option key={item}>{item}</option>)}
              </select>
            </label>
            <label className="full-width">What do you see? (at least 10 characters)
              <textarea
                value={symptoms}
                onChange={(event) => setSymptoms(event.target.value)}
                minLength={10}
                maxLength={2000}
                required
                placeholder="For example: small holes in the young leaves, black droppings inside the funnel, about one in five plants affected since last week."
              />
            </label>
            <label className="full-width">
              <span><Camera size={16} aria-hidden="true" /> Photo (optional, up to 5 MB)</span>
              <input type="file" accept="image/jpeg,image/png,image/webp" capture="environment" onChange={(event) => choosePhoto(event.target.files?.[0] ?? null)} />
            </label>
            {preview && (
              <div className="full-width photo-preview">
                <img src={preview} alt="Selected crop photo" />
                <button type="button" className="link-button" onClick={() => setPhoto(null)}>Remove photo</button>
              </div>
            )}
            <label>Answer language
              <select value={language} onChange={(event) => setLanguage(event.target.value as "en" | "ha")}>
                <option value="en">English</option>
                <option value="ha">Hausa</option>
              </select>
            </label>
          </div>
          <Alert kind="error">{error}</Alert>
          <button className="button button-primary registration-submit" disabled={busy}>{busy ? "Looking at your crop…" : "Check my crop"}</button>
        </form>

        {result && (
          <div className="ai-result" aria-live="polite">
            {result.demo_mode && <Alert kind="info">Demo mode: this answer comes from simple built-in rules, not a real AI. It cannot see your photo.</Alert>}
            <div className="result-block">
              <h2>What this looks like</h2>
              <p>{result.summary}</p>
              {result.photo_note && <p className="muted">Photo: {result.photo_note}</p>}
            </div>
            {result.possible_causes.length > 0 && (
              <div className="result-block">
                <h3>Possible causes</h3>
                {result.possible_causes.map((cause) => (
                  <div className="cause-card" key={cause.name}>
                    <strong>{cause.name}</strong> <span className={`likelihood likelihood-${cause.likelihood}`}>{cause.likelihood} chance</span>
                    {cause.why && <p>{cause.why}</p>}
                    {cause.what_to_check && <p><em>Check:</em> {cause.what_to_check}</p>}
                  </div>
                ))}
              </div>
            )}
            <List title="What to do now" items={result.immediate_actions} />
            <List title="Avoid" items={result.avoid} />
            <List title="Prevent it next time" items={result.prevention} />
            <List title="Contact an extension officer if" items={result.see_officer_if} />
            <Listen text={[result.summary, ...result.immediate_actions, ...result.avoid].join(". ")} />
            <p className="muted"><TriangleAlert size={14} aria-hidden="true" /> {result.disclaimer}</p>
            <div className="hero-actions">
              <button type="button" className="button button-primary" onClick={reportToOfficer}>Report this to an extension officer</button>
              {user.role === "farmer" && result.possible_causes[0] && !/cannot tell/i.test(result.possible_causes[0].name) && !shared && (
                <button type="button" className="button button-secondary" onClick={() => void shareOutbreak()}>{t("Tell the office other farmers may have this")}</button>
              )}
              <Link className="button button-secondary" to="/storage">Storage monitor</Link>
            </div>
            <Alert kind="success">{shared}</Alert>
          </div>
        )}
      </div>
    </section>
  );
}

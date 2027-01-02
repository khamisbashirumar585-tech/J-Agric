import { useState } from "react";
import { CheckCircle2, Sparkles, XCircle } from "lucide-react";
import { Alert, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";

type Test = { name: string; ok: boolean; ms: number; model_used: string; answer: string; problem: string; technical: string };
type PictureCheck = { ok: boolean; summary: string; image_provider: string; model: string; ms: number; problem: string; technical: string; preview: string };
type Check = {
  provider: string; model: string; fallback_model: string; key_present: boolean; key_name: string;
  image_provider: string; image_key_present: boolean; tests: Test[]; summary: string;
};

type VoiceCheck = { ok: boolean; summary: string; enabled: boolean; models: string[]; voice: string; model_used: string; ms: number; problem: string; technical: string; preview: string };
type ModelList = { ok: boolean; models: { name: string; kind: "text" | "picture" | "voice" }[]; current: string; fallback: string; image_model: string; problem: string; technical: string };

const yes = (value: boolean) => (value ? "Yes" : "No");

/** Stops waiting after a while, so the page never spins for ever (a sleeping or restarting free server can take a minute). */
function withLimit<T>(promise: Promise<T>, seconds: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = window.setTimeout(
      () => reject(new Error("The server did not answer in time. If it was asleep or restarting, wait a minute and tap the button again.")),
      seconds * 1000,
    );
    promise.then(
      (value) => { window.clearTimeout(timer); resolve(value); },
      (reason) => { window.clearTimeout(timer); reject(reason); },
    );
  });
}

export default function AiCheckPage() {
  const [result, setResult] = useState<Check | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [picture, setPicture] = useState<PictureCheck | null>(null);
  const [pictureLoading, setPictureLoading] = useState(false);
  const [pictureError, setPictureError] = useState("");
  const [voice, setVoice] = useState<VoiceCheck | null>(null);
  const [voiceLoading, setVoiceLoading] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const [models, setModels] = useState<ModelList | null>(null);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [modelsError, setModelsError] = useState("");

  async function loadModels() {
    setModelsLoading(true);
    setModelsError("");
    try {
      setModels(await withLimit(api.get<ModelList>("/ai/models"), 30));
    } catch (caught) {
      setModelsError(errorMessage(caught, "The model list could not be loaded."));
    } finally {
      setModelsLoading(false);
    }
  }

  async function run() {
    setLoading(true);
    setError("");
    try {
      setResult(await withLimit(api.post<Check>("/ai/check"), 70));
    } catch (caught) {
      setError(errorMessage(caught, "The check could not run."));
    } finally {
      setLoading(false);
    }
  }

  async function runPicture() {
    setPictureLoading(true);
    setPictureError("");
    try {
      setPicture(await withLimit(api.post<PictureCheck>("/ai/check-image"), 80));
    } catch (caught) {
      setPictureError(errorMessage(caught, "The picture test could not run."));
    } finally {
      setPictureLoading(false);
    }
  }

  async function runVoice() {
    setVoiceLoading(true);
    setVoiceError("");
    try {
      setVoice(await withLimit(api.post<VoiceCheck>("/ai/check-voice"), 70));
    } catch (caught) {
      setVoiceError(errorMessage(caught, "The voice test could not run."));
    } finally {
      setVoiceLoading(false);
    }
  }

  const allOk = result !== null && result.tests.length > 0 && result.tests.every((t) => t.ok);

  return (
    <section className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">AI check</p>
          <h1>Is the AI connected?</h1>
          <p className="muted">Sends two short test questions (English and Hausa) to your AI service with the key saved in Render. It takes up to 45 seconds. The key is never shown here.</p>
        </div>
      </div>

      <button type="button" className="button button-primary" onClick={() => void run()} disabled={loading}>
        <Sparkles size={18} /> {loading ? "Testing…" : result ? "Test again" : "Test the AI now"}
      </button>
      {loading && <Spinner />}
      <Alert kind="error">{error}</Alert>

      {result && (
        <>
          <Alert kind={allOk ? "success" : result.tests.some((t) => t.ok) ? "info" : "error"}>{result.summary}</Alert>
          <div className="table-card">
            <h2>Settings the server is using</h2>
            <dl className="detail-list">
              <div><dt>AI service</dt><dd>{result.provider}</dd></div>
              {result.model && <div><dt>Model</dt><dd>{result.model}{result.fallback_model ? ` (backup: ${result.fallback_model})` : ""}</dd></div>}
              {result.key_name && <div><dt>{result.key_name} saved</dt><dd>{yes(result.key_present)}</dd></div>}
              <div><dt>AI pictures</dt><dd>{result.image_provider === "none" ? "Off" : `${result.image_provider} (key saved: ${yes(result.image_key_present)})`}</dd></div>
            </dl>
          </div>
          {result.tests.map((test) => (
            <div className="table-card" key={test.name}>
              <h2 style={{ display: "flex", alignItems: "center", gap: 8 }}>
                {test.ok ? <CheckCircle2 size={20} color="#22c55e" aria-hidden /> : <XCircle size={20} color="#ef4444" aria-hidden />}
                {test.name}: {test.ok ? "worked" : "failed"} <small className="muted">({(test.ms / 1000).toFixed(1)} s{test.model_used ? `, ${test.model_used}` : ""})</small>
              </h2>
              {test.ok ? <p>{test.answer}</p> : (
                <>
                  <p>{test.problem}</p>
                  {test.technical && <p className="muted"><strong>Reason from the AI service:</strong> {test.technical}</p>}
                </>
              )}
            </div>
          ))}
          {!allOk && result.key_present && result.tests.length > 0 && (
            <div className="table-card">
              <h2>What to try</h2>
              <ul className="advice-list">
                <li className="advice-info">"API key not valid" or status 400/403: copy the key again from Google AI Studio into GEMINI_API_KEY in Render, with no spaces, then save.</li>
                <li className="advice-info">Status 404 or "model not found": set GEMINI_MODEL to a model your key can use. Tap "Show models my key can use" below to see the exact names.</li>
                <li className="advice-info">"ReadTimeout" (no answer in time): the model is slow. Set GEMINI_MODEL to a faster one, such as a "flash" or "flash-lite" model from the list below.</li>
                <li className="advice-info">Status 503 "high demand": Google's model is overloaded for a moment. The app already tries the backup models; if every one says 503, wait a minute and test again.</li>
                <li className="advice-info">Status 429: you have used your free allowance for now. Wait a few minutes, or enable billing in Google AI Studio.</li>
              </ul>
            </div>
          )}
        </>
      )}

      <div className="table-card">
        <h2>Models my key can use</h2>
        <p className="muted">Asks Google which models your key is allowed to use. Copy a name into GEMINI_MODEL (text), IMAGE_MODEL (pictures) or TTS_MODEL (voice) in Render.</p>
        <button type="button" className="button button-secondary" onClick={() => void loadModels()} disabled={modelsLoading}>
          <Sparkles size={18} /> {modelsLoading ? "Asking Google…" : models ? "Refresh the list" : "Show models my key can use"}
        </button>
        {modelsLoading && <Spinner />}
        <Alert kind="error">{modelsError}</Alert>
        {models && !models.ok && (
          <>
            <Alert kind="error">{models.problem}</Alert>
            {models.technical && <p className="muted"><strong>Reason:</strong> {models.technical}</p>}
          </>
        )}
        {models && models.ok && (
          <>
            {(["text", "picture", "voice"] as const).map((kind) => (
              <div key={kind}>
                <h3>{kind === "text" ? "For answers (GEMINI_MODEL)" : kind === "picture" ? "For pictures (IMAGE_MODEL)" : "For the voice (TTS_MODEL)"}</h3>
                {models.models.filter((m) => m.kind === kind).length === 0 ? <p className="muted">None listed for this key.</p> : (
                  <ul className="advice-list">
                    {models.models.filter((m) => m.kind === kind).map((m) => (
                      <li className="advice-info" key={m.name}><code>{m.name}</code></li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </>
        )}
      </div>

      <div className="table-card">
        <h2>AI pictures</h2>
        <p className="muted">Makes one small test picture. It can use a little of your image allowance.</p>
        <button type="button" className="button button-secondary" onClick={() => void runPicture()} disabled={pictureLoading}>
          <Sparkles size={18} /> {pictureLoading ? "Making a picture… up to a minute" : picture ? "Test AI picture again" : "Test AI picture"}
        </button>
        {pictureLoading && <Spinner />}
        <Alert kind="error">{pictureError}</Alert>
        {picture && (
          <>
            <Alert kind={picture.ok ? "success" : "error"}>{picture.summary}</Alert>
            {picture.ok && picture.preview && <img src={picture.preview} alt="Test picture made by the AI" style={{ width: "100%", maxWidth: 420, borderRadius: 16 }} />}
            {picture.ok && <small className="muted">{(picture.ms / 1000).toFixed(1)} s{picture.model ? `, ${picture.model}` : ""}</small>}
            {!picture.ok && picture.problem && <p>{picture.problem}</p>}
            {!picture.ok && picture.technical && <p className="muted"><strong>Reason from the image service:</strong> {picture.technical}</p>}
            {!picture.ok && /HTTP 401/.test(picture.technical) && (
              <ul className="advice-list">
                <li className="advice-info">The key was refused. In Render, check that the key saved for this service is the right one: an OpenAI key starts with <code>sk-</code>, a Google key starts with <code>AIza</code>. Copy it again with no spaces or quotes, save, and wait for the redeploy.</li>
                <li className="advice-info">If you meant to use Google for pictures, set IMAGE_PROVIDER to gemini instead.</li>
              </ul>
            )}
            {!picture.ok && /429|quota/i.test(picture.technical) && (
              <ul className="advice-list">
                <li className="advice-info">Google's free plan usually has no allowance for picture models. Turn on billing for your key in Google AI Studio (pictures cost a few cents each), then test again.</li>
                <li className="advice-info">Or set IMAGE_MODEL to a picture model from the list above that your key can use.</li>
                <li className="advice-info">Or use OpenAI for pictures: set IMAGE_PROVIDER to openai and add OPENAI_API_KEY.</li>
              </ul>
            )}
          </>
        )}
      </div>

      <div className="table-card">
        <h2>AI voice</h2>
        <p className="muted">Speaks one short Hausa sentence with Google's voice, so you can hear that Hausa read-aloud works. It uses a little of your Gemini allowance.</p>
        <button type="button" className="button button-secondary" onClick={() => void runVoice()} disabled={voiceLoading}>
          <Sparkles size={18} /> {voiceLoading ? "Making the voice… up to a minute" : voice ? "Test AI voice again" : "Test AI voice"}
        </button>
        {voiceLoading && <Spinner />}
        <Alert kind="error">{voiceError}</Alert>
        {voice && (
          <>
            <Alert kind={voice.ok ? "success" : "error"}>{voice.summary}</Alert>
            {voice.ok && voice.preview && <audio controls src={voice.preview} style={{ width: "100%", maxWidth: 420 }} />}
            {voice.ok && <small className="muted">{(voice.ms / 1000).toFixed(1)} s, {voice.model_used}, voice {voice.voice}</small>}
            {!voice.ok && voice.problem && <p>{voice.problem}</p>}
            {!voice.ok && voice.technical && <p className="muted"><strong>Reason from Google:</strong> {voice.technical}</p>}
            {!voice.ok && /404|not found/i.test(voice.technical) && (
              <ul className="advice-list">
                <li className="advice-info">Your key may not be allowed to use the voice models. Use “Show models my key can use” above, find a model with “tts” in its name, and set TTS_MODEL in Render to it.</li>
              </ul>
            )}
            {!voice.ok && /429|quota/i.test(voice.technical) && (
              <ul className="advice-list">
                <li className="advice-info">Google's free plan has a small allowance for voice. Turn on billing for your key in Google AI Studio, or wait and test again. Meanwhile read-aloud uses the phone's own voice.</li>
              </ul>
            )}
          </>
        )}
      </div>
    </section>
  );
}

import { useMemo, useState } from "react";
import { Alert, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { HAUSA } from "../lib/hausa";
import { useI18n } from "../lib/i18n";
import { useLoad } from "../lib/hooks";

type Row = { english: string; hausa: string; reviewed: boolean; updated_at: string | null };
type Rows = { rows: Row[]; reviewed: number };
type Filter = "todo" | "done" | "all";

const PAGE = 30;

function Line({ english, builtIn, saved, onChange }: { english: string; builtIn: string | undefined; saved: Row | undefined; onChange: () => void }) {
  const shown = saved?.hausa ?? builtIn ?? "";
  const [text, setText] = useState(shown);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const changed = text.trim() !== shown.trim();

  async function save(reviewed: boolean) {
    setBusy(true);
    setError("");
    try {
      await api.put("/i18n/hausa", { english, hausa: text, reviewed });
      onChange();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    if (!window.confirm("Go back to the text built into the app for this line?")) return;
    setBusy(true);
    setError("");
    try {
      await api.post("/i18n/hausa/remove", { english });
      setText(builtIn ?? "");
      onChange();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="hausa-line">
      <p className="hausa-english">{english}</p>
      <label>
        <span className="sr-only">Hausa text for: {english}</span>
        <textarea value={text} rows={Math.min(6, Math.max(2, Math.ceil(text.length / 60)))} onChange={(event) => setText(event.target.value)} lang="ha" />
      </label>
      <div className="hausa-actions">
        {saved?.reviewed && !changed ? <span className="hausa-badge">Checked</span> : <span className="hausa-badge todo">Not checked yet</span>}
        <button type="button" className="button button-secondary" disabled={busy || !text.trim()} onClick={() => save(true)}>
          {changed ? "Save my wording" : "This is correct"}
        </button>
        {saved && <button type="button" className="button button-secondary" disabled={busy} onClick={reset}>Use built-in text</button>}
      </div>
      {error && <Alert kind="error">{error}</Alert>}
    </li>
  );
}

export default function HausaReviewPage() {
  const { reloadWording } = useI18n();
  const { data, loading, error, reload } = useLoad<Rows>(() => api.get<Rows>("/i18n/hausa/rows"), []);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("todo");
  const [shownCount, setShownCount] = useState(PAGE);

  const saved = useMemo(() => new Map((data?.rows ?? []).map((row) => [row.english, row])), [data]);
  const keys = useMemo(() => Array.from(new Set([...Object.keys(HAUSA), ...saved.keys()])).sort((a, b) => a.localeCompare(b)), [saved]);
  const checked = keys.filter((key) => saved.get(key)?.reviewed).length;
  const needle = query.trim().toLowerCase();
  const list = keys.filter((key) => {
    const isChecked = Boolean(saved.get(key)?.reviewed);
    if (filter === "todo" && isChecked) return false;
    if (filter === "done" && !isChecked) return false;
    if (!needle) return true;
    return key.toLowerCase().includes(needle) || (saved.get(key)?.hausa ?? HAUSA[key] ?? "").toLowerCase().includes(needle);
  });

  function changed() {
    reload();
    reloadWording();
  }

  return (
    <section className="dashboard-page narrow" translate="no">
      <div className="dashboard-heading">
        <div>
          <h1>Hausa text review</h1>
          <p className="muted">
            The Hausa in the app was written by an AI. A Hausa speaker should read each line, fix what is wrong and press "This is correct".
            A saved line shows for everyone the next time they open the app.
          </p>
        </div>
      </div>
      <Alert kind="error">{error}</Alert>
      {loading && !data ? <Spinner text="Loading the lines…" /> : (
        <>
          <p className="hausa-progress" role="status">{checked} of {keys.length} lines checked by a Hausa speaker.</p>
          <div className="hausa-filters">
            <label>
              <span className="sr-only">Search</span>
              <input type="search" value={query} placeholder="Search English or Hausa" onChange={(event) => { setQuery(event.target.value); setShownCount(PAGE); }} />
            </label>
            <select aria-label="Show" value={filter} onChange={(event) => { setFilter(event.target.value as Filter); setShownCount(PAGE); }}>
              <option value="todo">Not checked yet</option>
              <option value="done">Checked</option>
              <option value="all">All lines</option>
            </select>
          </div>
          {list.length === 0 ? <p className="muted">No lines match.</p> : (
            <ul className="hausa-list">
              {list.slice(0, shownCount).map((key) => (
                <Line key={`${key}|${saved.get(key)?.hausa ?? ""}|${saved.get(key)?.reviewed ?? ""}`} english={key} builtIn={HAUSA[key]} saved={saved.get(key)} onChange={changed} />
              ))}
            </ul>
          )}
          {list.length > shownCount && (
            <button type="button" className="button button-secondary" onClick={() => setShownCount((n) => n + PAGE)}>Show more ({list.length - shownCount} left)</button>
          )}
        </>
      )}
    </section>
  );
}

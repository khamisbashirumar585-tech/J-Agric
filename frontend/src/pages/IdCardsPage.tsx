import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, IdCard, Printer } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import Avatar, { loadPhoto } from "../components/Avatar";
import FarmerIdCard from "../components/FarmerIdCard";
import { Alert, Pager, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { CardData, checkAddressText, qrImage, shortDate, verifyUrl } from "../lib/cards";
import { useLoad } from "../lib/hooks";

const LIMIT = 20;
const MAX_PRINT = 40; // keeps the page quick on a phone; print the rest in a second batch
type Sides = "both" | "front" | "back";

export default function IdCardsPage() {
  const [params] = useSearchParams();
  const [query, setQuery] = useState(params.get("q") ?? "");
  const [search, setSearch] = useState(params.get("q") ?? "");
  const [offset, setOffset] = useState(0);
  const list = useLoad(() => api.getPage<CardData>(`/identity/cards?limit=${LIMIT}&offset=${offset}${search ? `&q=${encodeURIComponent(search)}` : ""}`), [search, offset]);

  const [chosen, setChosen] = useState<Map<string, CardData>>(new Map());
  const [printing, setPrinting] = useState(false);
  const [sides, setSides] = useState<Sides>("both");
  const [light, setLight] = useState(false);
  const [qrs, setQrs] = useState<Record<string, string>>({});
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const cards = useMemo(() => Array.from(chosen.values()), [chosen]);
  const rows = list.data?.items ?? [];
  const allOnPage = rows.length > 0 && rows.every((row) => chosen.has(row.user_id));

  function toggle(row: CardData) {
    setError("");
    setChosen((current) => {
      const next = new Map(current);
      if (next.has(row.user_id)) next.delete(row.user_id);
      else if (next.size >= MAX_PRINT) setError(`You can print up to ${MAX_PRINT} cards at a time. Print these first, then choose more.`);
      else next.set(row.user_id, row);
      return next;
    });
  }

  function togglePage() {
    setError("");
    setChosen((current) => {
      const next = new Map(current);
      if (allOnPage) rows.forEach((row) => next.delete(row.user_id));
      else {
        for (const row of rows) {
          if (next.size >= MAX_PRINT) {
            setError(`You can print up to ${MAX_PRINT} cards at a time. Print these first, then choose more.`);
            break;
          }
          next.set(row.user_id, row);
        }
      }
      return next;
    });
  }

  function printOne(row: CardData) {
    setChosen(new Map([[row.user_id, row]]));
    setPrinting(true);
  }

  // Before the preview shows, fetch every photo and make every QR code so nothing is missing on paper.
  useEffect(() => {
    if (!printing) return;
    let alive = true;
    setReady(false);
    setError("");
    Promise.all([
      Promise.all(cards.map((card) => loadPhoto(card.user_id))),
      Promise.all(cards.map(async (card) => [card.farmer_number, await qrImage(verifyUrl(card.farmer_number))] as const)),
    ])
      .then(([, pairs]) => {
        if (!alive) return;
        setQrs(Object.fromEntries(pairs));
        setReady(true);
      })
      .catch((caught) => alive && setError(errorMessage(caught, "The cards could not be prepared.")));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [printing]);

  async function printNow() {
    setBusy(true);
    setError("");
    try {
      // Printing is written to the audit log first, so it is always clear who printed which cards.
      await api.post("/identity/cards/printed", { user_ids: cards.map((card) => card.user_id) });
      window.print();
    } catch (caught) {
      setError(errorMessage(caught, "The print could not be recorded. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  if (printing) {
    const noPhoto = cards.length;
    return (
      <section className="dashboard-page idc-page">
        <div className="idc-toolbar print-hide">
          <button type="button" className="button button-secondary" onClick={() => { setPrinting(false); setError(""); }}>
            <ArrowLeft size={17} aria-hidden="true" /> Back to the list
          </button>
          <label>Sides to print
            <select value={sides} onChange={(event) => setSides(event.target.value as Sides)}>
              <option value="both">Front and back</option>
              <option value="front">Front only</option>
              <option value="back">Back only</option>
            </select>
          </label>
          <label className="check-row">
            <input type="checkbox" checked={light} onChange={(event) => setLight(event.target.checked)} />
            <span>Light card (uses less ink)</span>
          </label>
          <button type="button" className="button button-primary" onClick={() => void printNow()} disabled={!ready || busy}>
            <Printer size={17} aria-hidden="true" /> {busy ? "Recording…" : `Print ${noPhoto} ${noPhoto === 1 ? "card" : "cards"}`}
          </button>
        </div>
        <div className="print-hide">
          <Alert kind="error">{error}</Alert>
          <p className="muted small">
            Cards are printed at bank-card size (85.6 × 54 mm). Front and back sit side by side: cut them out and stick or laminate them back to back.
            On an iPhone, tap Print, then pinch out on the preview to save it as a PDF to share or print elsewhere.
            In your print settings, switch on "Background graphics" if the card colours are missing.
          </p>
        </div>
        {!ready && !error && <Spinner text="Preparing the cards…" />}
        {ready && (
          <div className="idc-sheet" aria-label="Cards to print">
            {cards.flatMap((card) => {
              const address = checkAddressText();
              const out = [];
              if (sides !== "back") out.push(<FarmerIdCard key={`${card.user_id}-f`} data={card} side="front" light={light} />);
              if (sides !== "front") out.push(<FarmerIdCard key={`${card.user_id}-b`} data={card} side="back" light={light} qr={qrs[card.farmer_number]} checkAddress={address} />);
              return out;
            })}
          </div>
        )}
      </section>
    );
  }

  return (
    <section className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">Identity</p>
          <h1>Farmer ID cards</h1>
          <p className="muted">Only farmers whose NIN and photo have been verified can have a card. Choose farmers, then print. Each print is recorded.</p>
        </div>
      </div>

      <form className="filter-bar" onSubmit={(event) => { event.preventDefault(); setSearch(query.trim()); setOffset(0); }}>
        <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search name, phone or farmer number" aria-label="Search verified farmers" />
        <button className="button button-secondary" type="submit">Search</button>
      </form>

      <div className="table-card">
        {list.loading && <Spinner />}
        <Alert kind="error">{list.error}</Alert>
        {!list.loading && rows.length === 0 && !list.error && (
          <p className="muted">
            {search ? "No verified farmers match this search." : "No verified farmers yet."} Cards appear here after staff mark a farmer as verified in <Link to="/admin/verification">Verification</Link>.
          </p>
        )}
        {rows.length > 0 && (
          <>
            <label className="check-row idc-selectall">
              <input type="checkbox" checked={allOnPage} onChange={togglePage} />
              <span>Select everyone on this page</span>
            </label>
            <ul className="verify-list">
              {rows.map((row) => (
                <li key={row.user_id} className="verify-row">
                  <input type="checkbox" checked={chosen.has(row.user_id)} onChange={() => toggle(row)} aria-label={`Select ${row.full_name}`} />
                  <Avatar userId={row.user_id} name={row.full_name} size={48} />
                  <div className="verify-main">
                    <strong>{row.full_name}</strong>
                    <span className="muted">{row.farmer_number}</span>
                    <span className="muted">{row.lga_name}, {row.community}{row.verified_at ? ` · verified ${shortDate(row.verified_at)}` : ""}</span>
                  </div>
                  <button type="button" className="button button-secondary" onClick={() => printOne(row)}>
                    <IdCard size={16} aria-hidden="true" /> Card
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        {list.data && <Pager total={list.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />}
      </div>
      <Alert kind="error">{error}</Alert>

      {chosen.size > 0 && (
        <div className="idc-bar">
          <span><strong>{chosen.size}</strong> selected</span>
          <button type="button" className="button button-secondary" onClick={() => setChosen(new Map())}>Clear</button>
          <button type="button" className="button button-primary" onClick={() => setPrinting(true)}>
            <Printer size={17} aria-hidden="true" /> Preview and print
          </button>
        </div>
      )}
    </section>
  );
}

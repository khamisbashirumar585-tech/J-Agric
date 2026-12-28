import { useCallback, useState } from "react";
import { BadgeCheck, Eye, IdCard, MapPin, ShieldAlert } from "lucide-react";
import { Link } from "react-router-dom";
import Avatar, { forgetPhoto } from "../components/Avatar";
import { Alert, Modal, Pager, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useLoad } from "../lib/hooks";

type Row = {
  user_id: string;
  farmer_number: string;
  full_name: string;
  phone: string;
  lga_name: string;
  community: string;
  status: "missing" | "pending" | "verified" | "rejected";
  nin_masked: string | null;
  review_note: string | null;
  submitted_at: string | null;
};
type Place = { latitude: number; longitude: number; accuracy_m: number | null; updated_at: string | null };
type Detail = Row & { nin: string; face_score: number | null; location: Place | null };

const TABS: { key: string; label: string }[] = [
  { key: "pending", label: "Waiting for review" },
  { key: "verified", label: "Verified" },
  { key: "rejected", label: "Sent back" },
  { key: "missing", label: "Not submitted" },
  { key: "all", label: "All farmers" },
];
const LIMIT = 20;

const STATUS_TEXT: Record<string, string> = { pending: "Waiting", verified: "Verified", rejected: "Sent back", missing: "Not submitted" };

export default function VerificationPage() {
  const [tab, setTab] = useState("pending");
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const list = useLoad(() => api.getPage<Row>(`/identity/review?status=${tab}&limit=${LIMIT}&offset=${offset}${search ? `&q=${encodeURIComponent(search)}` : ""}`), [tab, search, offset]);

  const [open, setOpen] = useState<Row | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const close = useCallback(() => {
    setOpen(null);
    setDetail(null);
    setRejecting(false);
    setNote("");
    setError("");
  }, []);

  async function showNin(row: Row) {
    setError("");
    try {
      setDetail(await api.get<Detail>(`/identity/review/${row.user_id}`));
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  async function decide(decision: "verified" | "rejected") {
    if (!open) return;
    setBusy(true);
    setError("");
    try {
      await api.post(`/identity/review/${open.user_id}/decision`, { decision, note });
      forgetPhoto(open.user_id);
      close();
      list.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">Identity</p>
          <h1>Farmer verification</h1>
          <p className="muted">Check each farmer's NIN and photo. Open a farmer to see the photo and, if you need it, the full NIN. Every time a full NIN is shown, it is logged.</p>
        </div>
      </div>

      <div className="tab-row" role="tablist" aria-label="Verification status">
        {TABS.map((item) => (
          <button key={item.key} type="button" role="tab" aria-selected={tab === item.key} className={`tab-button${tab === item.key ? " is-active" : ""}`} onClick={() => { setTab(item.key); setOffset(0); }}>
            {item.label}
          </button>
        ))}
      </div>

      <form className="filter-bar" onSubmit={(event) => { event.preventDefault(); setSearch(query.trim()); setOffset(0); }}>
        <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search name, phone or farmer number" aria-label="Search farmers" />
        <button className="button button-secondary" type="submit">Search</button>
      </form>

      <div className="table-card">
        {list.loading && <Spinner />}
        <Alert kind="error">{list.error}</Alert>
        {!list.loading && list.data && list.data.items.length === 0 && <p className="muted">No farmers here.</p>}
        {list.data && list.data.items.length > 0 && (
          <ul className="verify-list">
            {list.data.items.map((row) => (
              <li key={row.user_id} className="verify-row">
                <Avatar userId={row.status === "missing" ? null : row.user_id} name={row.full_name} size={48} />
                <div className="verify-main">
                  <strong>{row.full_name}</strong>
                  <span className="muted">{row.farmer_number} · {row.phone}</span>
                  <span className="muted">{row.lga_name}, {row.community}</span>
                </div>
                <span className={`id-pill id-${row.status}`}>{STATUS_TEXT[row.status]}</span>
                {row.status !== "missing" && <button type="button" className="button button-secondary" onClick={() => setOpen(row)}>Review</button>}
              </li>
            ))}
          </ul>
        )}
        {list.data && <Pager total={list.data.total} limit={LIMIT} offset={offset} onChange={setOffset} />}
      </div>

      {open && (
        <Modal title={`Review ${open.full_name}`} onClose={close}>
          <div className="verify-detail">
            <Avatar userId={open.user_id} name={open.full_name} size={220} square />
            <dl className="case-grid">
              <div><dt>Farmer ID</dt><dd>{open.farmer_number}</dd></div>
              <div><dt>Phone</dt><dd>{open.phone}</dd></div>
              <div><dt>Local Government</dt><dd>{open.lga_name}</dd></div>
              <div><dt>Status</dt><dd><span className={`id-pill id-${open.status}`}>{STATUS_TEXT[open.status]}</span></dd></div>
              <div><dt>NIN</dt><dd>{detail ? <strong className="nin-full">{detail.nin}</strong> : open.nin_masked}</dd></div>
              {detail?.face_score != null && <div><dt>Face check score</dt><dd>{detail.face_score}</dd></div>}
              {detail && (
                <div>
                  <dt>Last shared location</dt>
                  <dd>
                    {detail.location ? (
                      <>
                        <a href={`https://www.google.com/maps?q=${detail.location.latitude},${detail.location.longitude}`} target="_blank" rel="noopener noreferrer">
                          <MapPin size={14} aria-hidden="true" /> {detail.location.latitude.toFixed(4)}, {detail.location.longitude.toFixed(4)}
                        </a>
                        {detail.location.updated_at && <span className="muted"> · {new Date(detail.location.updated_at).toLocaleString()}</span>}
                      </>
                    ) : "Not shared yet"}
                  </dd>
                </div>
              )}
            </dl>
            {open.review_note && <p className="muted">Note: {open.review_note}</p>}
            {!detail && (
              <button type="button" className="button button-secondary" onClick={() => void showNin(open)}>
                <Eye size={16} aria-hidden="true" /> Show full NIN and location
              </button>
            )}
            {open.status === "verified" && (
              <Link className="button button-secondary" to={`/admin/id-cards?q=${encodeURIComponent(open.farmer_number)}`}>
                <IdCard size={16} aria-hidden="true" /> Print ID card
              </Link>
            )}
            <p className="muted small">Check the NIN against the NIMC record yourself (for example with your office's NIMC access), and that the photo is of the same person as the one registering. The app checks only that the photo shows one clear face.</p>

            {rejecting && (
              <label>Reason (the farmer will see this)
                <textarea value={note} onChange={(event) => setNote(event.target.value)} rows={3} maxLength={500} placeholder="For example: The NIN does not match your name." />
              </label>
            )}
            <Alert kind="error">{error}</Alert>
            <div className="verify-actions">
              {!rejecting ? (
                <>
                  <button type="button" className="button button-primary" disabled={busy} onClick={() => void decide("verified")}><BadgeCheck size={17} aria-hidden="true" /> Mark as verified</button>
                  <button type="button" className="button button-secondary" disabled={busy} onClick={() => setRejecting(true)}><ShieldAlert size={17} aria-hidden="true" /> Send back</button>
                </>
              ) : (
                <>
                  <button type="button" className="button button-primary" disabled={busy || note.trim().length < 3} onClick={() => void decide("rejected")}>Send back with this reason</button>
                  <button type="button" className="button button-secondary" disabled={busy} onClick={() => setRejecting(false)}>Cancel</button>
                </>
              )}
            </div>
          </div>
        </Modal>
      )}
    </section>
  );
}

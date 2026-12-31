import { Download, Printer } from "lucide-react";
import { useState } from "react";
import { Alert, Spinner } from "../components/ui";
import { api, downloadFile, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLgas } from "../lib/hooks";

type Section = { key: string; title: string; note?: string; columns: string[]; rows: (string | number)[][] };
type Report = {
  title: string; area: string; period: { from: string | null; to: string | null }; generated_at: string;
  headline: { label: string; value: string | number }[]; sections: Section[]; notes: string[];
};

const iso = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

function preset(name: string): { from: string; to: string } {
  const today = new Date();
  if (name === "month") return { from: iso(new Date(today.getFullYear(), today.getMonth(), 1)), to: iso(today) };
  if (name === "quarter") return { from: iso(new Date(today.getFullYear(), today.getMonth() - 2, 1)), to: iso(today) };
  if (name === "year") return { from: iso(new Date(today.getFullYear(), 0, 1)), to: iso(today) };
  return { from: "", to: "" };
}

const longDate = (value: string | null) => (value ? new Date(`${value}T00:00:00`).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" }) : "");

export default function MinistryReportPage() {
  const { user } = useAuth();
  const { lgas } = useLgas();
  const stateLevel = user?.role === "state_admin" || user?.role === "super_admin";
  const [range, setRange] = useState("quarter");
  const [dates, setDates] = useState(preset("quarter"));
  const [area, setArea] = useState("");
  const [report, setReport] = useState<Report | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function query() {
    const params = new URLSearchParams();
    if (dates.from) params.set("date_from", dates.from);
    if (dates.to) params.set("date_to", dates.to);
    if (stateLevel && area) params.set("lga_id", area);
    const text = params.toString();
    return text ? `?${text}` : "";
  }

  async function run() {
    setBusy(true);
    setError("");
    try {
      setReport(await api.get<Report>(`/reports/ministry${query()}`));
    } catch (caught) {
      setReport(null);
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function pick(value: string) {
    setRange(value);
    if (value !== "custom") setDates(preset(value));
  }

  const period = report
    ? report.period.from || report.period.to
      ? `${report.period.from ? longDate(report.period.from) : "The start"} to ${report.period.to ? longDate(report.period.to) : "today"}`
      : "All time"
    : "";

  return (
    <section className="dashboard-page report-page">
      <div className="dashboard-heading print-hide">
        <div>
          <h1>Ministry report</h1>
          <p className="muted">Totals for a period, by local government area. Print it or save it as a PDF, or download the tables for a spreadsheet.</p>
        </div>
      </div>

      <form className="table-card form-grid print-hide" onSubmit={(event) => { event.preventDefault(); void run(); }}>
        <label>Period
          <select value={range} onChange={(event) => pick(event.target.value)}>
            <option value="month">This month</option>
            <option value="quarter">Last 3 months</option>
            <option value="year">This year</option>
            <option value="all">All time</option>
            <option value="custom">Choose dates</option>
          </select>
        </label>
        {stateLevel && (
          <label>Area
            <select value={area} onChange={(event) => setArea(event.target.value)}>
              <option value="">All of Jigawa State</option>
              {lgas.map((lga) => <option key={lga.id} value={lga.id}>{lga.name}</option>)}
            </select>
          </label>
        )}
        {range === "custom" && (
          <>
            <label>From<input type="date" value={dates.from} max={dates.to || undefined} onChange={(event) => setDates({ ...dates, from: event.target.value })} /></label>
            <label>To<input type="date" value={dates.to} min={dates.from || undefined} onChange={(event) => setDates({ ...dates, to: event.target.value })} /></label>
          </>
        )}
        <div className="full-width form-actions">
          <button className="button button-primary" disabled={busy}>{busy ? "Preparing…" : "Show report"}</button>
          {report && <button type="button" className="button button-secondary" onClick={() => window.print()}><Printer size={17} aria-hidden="true" /> Print or save as PDF</button>}
          {report && <button type="button" className="button button-secondary" onClick={() => void downloadFile(`/reports/ministry.csv${query()}`, "jagric-ministry-report.csv").catch((caught) => setError(errorMessage(caught)))}><Download size={17} aria-hidden="true" /> Download for spreadsheet</button>}
        </div>
      </form>

      <Alert kind="error">{error}</Alert>
      {busy && <Spinner />}

      {report && (
        <article className="report-sheet">
          <header className="report-head">
            <p className="report-org">Jigawa State · J-AGRIC AI</p>
            <h2>{report.title}</h2>
            <dl>
              <div><dt>Area</dt><dd>{report.area}</dd></div>
              <div><dt>Period</dt><dd>{period}</dd></div>
              <div><dt>Prepared</dt><dd>{new Date(report.generated_at).toLocaleString()}</dd></div>
            </dl>
          </header>

          <div className="report-headline">
            {report.headline.map((item) => (
              <div key={item.label}><strong>{item.value}</strong><span>{item.label}</span></div>
            ))}
          </div>

          {report.sections.map((section) => (
            <section className="report-section" key={section.key}>
              <h3>{section.title}</h3>
              {section.note && <p className="muted">{section.note}</p>}
              {section.rows.length === 0 ? (
                <p className="muted">Nothing recorded for this period.</p>
              ) : (
                <div className="report-table-wrap">
                  <table className="report-table">
                    <thead><tr>{section.columns.map((column, index) => <th key={column} className={index ? "num" : ""}>{column}</th>)}</tr></thead>
                    <tbody>
                      {section.rows.map((row, index) => (
                        <tr key={index}>{row.map((cell, i) => <td key={i} className={i && typeof cell === "number" ? "num" : ""}>{cell}</td>)}</tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          ))}

          <footer className="report-notes">
            {report.notes.map((note) => <p key={note}>{note}</p>)}
          </footer>
        </article>
      )}
    </section>
  );
}

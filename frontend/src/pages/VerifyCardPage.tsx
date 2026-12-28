import { BadgeCheck, ShieldAlert, Sprout } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { Spinner } from "../components/ui";
import { api } from "../lib/api";
import { shortDate } from "../lib/cards";
import { useLoad } from "../lib/hooks";

type Check = { valid: boolean; farmer_number?: string; name?: string; lga_name?: string; verified_at?: string | null; note?: string };

/** The page a card's QR code opens. Anyone can see it; it shows a short name and the LGA, nothing else. */
export default function VerifyCardPage() {
  const { number = "" } = useParams();
  const check = useLoad(() => api.publicGet<Check>(`/identity/card/${encodeURIComponent(number)}`), [number]);

  return (
    <section className="notice-page">
      <div className="notice-card verify-card">
        <span className="stage-icon"><Sprout size={26} aria-hidden="true" /></span>
        <p className="eyebrow">J-AGRIC AI farmer card</p>
        {check.loading && <Spinner text="Checking this card…" />}
        {check.error && <p role="alert">{check.error}</p>}
        {check.data?.valid && (
          <>
            <h1 className="verify-ok"><BadgeCheck size={28} aria-hidden="true" /> This card is valid</h1>
            <dl className="case-grid">
              <div><dt>Name</dt><dd>{check.data.name}</dd></div>
              <div><dt>Card number</dt><dd>{check.data.farmer_number}</dd></div>
              <div><dt>Local Government</dt><dd>{check.data.lga_name}</dd></div>
              {check.data.verified_at && <div><dt>Identity verified</dt><dd>{shortDate(check.data.verified_at)}</dd></div>}
            </dl>
            <p className="muted">Compare the name and photo on the card with the person in front of you. {check.data.note}</p>
          </>
        )}
        {check.data && !check.data.valid && (
          <>
            <h1 className="verify-bad"><ShieldAlert size={28} aria-hidden="true" /> This card could not be confirmed</h1>
            <p>The card number is not recognised, or the farmer's identity is not currently verified. Do not rely on this card.</p>
          </>
        )}
        <Link className="button button-secondary" to="/">Go to J-AGRIC AI</Link>
      </div>
    </section>
  );
}

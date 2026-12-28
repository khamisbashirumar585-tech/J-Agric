import { BadgeCheck, Sprout } from "lucide-react";
import { AGRI_SYMBOLS } from "./AgriBackdrop";
import { peekPhoto } from "./Avatar";
import { CardData, shortDate } from "../lib/cards";

type Tone = "gold" | "leaf" | "sky" | "clay";
type Art = { icon: keyof typeof AGRI_SYMBOLS; x: number; y: number; size: number; r: number; tone: Tone; dx: number; dy: number; dur: number };

// The same tools and colours as the moving app backdrop, laid out so the middle stays quiet for text.
const FRONT_ART: Art[] = [
  { icon: "hoe", x: 66, y: -6, size: 24, r: 14, tone: "gold", dx: 1.2, dy: 1.6, dur: 9 },
  { icon: "bag", x: 84, y: 28, size: 26, r: -8, tone: "leaf", dx: -1, dy: 1.4, dur: 11 },
  { icon: "tractor", x: 60, y: 62, size: 30, r: 0, tone: "gold", dx: -1.4, dy: -1, dur: 12 },
  { icon: "drop", x: 90, y: 68, size: 13, r: 0, tone: "sky", dx: 0.6, dy: -1.6, dur: 8 },
  { icon: "wheat", x: -4, y: 56, size: 26, r: -10, tone: "gold", dx: 1.2, dy: -1.2, dur: 10 },
  { icon: "seeds", x: 38, y: 74, size: 16, r: 20, tone: "leaf", dx: 1, dy: 1, dur: 13 },
  { icon: "sprout", x: 44, y: -6, size: 17, r: -6, tone: "leaf", dx: 1.2, dy: 1, dur: 9 },
  { icon: "corn", x: 76, y: 44, size: 20, r: 12, tone: "clay", dx: -1, dy: 1.2, dur: 11 },
];
const BACK_ART: Art[] = [
  { icon: "shovel", x: -3, y: 10, size: 26, r: 18, tone: "gold", dx: 1.2, dy: 1.4, dur: 10 },
  { icon: "packet", x: 36, y: 62, size: 22, r: -8, tone: "sky", dx: 1.4, dy: -1, dur: 12 },
  { icon: "sickle", x: 88, y: 60, size: 24, r: -16, tone: "clay", dx: -1, dy: -1.2, dur: 11 },
  { icon: "can", x: 4, y: 64, size: 22, r: -6, tone: "sky", dx: 1, dy: -1.2, dur: 9 },
  { icon: "onion", x: 50, y: -5, size: 16, r: 10, tone: "clay", dx: 1.2, dy: 1.2, dur: 13 },
  { icon: "wheat", x: 78, y: -4, size: 22, r: 8, tone: "gold", dx: -1, dy: 1.4, dur: 10 },
  { icon: "peanut", x: 24, y: 72, size: 13, r: 0, tone: "leaf", dx: 1, dy: -1, dur: 8 },
];

function CardArt({ items }: { items: Art[] }) {
  return (
    <div className="idc-art" aria-hidden="true">
      {items.map((item, index) => (
        <span
          key={`${item.icon}-${index}`}
          className={`tone-${item.tone}`}
          style={{
            left: `${item.x}%`,
            top: `${item.y}%`,
            width: `${item.size}%`,
            aspectRatio: "1",
            ["--r" as string]: `${item.r}deg`,
            ["--dx" as string]: `${item.dx}mm`,
            ["--dy" as string]: `${item.dy}mm`,
            ["--dur" as string]: `${item.dur}s`,
            ["--delay" as string]: `${-index * 1.3}s`,
          }}
        >
          <svg viewBox="0 0 64 64" focusable="false">{AGRI_SYMBOLS[item.icon]}</svg>
        </span>
      ))}
    </div>
  );
}

type Props = {
  data: CardData;
  side: "front" | "back";
  light?: boolean;
  /** Picture address of the QR code (back only). */
  qr?: string | null;
  /** The address the QR code opens, shown in words as well. */
  checkAddress?: string;
};

/**
 * A farmer ID card at real size (85.6 x 54 mm, the standard bank-card size). It uses the app's own colours and
 * the same farm-tool artwork as the moving background. It is a J-AGRIC AI platform card, not a government ID,
 * and says so on the back.
 */
export default function FarmerIdCard({ data, side, light = false, qr = null, checkAddress = "" }: Props) {
  const photo = peekPhoto(data.user_id);
  return (
    <article className={`idc idc-${side}${light ? " is-light" : ""}`} aria-label={`${side === "front" ? "Front" : "Back"} of the farmer ID card for ${data.full_name}`}>
      <div className="idc-glow" aria-hidden="true" />
      <CardArt items={side === "front" ? FRONT_ART : BACK_ART} />

      <header className="idc-head">
        <span className="idc-brand">
          <span className="idc-mark" aria-hidden="true"><Sprout size="100%" strokeWidth={2.2} /></span>
          <span>
            <strong>J-AGRIC AI</strong>
            <small>Jigawa State farmer ID</small>
          </span>
        </span>
        {side === "front" && (
          <span className="idc-verified"><BadgeCheck size="1.1em" aria-hidden="true" /> Verified</span>
        )}
      </header>

      {side === "front" ? (
        <div className="idc-body">
          <div className="idc-photo">
            {photo ? <img src={photo} alt={`Photo of ${data.full_name}`} decoding="sync" /> : <span aria-hidden="true">{data.full_name.trim().charAt(0).toUpperCase()}</span>}
          </div>
          <div className="idc-info">
            <h3 className="idc-name">{data.full_name}</h3>
            <p className="idc-number">{data.farmer_number}</p>
            <p className="idc-line">{data.lga_name} LGA</p>
            <p className="idc-line">{data.community}, {data.ward_name} ward</p>
            <p className="idc-small">NIN {data.nin_masked}</p>
            {data.verified_at && <p className="idc-small">Verified {shortDate(data.verified_at)}</p>}
          </div>
        </div>
      ) : (
        <div className="idc-body idc-back-body">
          <div className="idc-info">
            <p className="idc-line"><strong>Check this card</strong></p>
            <p className="idc-small">Scan the code, or open <span className="idc-address">{checkAddress}</span> and type the card number.</p>
            <p className="idc-small idc-note">A J-AGRIC AI platform card. It is not a government identity document and does not replace a NIN slip.</p>
            <p className="idc-small">If found, return it to the agricultural office of {data.lga_name} Local Government.</p>
          </div>
          <div className="idc-qr">
            {qr ? <img src={qr} alt={`QR code that checks card ${data.farmer_number}`} /> : null}
            <span>{data.farmer_number}</span>
          </div>
        </div>
      )}
    </article>
  );
}

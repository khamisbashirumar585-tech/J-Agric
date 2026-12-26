import type { ReactNode } from "react";

type Dims = Record<string, number | string>;

const GREEN = "#1f6631";
const LIGHT = "#e8f3ea";
const WOOD = "#b98a4e";
const METAL = "#9aa7a0";
const SOIL = "#d9c9a8";
const WATER = "#7fb6d9";

function Label({ x, y, children, anchor = "middle" }: { x: number; y: number; children: ReactNode; anchor?: "start" | "middle" | "end" }) {
  return <text x={x} y={y} textAnchor={anchor} fontSize="11" fill="#355640" fontWeight={700}>{children}</text>;
}

function Dimension({ x1, y1, x2, y2, text, tx, ty }: { x1: number; y1: number; x2: number; y2: number; text: string; tx: number; ty: number }) {
  return (
    <g stroke="#6b7f70" strokeWidth="1" fill="none">
      <line x1={x1} y1={y1} x2={x2} y2={y2} markerStart="url(#tick)" markerEnd="url(#tick)" />
      <text x={tx} y={ty} fontSize="11" fill="#355640" stroke="none" textAnchor="middle" fontWeight={700}>{text}</text>
    </g>
  );
}

function Ground() {
  return <rect x="0" y="168" width="320" height="32" fill={SOIL} />;
}

/** A simple parametric drawing of each recommended storage type, labelled with the calculated sizes. */
export default function StorageDiagram({ type, dims, title }: { type: string; dims: Dims; title: string }) {
  let body: ReactNode;
  switch (type) {
    case "metal_silo": {
      const count = Number(dims.silos) || 1;
      body = (
        <>
          <rect x="105" y="118" width="110" height="8" fill={WOOD} />
          <rect x="115" y="126" width="12" height="42" fill="#8f949b" />
          <rect x="193" y="126" width="12" height="42" fill="#8f949b" />
          <rect x="110" y="40" width="100" height="78" rx="4" fill={METAL} stroke="#5d6b64" />
          <polygon points="110,40 160,14 210,40" fill="#7d8a84" stroke="#5d6b64" />
          <rect x="152" y="8" width="16" height="8" fill="#5d6b64" />
          <rect x="188" y="98" width="14" height="20" fill="#7d8a84" stroke="#5d6b64" />
          <rect x="120" y="60" width="80" height="50" fill="#e9c46a" opacity="0.55" />
          <Dimension x1={226} y1={40} x2={226} y2={118} text={`${dims.height_m} m`} tx={258} ty={82} />
          <Dimension x1={110} y1={134} x2={210} y2={134} text={`${dims.diameter_m} m`} tx={160} ty={150} />
          <Label x={160} y={190}>{count > 1 ? `${count} silos of this size` : "1 silo"}</Label>
        </>
      );
      break;
    }
    case "raised_granary": {
      body = (
        <>
          {[118, 146, 174, 202].map((x) => (
            <g key={x}>
              <rect x={x - 5} y="132" width="10" height="36" fill="#8f949b" />
              <rect x={x - 11} y="130" width="22" height="4" fill="#5d6b64" />
            </g>
          ))}
          <rect x="100" y="120" width="120" height="10" fill={WOOD} />
          <rect x="108" y="56" width="104" height="64" fill="#cfa77a" stroke="#8a6a44" />
          <polygon points="92,58 160,18 228,58" fill="#a3562f" stroke="#7a3d1c" />
          <rect x="146" y="80" width="26" height="40" fill="#8a6a44" />
          <Dimension x1={240} y1={56} x2={240} y2={120} text={`${dims.height_m} m`} tx={272} ty={90} />
          <Dimension x1={108} y1={146} x2={212} y2={146} text={`${dims.diameter_m} m wide`} tx={160} ty={162} />
          <Label x={160} y={190}>Platform {dims.platform_height_m} m, rat guards on posts</Label>
        </>
      );
      break;
    }
    case "hermetic_bags": {
      const bags = Number(dims.bags_100kg) || 0;
      const layers = Math.min(Number(dims.stack_height_bags) || 5, 5);
      body = (
        <>
          <rect x="70" y="150" width="180" height="10" fill={WOOD} />
          <rect x="80" y="160" width="14" height="8" fill={WOOD} />
          <rect x="226" y="160" width="14" height="8" fill={WOOD} />
          {Array.from({ length: layers }).map((_, row) =>
            [0, 1, 2].map((col) => (
              <rect key={`${row}-${col}`} x={86 + col * 52 + (row % 2) * 12} y={150 - (row + 1) * 20} width="48" height="18" rx="6" fill="#e7e1cf" stroke={GREEN} strokeWidth="1.2" />
            ))
          )}
          <Label x={160} y={30}>Airtight bags: {bags} × 100 kg</Label>
          <Label x={160} y={190}>On pallets, {dims.stack_height_bags} bags high, away from walls</Label>
        </>
      );
      break;
    }
    case "ventilated_store":
    case "rack_shed": {
      const rack = type === "rack_shed";
      body = (
        <>
          <polygon points="50,60 160,24 270,60" fill="#a3562f" stroke="#7a3d1c" />
          {rack ? (
            <>
              <rect x="60" y="60" width="6" height="108" fill="#8a6a44" />
              <rect x="254" y="60" width="6" height="108" fill="#8a6a44" />
              {[84, 112, 140].map((y) => (
                <g key={y}>
                  <rect x="66" y={y} width="188" height="5" fill={WOOD} />
                  {Array.from({ length: 9 }).map((_, i) => <circle key={i} cx={80 + i * 20} cy={y - 6} r="7" fill="#c98f5c" stroke="#8a5a2f" />)}
                </g>
              ))}
              <Label x={160} y={190}>{dims.layers} layers, {dims.layer_spacing_m} m apart, open sides</Label>
            </>
          ) : (
            <>
              <rect x="60" y="60" width="200" height="108" fill="#f1ece0" stroke="#8a6a44" />
              {[84, 112, 140].map((x, i) => <rect key={i} x={72 + i * 52} y="68" width="30" height="8" fill="#6b8f71" />)}
              <rect x="230" y="104" width="22" height="64" fill="#8a6a44" />
              {[0, 1].map((r) => [0, 1, 2].map((c) => <rect key={`${r}${c}`} x={78 + c * 46} y={150 - r * 20} width="40" height="18" rx="5" fill="#e7e1cf" stroke={GREEN} />))}
              <Label x={160} y={190}>About {dims.approx_length_m} m × {dims.approx_width_m} m, screened vents high up</Label>
            </>
          )}
        </>
      );
      break;
    }
    case "evaporative_cooler": {
      body = (
        <>
          <polygon points="60,64 160,34 260,64" fill="#a3562f" stroke="#7a3d1c" opacity="0.9" />
          <rect x="70" y="100" width="180" height="68" fill="#b98a6a" stroke="#7a4f33" />
          <rect x="80" y="108" width="160" height="52" fill="#f4efe6" />
          <rect x="70" y="100" width="10" height="68" fill={WATER} opacity="0.8" />
          <rect x="240" y="100" width="10" height="68" fill={WATER} opacity="0.8" />
          <rect x="70" y="90" width="180" height="10" fill="#cdb98c" />
          {[96, 126, 156, 186].map((x) => <rect key={x} x={x} y="128" width="22" height="24" fill="#c98f5c" stroke="#8a5a2f" />)}
          <Label x={160} y={86}>Wet sand between two brick walls ({dims.sand_gap_cm} cm)</Label>
          <Label x={160} y={190}>{dims.chambers} chamber{Number(dims.chambers) > 1 ? "s" : ""}, {dims.inner_length_m} × {dims.inner_width_m} m inside</Label>
        </>
      );
      break;
    }
    default: {
      body = (
        <>
          <rect x="60" y="70" width="190" height="98" fill="#eef5f8" stroke="#5d7d8c" />
          <rect x="60" y="62" width="190" height="8" fill="#5d7d8c" />
          <rect x="258" y="92" width="36" height="22" fill="#7fb6d9" stroke="#5d7d8c" />
          <rect x="262" y="40" width="48" height="6" fill="#274c77" transform="rotate(-18 286 43)" />
          <rect x="70" y="150" width="170" height="6" fill={WOOD} />
          {[0, 1, 2, 3].map((i) => <rect key={i} x={80 + i * 40} y="128" width="34" height="22" fill="#d9c9a8" stroke="#8a6a44" />)}
          <Label x={160} y={190}>{dims.floor_area_m2} m² insulated room, {dims.height_m} m high</Label>
        </>
      );
    }
  }
  return (
    <svg viewBox="0 0 320 200" role="img" aria-label={`Drawing of ${title}`} className="storage-diagram">
      <defs>
        <marker id="tick" markerWidth="6" markerHeight="6" refX="3" refY="3" orient="auto"><path d="M0,3 L6,3" stroke="#6b7f70" /></marker>
      </defs>
      <rect width="320" height="200" fill={LIGHT} />
      <Ground />
      {body}
    </svg>
  );
}

import { memo, useEffect, useRef } from "react";

/**
 * Animated farm-supplies backdrop: hoes, shovels, seed packets, fertiliser sacks, grain and
 * other tools slowly drifting behind the whole app. Pure CSS transforms (cheap on phones), paused
 * when the tab is hidden and switched off for people who ask for reduced motion.
 */

const SYMBOLS: Record<string, JSX.Element> = {
  hoe: (
    <>
      <path d="M9 59 41 19" />
      <path d="M31 13 53 8c5 7 5 15 0 22l-10 1z" className="fill" />
      <path d="M38 17l-3 8" />
    </>
  ),
  shovel: (
    <>
      <path d="M32 6v30" />
      <path d="M24 6h16" />
      <path d="M22 36h20v8c0 9-4 15-10 17-6-2-10-8-10-17z" className="fill" />
      <path d="M32 40v16" />
    </>
  ),
  sickle: (
    <>
      <path d="m8 57 13-13" strokeWidth="5" />
      <path d="M21 44C8 30 15 11 39 7c7-1 13 1 16 6-12-1-22 6-24 21-1 6-4 9-10 10z" className="fill" />
    </>
  ),
  can: (
    <>
      <path d="M15 28h27v22c0 3-2 5-5 5H20c-3 0-5-2-5-5z" className="fill" />
      <path d="M42 36 56 22M42 46l14-18" />
      <path d="M54 18l8 8" strokeWidth="4" />
      <path d="M22 28c1-10 12-10 13 0" />
      <path d="M15 32c-8 0-9 14 0 14" />
      <path d="M60 10v3M54 8l1 3M62 18h2" strokeWidth="2" />
    </>
  ),
  packet: (
    <>
      <path d="M16 10h32v48H16z" className="fill" />
      <path d="M16 10l4-4h24l4 4M16 16h32" />
      <path d="M32 47V34M32 40c-7 0-8-7-8-9 6 0 8 4 8 9ZM32 37c6 0 8-5 8-8-6 0-8 4-8 8Z" />
      <path d="M22 52h20" />
    </>
  ),
  bag: (
    <>
      <path d="M17 14c10-5 20-5 30 0l4 9c3 11 3 22 1 32-1 4-4 5-8 5H20c-4 0-7-1-8-5-2-10-2-21 1-32z" className="fill" />
      <path d="M19 15h26" />
      <rect x="22" y="28" width="20" height="17" rx="3" />
      <path d="M28 40c-1-6 3-9 9-8 0 6-3 9-9 8zM28 40l5-5" />
      <circle cx="26" cy="52" r="1.2" className="dot" />
      <circle cx="33" cy="51" r="1.2" className="dot" />
      <circle cx="39" cy="52" r="1.2" className="dot" />
    </>
  ),
  wheat: (
    <>
      <path d="M32 62V20" />
      <path d="M32 8c-3 3-3 8 0 11 3-3 3-8 0-11z" className="fill" />
      <path d="M31 24c-7 0-10-4-10-9 7 0 10 4 10 9zM33 24c7 0 10-4 10-9-7 0-10 4-10 9z" className="fill" />
      <path d="M31 34c-7 0-10-4-10-9 7 0 10 4 10 9zM33 34c7 0 10-4 10-9-7 0-10 4-10 9z" className="fill" />
      <path d="M31 44c-7 0-10-4-10-9 7 0 10 4 10 9zM33 44c7 0 10-4 10-9-7 0-10 4-10 9z" className="fill" />
      <path d="M32 56c-9-1-14 3-17 8M32 52c8-2 13 1 17 5" />
    </>
  ),
  corn: (
    <>
      <path d="M32 5c9 0 13 13 12 29-1 13-5 19-12 19s-11-6-12-19C19 18 23 5 32 5z" className="fill" />
      <path d="M32 6v46M25 12c-3 12-3 28 0 38M39 12c3 12 3 28 0 38M21 22h22M20 32h24M21 42h22" strokeWidth="1.6" />
      <path d="M18 34c-8 6-6 22 14 26M46 34c8 6 6 22-14 26" />
    </>
  ),
  sprout: (
    <>
      <path d="M8 57c8-8 40-8 48 0z" className="fill" />
      <path d="M32 51V28" />
      <path d="M32 38C18 38 13 27 17 17c11 0 15 9 15 21z" className="fill" />
      <path d="M32 31c12 0 18-9 14-19-11 0-14 8-14 19z" className="fill" />
    </>
  ),
  drop: (
    <>
      <path d="M32 6C24 18 14 28 14 40a18 18 0 0 0 36 0C50 28 40 18 32 6z" className="fill" />
      <path d="M23 41c0 6 4 10 9 11" />
    </>
  ),
  tractor: (
    <>
      <path d="M5 30h22l5 10H5z" className="fill" />
      <path d="M28 40V14h19v26" className="fill" />
      <path d="M32 19h11v10H32z" />
      <path d="M12 30V16" strokeWidth="3" />
      <circle cx="44" cy="44" r="14" />
      <circle cx="44" cy="44" r="5" />
      <circle cx="14" cy="49" r="8" />
    </>
  ),
  barrow: (
    <>
      <path d="M8 18h38l-7 22H17z" className="fill" />
      <path d="M17 40 8 58M39 40l4 18" />
      <path d="M8 18 2 30" strokeWidth="3" />
      <circle cx="54" cy="46" r="8" />
      <path d="M39 40h7l8 6" />
    </>
  ),
  fork: (
    <>
      <path d="M32 62V32" />
      <path d="M18 6v20c0 6 5 8 14 8s14-2 14-8V6" />
      <path d="M32 6v28" />
    </>
  ),
  peanut: (
    <g transform="rotate(38 32 32)">
      <path d="M32 4c9 0 13 6 11 14-1 5-1 7 1 11 4 9 2 31-12 31S16 38 20 29c2-4 2-6 1-11-2-8 2-14 11-14z" className="fill" />
      <circle cx="28" cy="16" r="1.3" className="dot" />
      <circle cx="36" cy="22" r="1.3" className="dot" />
      <circle cx="27" cy="46" r="1.3" className="dot" />
      <circle cx="36" cy="52" r="1.3" className="dot" />
      <path d="M22 31c6 3 14 3 20 0" />
    </g>
  ),
  onion: (
    <>
      <path d="M32 18c14 12 20 22 12 34-4 6-20 6-24 0-8-12-2-22 12-34z" className="fill" />
      <path d="M32 18c-3-7 0-11 3-14M32 18c3-8-2-11-5-13" />
      <path d="M32 23c-7 12-7 25 0 33M32 23c7 12 7 25 0 33" strokeWidth="1.6" />
      <path d="M29 57v5M35 57v5" />
    </>
  ),
  seeds: (
    <>
      <path d="M12 22c2-8 10-9 12-4-1 7-8 10-12 4z" className="fill" />
      <path d="M36 12c6-4 12 1 10 6-5 3-11 0-10-6z" className="fill" />
      <path d="M26 38c1-8 9-10 12-5-1 7-8 10-12 5z" className="fill" />
      <path d="M8 46c6-4 11 1 9 6-5 3-10 0-9-6z" className="fill" />
      <path d="M44 44c2-7 10-8 12-3-1 7-8 10-12 3z" className="fill" />
    </>
  ),
};

/** The same hand-drawn farm tools, for places that draw them outside the moving backdrop (the printed ID card). */
export { SYMBOLS as AGRI_SYMBOLS };

type Item = {
  icon: keyof typeof SYMBOLS;
  x: number; // left, % of the viewport
  y: number; // top, % of the viewport
  size: number; // px
  dur: number; // seconds
  dx: number; // drift, vw
  dy: number; // drift, vh
  r0: number;
  r1: number;
  tone: "gold" | "leaf" | "sky" | "clay";
  far?: boolean;
};

// Hand-placed so the tools spread evenly instead of clumping. The first ten are kept on small screens.
const ITEMS: Item[] = [
  // Left and right bands carry the tools; the middle stays calm so text is easy to read.
  { icon: "hoe", x: 3, y: 10, size: 92, dur: 38, dx: 4, dy: 6, r0: -18, r1: 12, tone: "gold" },
  { icon: "bag", x: 82, y: 6, size: 100, dur: 44, dx: -3, dy: 7, r0: 8, r1: -10, tone: "leaf" },
  { icon: "packet", x: 8, y: 48, size: 84, dur: 36, dx: 3, dy: -7, r0: 12, r1: -8, tone: "sky" },
  { icon: "tractor", x: 80, y: 44, size: 118, dur: 52, dx: -4, dy: 3, r0: -3, r1: 3, tone: "gold" },
  { icon: "shovel", x: 90, y: 72, size: 100, dur: 41, dx: -3, dy: -5, r0: 22, r1: 36, tone: "gold" },
  { icon: "can", x: 12, y: 74, size: 90, dur: 46, dx: 4, dy: -4, r0: -10, r1: 6, tone: "sky" },
  { icon: "wheat", x: 47, y: 88, size: 96, dur: 34, dx: -3, dy: -4, r0: -8, r1: 10, tone: "gold" },
  { icon: "drop", x: 20, y: 30, size: 46, dur: 28, dx: 2, dy: 8, r0: 0, r1: 0, tone: "sky" },
  { icon: "corn", x: 86, y: 24, size: 78, dur: 40, dx: 3, dy: 5, r0: 14, r1: -6, tone: "gold" },
  { icon: "sprout", x: 60, y: 90, size: 70, dur: 30, dx: 3, dy: -4, r0: -6, r1: 8, tone: "leaf" },
  { icon: "fork", x: 36, y: 2, size: 88, dur: 43, dx: -3, dy: 4, r0: 18, r1: 6, tone: "clay", far: true },
  { icon: "barrow", x: 92, y: 90, size: 96, dur: 50, dx: -4, dy: -3, r0: -4, r1: 4, tone: "clay", far: true },
  { icon: "peanut", x: 2, y: 88, size: 60, dur: 32, dx: 4, dy: -5, r0: 0, r1: 24, tone: "clay", far: true },
  { icon: "onion", x: 78, y: 62, size: 64, dur: 37, dx: -3, dy: 5, r0: -12, r1: 8, tone: "clay", far: true },
  { icon: "seeds", x: 62, y: 2, size: 70, dur: 33, dx: 3, dy: 5, r0: 0, r1: 40, tone: "leaf", far: true },
  { icon: "sickle", x: 1, y: 30, size: 86, dur: 45, dx: 4, dy: 6, r0: -20, r1: 0, tone: "clay", far: true },
  { icon: "bag", x: 30, y: 94, size: 76, dur: 39, dx: 3, dy: -3, r0: -8, r1: 6, tone: "sky", far: true },
  { icon: "hoe", x: 70, y: 94, size: 78, dur: 47, dx: -3, dy: -4, r0: 20, r1: 4, tone: "leaf", far: true },
];

// Drifting grains and seeds: tiny, slow, rising with a sideways sway.
const GRAINS = Array.from({ length: 22 }, (_, i) => ({
  x: (i * 37 + 11) % 100,
  size: 4 + ((i * 7) % 6),
  dur: 36 + ((i * 13) % 34),
  delay: -((i * 17) % 40),
  sway: 12 + ((i * 5) % 22),
  tone: (["gold", "leaf", "gold", "sky"] as const)[i % 4],
}));

function AgriBackdrop({ strength = 0.6 }: { strength?: number }) {
  const ref = useRef<HTMLDivElement>(null);

  // Stop every animation while the tab is hidden so a phone is not working for nothing.
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const apply = () => node.classList.toggle("is-paused", document.hidden);
    apply();
    document.addEventListener("visibilitychange", apply);
    return () => document.removeEventListener("visibilitychange", apply);
  }, []);

  return (
    <div className="backdrop" ref={ref} aria-hidden="true" style={{ ["--bd-strength" as string]: strength }}>
      <svg className="backdrop-sprite" width="0" height="0" focusable="false">
        <defs>
          {Object.entries(SYMBOLS).map(([id, shape]) => (
            <symbol key={id} id={`ag-${id}`} viewBox="0 0 64 64">
              {shape}
            </symbol>
          ))}
        </defs>
      </svg>
      <div className="aurora aurora-a" />
      <div className="aurora aurora-b" />
      <div className="aurora aurora-c" />
      {ITEMS.map((item, index) => (
        <span
          key={`${item.icon}-${index}`}
          className={`bd-item tone-${item.tone}${item.far ? " is-far" : ""}${index >= 10 ? " is-extra" : ""}`}
          style={{
            left: `${item.x}%`,
            top: `${item.y}%`,
            width: item.size,
            height: item.size,
            ["--dur" as string]: `${item.dur}s`,
            ["--delay" as string]: `${-((index * 7) % item.dur)}s`,
            ["--dx" as string]: `${item.dx}vw`,
            ["--dy" as string]: `${item.dy}vh`,
            ["--r0" as string]: `${item.r0}deg`,
            ["--r1" as string]: `${item.r1}deg`,
          }}
        >
          <svg viewBox="0 0 64 64" width="100%" height="100%" focusable="false">
            <use href={`#ag-${item.icon}`} />
          </svg>
        </span>
      ))}
      {GRAINS.map((grain, index) => (
        <i
          key={index}
          className={`bd-grain tone-${grain.tone}${index >= 10 ? " is-extra" : ""}`}
          style={{
            left: `${grain.x}%`,
            width: grain.size,
            height: grain.size * 1.5,
            ["--dur" as string]: `${grain.dur}s`,
            ["--delay" as string]: `${grain.delay}s`,
            ["--sway" as string]: `${grain.sway}px`,
          }}
        />
      ))}
    </div>
  );
}

export default memo(AgriBackdrop);

import { Sprout } from "lucide-react";

/** The assistant's identity: a slowly turning ring around a sprout. Size comes from the --orb CSS variable. */
export default function Orb({ size = 56, className = "" }: { size?: number; className?: string }) {
  return (
    <span className={`orb ${className}`} style={{ ["--orb" as string]: `${size}px` }} aria-hidden="true">
      <Sprout size={Math.round(size * 0.42)} />
    </span>
  );
}

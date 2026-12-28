import QRCode from "qrcode";

export type CardData = {
  user_id: string;
  farmer_number: string;
  full_name: string;
  lga_name: string;
  ward_name: string;
  community: string;
  nin_masked: string;
  verified_at: string | null;
};

/** The address a card's QR code opens. It follows the app's own address style (normal or #/ for the single-file build). */
export function verifyUrl(farmerNumber: string): string {
  const path = `/verify/${encodeURIComponent(farmerNumber)}`;
  if (import.meta.env.VITE_ROUTER === "hash") return `${window.location.origin}${window.location.pathname}#${path}`;
  return `${window.location.origin}${path}`;
}

/** A QR code as a picture address (SVG, so it stays sharp on paper). Dark on white so any phone can read it. */
export function qrImage(text: string): Promise<string> {
  return QRCode.toString(text, { type: "svg", margin: 0, errorCorrectionLevel: "M", color: { dark: "#0b1f17", light: "#ffffff" } })
    .then((svg) => `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`);
}

/** The short address printed on the back of a card, without the card number (that sits under the QR code). */
export function checkAddressText(): string {
  const { host, pathname } = window.location;
  return import.meta.env.VITE_ROUTER === "hash" ? `${host}${pathname}#/verify` : `${host}/verify`;
}

export function shortDate(value: string | null): string {
  if (!value) return "";
  return new Date(value).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

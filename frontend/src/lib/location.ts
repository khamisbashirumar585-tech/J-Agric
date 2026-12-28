import { ApiError, api } from "./api";

/** One reading of where the phone is. */
export type Fix = { latitude: number; longitude: number; accuracy_m: number | null };

/** Why a reading failed: "denied" means the person (or the phone) said no; the rest are technical. */
export type LocationProblem = "denied" | "unavailable" | "timeout" | "unsupported" | "insecure";

export class LocationError extends Error {
  problem: LocationProblem;
  constructor(problem: LocationProblem) {
    super(problem);
    this.problem = problem;
  }
}

const SENT_KEY = "jagric_location_sent";
const OK_KEY = "jagric_location_ok";
export const REFRESH_MS = 15 * 60_000;
const GRACE_MS = 24 * 60 * 60_000;

function remember(key: string, value: number): void {
  try {
    localStorage.setItem(key, String(value));
  } catch {
    /* storage blocked: the app just asks a little more often */
  }
}

function recall(key: string): number {
  try {
    return Number(localStorage.getItem(key)) || 0;
  } catch {
    return 0;
  }
}

/** Reads the phone's location. The browser shows its own permission question the first time. */
export function getFix(timeoutMs = 15_000, maxAgeMs = 5 * 60_000): Promise<Fix> {
  return new Promise((resolve, reject) => {
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) return reject(new LocationError("unsupported"));
    // Browsers only share location with secure (https) websites.
    if (typeof window !== "undefined" && window.isSecureContext === false) return reject(new LocationError("insecure"));
    navigator.geolocation.getCurrentPosition(
      (position) => {
        remember(OK_KEY, Date.now());
        resolve({
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
          accuracy_m: Number.isFinite(position.coords.accuracy) ? position.coords.accuracy : null,
        });
      },
      (failure) => reject(new LocationError(failure.code === 1 ? "denied" : failure.code === 3 ? "timeout" : "unavailable")),
      { enableHighAccuracy: false, timeout: timeoutMs, maximumAge: maxAgeMs },
    );
  });
}

/** What the browser already knows about permission, without asking. "unknown" on browsers that cannot say. */
export async function permissionState(): Promise<"granted" | "denied" | "prompt" | "unknown"> {
  try {
    if (!navigator.permissions) return "unknown";
    return (await navigator.permissions.query({ name: "geolocation" as PermissionName })).state;
  } catch {
    return "unknown";
  }
}

/** Calls back when the person changes the location permission while the app is open. Returns a way to stop listening. */
export function watchPermission(onChange: () => void): () => void {
  let status: PermissionStatus | null = null;
  let stopped = false;
  try {
    navigator.permissions
      ?.query({ name: "geolocation" as PermissionName })
      .then((result) => {
        if (stopped) return;
        status = result;
        status.addEventListener("change", onChange);
      })
      .catch(() => undefined);
  } catch {
    /* not supported */
  }
  return () => {
    stopped = true;
    status?.removeEventListener("change", onChange);
  };
}

/** True when this phone shared its location successfully in the last day, so a short GPS hiccup does not lock a farmer out. */
export function recentlyShared(): boolean {
  return Date.now() - recall(OK_KEY) < GRACE_MS;
}

export function dueForSending(): boolean {
  return Date.now() - recall(SENT_KEY) >= REFRESH_MS;
}

/** Sends the reading to the server (only the latest is kept there). A farmer without a profile yet is not an error. */
export async function sendFix(fix: Fix): Promise<void> {
  try {
    await api.put("/farmers/me/location", fix);
    remember(SENT_KEY, Date.now());
  } catch (caught) {
    if (caught instanceof ApiError && caught.status === 404) return;
    throw caught;
  }
}

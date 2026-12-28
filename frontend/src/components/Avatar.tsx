import { useEffect, useState } from "react";
import { fetchBlob } from "../lib/api";

// One copy of each picture per session. null means "has no photo", so lists do not ask again and again.
const cache = new Map<string, string | null>();
const waiting = new Map<string, Promise<string | null>>();

export function forgetPhoto(userId: string): void {
  const url = cache.get(userId);
  if (url) URL.revokeObjectURL(url);
  cache.delete(userId);
  window.dispatchEvent(new CustomEvent("jagric:photo", { detail: userId }));
}

/** The photo if it has already been fetched (null = the farmer has none, undefined = not fetched yet). */
export function peekPhoto(userId: string): string | null | undefined {
  return cache.get(userId);
}

export function loadPhoto(userId: string): Promise<string | null> {
  return load(userId);
}

function load(userId: string): Promise<string | null> {
  if (cache.has(userId)) return Promise.resolve(cache.get(userId) ?? null);
  let request = waiting.get(userId);
  if (!request) {
    request = fetchBlob(`/identity/photo/${userId}`)
      .then((blob) => URL.createObjectURL(blob))
      .catch(() => null)
      .then((url) => {
        cache.set(userId, url);
        waiting.delete(userId);
        return url;
      });
    waiting.set(userId, request);
  }
  return request;
}

type Props = { userId?: string | null; name: string; size?: number; square?: boolean };

/** A person's profile photo, or their initial when they have none. Photos need sign-in, so they are fetched with the token. */
export default function Avatar({ userId, name, size = 40, square = false }: Props) {
  const [src, setSrc] = useState<string | null>(userId ? cache.get(userId) ?? null : null);
  useEffect(() => {
    if (!userId) {
      setSrc(null);
      return;
    }
    let alive = true;
    const run = () => load(userId).then((url) => alive && setSrc(url));
    run();
    const onChange = (event: Event) => (event as CustomEvent).detail === userId && run();
    window.addEventListener("jagric:photo", onChange);
    return () => {
      alive = false;
      window.removeEventListener("jagric:photo", onChange);
    };
  }, [userId]);

  const style = { width: size, height: size, fontSize: Math.max(12, Math.round(size * 0.42)) };
  return (
    <span className={`avatar${square ? " avatar-square" : ""}`} style={style}>
      {src ? <img src={src} alt={`Photo of ${name}`} width={size} height={size} /> : <span aria-hidden="true">{name.trim().charAt(0).toUpperCase() || "?"}</span>}
    </span>
  );
}

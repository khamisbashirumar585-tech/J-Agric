import { API_CONFIGURED, ApiError, api } from "./api";

/**
 * Offline queue for a few simple forms (storage readings, farm records, market prices, text-only complaints).
 * When the phone has no signal the entry is kept on the device and sent later.
 * Each entry remembers which account saved it, and is only ever sent by that account.
 */
export type QueuedItem = { id: string; userId: string; path: string; body: unknown; label: string; at: string };

const KEY = "jagric_offline_queue";
const EVENT = "jagric-queue-changed";
const MAX_ITEMS = 100;

function read(): QueuedItem[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function write(items: QueuedItem[]): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(items));
  } catch {
    /* storage full or blocked: nothing more we can do */
  }
  window.dispatchEvent(new Event(EVENT));
}

export const isNetworkError = (error: unknown): boolean => error instanceof ApiError && error.status === 0 && API_CONFIGURED;

export function queuedFor(userId: string | undefined): QueuedItem[] {
  return userId ? read().filter((item) => item.userId === userId) : [];
}

export function onQueueChange(listener: () => void): () => void {
  window.addEventListener(EVENT, listener);
  return () => window.removeEventListener(EVENT, listener);
}

/** Sends now; if there is no connection, saves on the device. Returns "sent" or "queued". Other errors are thrown. */
export async function postOrQueue(userId: string, path: string, body: unknown, label: string): Promise<"sent" | "queued"> {
  try {
    await api.post(path, body);
    return "sent";
  } catch (caught) {
    if (!isNetworkError(caught)) throw caught;
    const items = read();
    if (items.length >= MAX_ITEMS) throw new ApiError("Too many entries are waiting to be sent. Connect to the internet first.", 0);
    items.push({ id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, userId, path, body, label, at: new Date().toISOString() });
    write(items);
    return "queued";
  }
}

let flushing = false;

/** Sends this account's waiting entries. Entries the server refuses (4xx other than 401) are dropped and counted. */
export async function flushQueue(userId: string): Promise<{ sent: number; rejected: number; remaining: number }> {
  if (flushing) return { sent: 0, rejected: 0, remaining: queuedFor(userId).length };
  flushing = true;
  let sent = 0;
  let rejected = 0;
  try {
    for (const item of queuedFor(userId)) {
      try {
        await api.post(item.path, item.body);
        sent += 1;
      } catch (caught) {
        if (isNetworkError(caught) || (caught instanceof ApiError && (caught.status === 401 || caught.status >= 500 || caught.status === 429))) break;
        rejected += 1; // the server said no (for example the record was invalid or already exists); retrying cannot help
      }
      write(read().filter((entry) => entry.id !== item.id));
    }
  } finally {
    flushing = false;
  }
  return { sent, rejected, remaining: queuedFor(userId).length };
}

export function clearQueue(userId: string): void {
  write(read().filter((item) => item.userId !== userId));
}

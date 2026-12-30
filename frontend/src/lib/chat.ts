import { useEffect, useState } from "react";
import { fetchBlob } from "./api";

export type ChatSender = { id: string; name: string; role: string; is_staff: boolean };
export type ChatMedia = { type: string; size: number; duration_s: number | null; expired: boolean };
export type ChatMessage = {
  id: string;
  room: string;
  kind: "text" | "voice" | "photo" | "video";
  body: string | null;
  sender: ChatSender;
  mine: boolean;
  created_at: string;
  deleted: boolean;
  is_announcement: boolean;
  media: ChatMedia | null;
  report_count: number;
  reported_by_me: boolean;
};
export type ChatRoom = { key: string; name: string; kind: "general" | "lga"; unread: number; can_moderate: boolean };
export type ChatRooms = {
  rooms: ChatRoom[];
  needs_profile: boolean;
  muted: boolean;
  limits: { voice_bytes: number; video_bytes: number; photo_bytes: number; text: number };
};
export type ChatPage = { room: ChatRoom; messages: ChatMessage[]; has_more: boolean; server_time: string };

export const mb = (bytes: number) => `${Math.round((bytes / (1024 * 1024)) * 10) / 10} MB`;

export function clock(seconds: number): string {
  const whole = Math.max(0, Math.round(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

export function when(iso: string): string {
  const date = new Date(iso);
  const today = new Date();
  const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return date.toDateString() === today.toDateString() ? time : `${date.toLocaleDateString([], { day: "numeric", month: "short" })}, ${time}`;
}

/** Newest first? No: oldest first, by time then id, with each id only once (a later copy replaces an earlier one). */
export function mergeMessages(current: ChatMessage[], incoming: ChatMessage[]): ChatMessage[] {
  const byId = new Map(current.map((message) => [message.id, message]));
  for (const message of incoming) byId.set(message.id, message);
  return [...byId.values()].sort((a, b) => (a.created_at === b.created_at ? a.id.localeCompare(b.id) : a.created_at < b.created_at ? -1 : 1));
}

/** Fetches a picture, voice note or video with the person's sign-in and gives a temporary address for the player. */
export function useMediaUrl(messageId: string, enabled: boolean): { url: string | null; error: string; loading: boolean } {
  const [state, setState] = useState<{ url: string | null; error: string; loading: boolean }>({ url: null, error: "", loading: false });
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    let made: string | null = null;
    setState({ url: null, error: "", loading: true });
    fetchBlob(`/chat/media/${messageId}`)
      .then((blob) => {
        if (cancelled) return;
        made = URL.createObjectURL(blob);
        setState({ url: made, error: "", loading: false });
      })
      .catch((caught: unknown) => !cancelled && setState({ url: null, error: caught instanceof Error ? caught.message : "Could not load this file.", loading: false }));
    return () => {
      cancelled = true;
      if (made) URL.revokeObjectURL(made);
    };
  }, [messageId, enabled]);
  return state;
}

// -- recording a voice note ---------------------------------------------------------------------------------------

const RECORDING_TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus", "audio/ogg"];

export const canRecord = () => typeof window !== "undefined" && typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices?.getUserMedia;

export type Recording = { stop: () => Promise<{ file: File; seconds: number }>; cancel: () => void };

export const RECORDING_ERRORS: Record<string, string> = {
  NotAllowedError: "The microphone is blocked. Allow the microphone for this website in your browser settings, then try again.",
  SecurityError: "The microphone is blocked. Allow the microphone for this website in your browser settings, then try again.",
  NotFoundError: "No microphone was found on this device.",
  NotReadableError: "The microphone is being used by another app. Close it and try again.",
};

/** Start recording from the microphone. Nothing leaves the phone until the person taps send. */
export async function startRecording(): Promise<Recording> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const type = RECORDING_TYPES.find((candidate) => MediaRecorder.isTypeSupported(candidate));
  const recorder = type ? new MediaRecorder(stream, { mimeType: type, audioBitsPerSecond: 32_000 }) : new MediaRecorder(stream);
  const chunks: Blob[] = [];
  const started = Date.now();
  recorder.ondataavailable = (event) => event.data.size > 0 && chunks.push(event.data);
  const release = () => stream.getTracks().forEach((track) => track.stop());
  recorder.start(1000);
  return {
    stop: () =>
      new Promise((resolve, reject) => {
        recorder.onstop = () => {
          release();
          const mime = recorder.mimeType || type || "audio/webm";
          const blob = new Blob(chunks, { type: mime });
          if (blob.size === 0) return reject(new Error("Nothing was recorded. Please try again."));
          const extension = mime.includes("mp4") ? "m4a" : mime.includes("ogg") ? "ogg" : "webm";
          resolve({ file: new File([blob], `voice.${extension}`, { type: mime }), seconds: (Date.now() - started) / 1000 });
        };
        if (recorder.state === "inactive") recorder.onstop?.(new Event("stop"));
        else recorder.stop();
      }),
    cancel: () => {
      recorder.onstop = null;
      if (recorder.state !== "inactive") recorder.stop();
      release();
    },
  };
}

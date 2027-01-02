import { useEffect, useState } from "react";
import { api, errorMessage } from "./api";

/**
 * The AI voice: the server turns text into speech (it can speak Hausa, which most phones cannot).
 * One shared <audio> element is used so that an iPhone, which only lets a page play sound after a tap, keeps allowing it.
 */
const SILENT = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAIlYAAESsAAACABAAZGF0YQAAAAA=";
let player: HTMLAudioElement | null = null;
let ticket = 0; // each request gets a number, so a stale answer never plays after Stop or a newer request
const clips = new Map<string, string>(); // text -> audio address, so listening again is instant

let available: boolean | null = null;
let loading: Promise<boolean> | null = null;
const listeners = new Set<() => void>();

/** Ask the server once whether the AI voice is switched on. */
export function loadVoiceStatus(): Promise<boolean> {
  if (available !== null) return Promise.resolve(available);
  loading ??= api
    .get<{ available: boolean }>("/ai/voice/status")
    .then((result) => result.available)
    .catch(() => false)
    .then((value) => {
      available = value;
      listeners.forEach((listener) => listener());
      return value;
    });
  return loading;
}

export const aiVoiceKnownOn = () => available === true;

/** For components: true once the server says the AI voice is on. */
export function useAiVoice(enabled = true): boolean {
  const [, bump] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    const listener = () => bump((n) => n + 1);
    listeners.add(listener);
    void loadVoiceStatus();
    return () => {
      listeners.delete(listener);
    };
  }, [enabled]);
  return enabled && available === true;
}

/** Call inside a tap handler, before any waiting, so the phone allows the sound that comes later. */
export function unlockAudio(): void {
  if (typeof Audio === "undefined") return;
  player ??= new Audio();
  player.src = SILENT;
  void player.play().catch(() => undefined);
}

export function stopAiVoice(): void {
  ticket += 1;
  if (player) {
    player.pause();
    player.removeAttribute("src");
  }
}

/** Speak with the AI voice. Resolves when it starts; onEnd fires when it finishes. Rejects with a message safe to show. */
export async function speakAi(text: string, language: "en" | "ha", onEnd: () => void): Promise<void> {
  const mine = ++ticket;
  const key = `${language}|${text}`;
  let url = clips.get(key);
  if (!url) {
    try {
      const blob = await api.postBlob("/ai/speak", { text, language });
      url = URL.createObjectURL(blob);
    } catch (caught) {
      throw new Error(errorMessage(caught, "The voice could not read this aloud."));
    }
    if (clips.size >= 12) {
      const oldest = clips.keys().next().value as string;
      URL.revokeObjectURL(clips.get(oldest)!);
      clips.delete(oldest);
    }
    clips.set(key, url);
  }
  if (mine !== ticket) return; // stopped or replaced while waiting
  player ??= new Audio();
  player.onended = () => mine === ticket && onEnd();
  player.onerror = () => mine === ticket && onEnd();
  player.src = url;
  try {
    await player.play();
  } catch {
    throw new Error("Your phone blocked the sound. Tap Listen again.");
  }
}

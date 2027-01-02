/** Speaking and listening with the phone's own engines. Nothing here is sent to our server. */

type RecognitionEvent = { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> };
type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
};

export function recognitionCtor(): (new () => Recognition) | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export const canListen = () => recognitionCtor() !== null;
import { aiVoiceKnownOn, speakAi, stopAiVoice, unlockAudio } from "./voice";

const phoneCanSpeak = () => typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
/** True when something can read aloud: the phone's own voice, or the AI voice once the server says it is on. */
export const canSpeak = () => phoneCanSpeak() || aiVoiceKnownOn();

export const MIC_ERRORS: Record<string, string> = {
  "not-allowed": "The microphone is blocked. Allow the microphone for this website in your browser settings.",
  "service-not-allowed": "The microphone is blocked. Allow the microphone for this website in your browser settings.",
  "no-speech": "I did not hear anything. Tap the microphone and speak again.",
  "audio-capture": "No microphone was found on this device.",
  "language-not-supported": "This phone cannot understand that language by voice. Type your question, or switch to English.",
  network: "Voice typing needs an internet connection. Check your connection and try again.",
};

/** Start listening. Returns a function that stops. `onText` gets the words so far; `onDone` gets the final text. */
export function listen(
  lang: string,
  onText: (text: string) => void,
  onDone: (finalText: string) => void,
  onError: (code: string) => void,
): () => void {
  const Ctor = recognitionCtor();
  if (!Ctor) {
    onError("unsupported");
    return () => undefined;
  }
  const recognition = new Ctor();
  recognition.lang = lang;
  recognition.interimResults = true;
  recognition.continuous = false;
  let latest = "";
  let failed = false;
  recognition.onresult = (event) => {
    let text = "";
    for (let i = 0; i < event.results.length; i += 1) text += event.results[i][0].transcript;
    latest = text.trim();
    onText(latest);
  };
  recognition.onerror = (event) => {
    failed = true;
    onError(event.error);
  };
  recognition.onend = () => {
    if (!failed) onDone(latest);
  };
  try {
    recognition.start();
  } catch {
    onError("audio-capture");
  }
  return () => recognition.stop();
}

function pickVoice(lang: "en" | "ha"): SpeechSynthesisVoice | undefined {
  return window.speechSynthesis.getVoices().find((v) => v.lang.toLowerCase().replace("_", "-").startsWith(lang));
}

/** iPhones only let a page speak after a tap. Calling this inside a tap handler allows later automatic speech. */
export function unlockSpeech(): void {
  unlockAudio();
  if (!phoneCanSpeak()) return;
  const quiet = new SpeechSynthesisUtterance(" ");
  quiet.volume = 0;
  window.speechSynthesis.speak(quiet);
}

/** Read text aloud. Returns false when the phone has no voice for the language (Hausa voices are rare). */
function speakOnPhone(text: string, lang: "en" | "ha", onEnd?: () => void): boolean {
  if (!phoneCanSpeak()) return false;
  const voice = pickVoice(lang);
  if (lang === "ha" && !voice) return false;
  const utterance = new SpeechSynthesisUtterance(text.slice(0, 1800));
  if (voice) {
    utterance.voice = voice;
    utterance.lang = voice.lang;
  } else {
    utterance.lang = "en-NG";
  }
  utterance.rate = 0.92;
  utterance.onend = () => onEnd?.();
  utterance.onerror = () => onEnd?.();
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utterance);
  return true;
}

export function stopSpeaking(): void {
  stopAiVoice();
  if (phoneCanSpeak()) window.speechSynthesis.cancel();
}

export const NO_HAUSA_VOICE = "This phone has no Hausa voice installed, so it cannot read Hausa aloud. You can add one in the phone's text-to-speech settings.";

/**
 * Read text aloud. English uses the phone's own voice when it has one (instant and free). Hausa, and English on a phone with no
 * voice, use the AI voice. If the AI voice fails, the phone's voice is the fallback. Call this inside a tap, after unlockSpeech().
 * Returns what happened so the page can show a note: "" means speaking started or is on its way.
 */
export function speak(text: string, lang: "en" | "ha", hooks: { onEnd?: () => void; onNote?: (message: string) => void } = {}): void {
  const { onEnd, onNote } = hooks;
  stopSpeaking();
  const phoneFirst = lang === "en";
  if (phoneFirst && speakOnPhone(text, lang, onEnd)) return;
  if (!aiVoiceKnownOn()) {
    if (!speakOnPhone(text, lang, onEnd)) {
      onNote?.(lang === "ha" ? NO_HAUSA_VOICE : "This phone cannot read aloud.");
      onEnd?.();
    }
    return;
  }
  speakAi(text, lang, () => onEnd?.()).catch((error: Error) => {
    if (speakOnPhone(text, lang, onEnd)) return;
    onNote?.(error.message);
    onEnd?.();
  });
}

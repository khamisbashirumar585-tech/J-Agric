import { useEffect, useState } from "react";
import { Square, Volume2 } from "lucide-react";
import { useI18n } from "../lib/i18n";
import { speak, stopSpeaking, unlockSpeech } from "../lib/speech";
import { useAiVoice } from "../lib/voice";

/** Reads text aloud: the AI voice when the site has it (it speaks Hausa), otherwise the phone's own voice. */
export default function Listen({ text, label }: { text: string; label?: string }) {
  const { lang, t } = useI18n();
  const phone = typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
  const ai = useAiVoice();
  const [speaking, setSpeaking] = useState(false);
  const [note, setNote] = useState("");

  useEffect(() => () => stopSpeaking(), []);

  if (!phone && !ai) return null;

  function toggle() {
    if (speaking) {
      stopSpeaking();
      setSpeaking(false);
      return;
    }
    unlockSpeech(); // must happen inside this tap
    setNote("");
    setSpeaking(true);
    speak(text, lang === "ha" ? "ha" : "en", {
      onEnd: () => setSpeaking(false),
      onNote: (message) => setNote(t(message)),
    });
  }

  return (
    <span className="listen">
      <button type="button" className="button button-secondary listen-button" onClick={toggle} aria-pressed={speaking}>
        {speaking ? <Square size={16} aria-hidden="true" /> : <Volume2 size={16} aria-hidden="true" />} {speaking ? t("Stop") : label ?? t("Listen")}
      </button>
      {note && <small className="muted listen-note" role="status">{note}</small>}
    </span>
  );
}

import { useEffect, useState } from "react";
import { Square, Volume2 } from "lucide-react";
import { useI18n } from "../lib/i18n";

function voices(): SpeechSynthesisVoice[] {
  return typeof window !== "undefined" && "speechSynthesis" in window ? window.speechSynthesis.getVoices() : [];
}

/** Reads text aloud with the phone's own speech engine. Hausa needs a Hausa voice installed on the device. */
export default function Listen({ text, label }: { text: string; label?: string }) {
  const { lang, t } = useI18n();
  const supported = typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
  const [speaking, setSpeaking] = useState(false);
  const [note, setNote] = useState("");

  useEffect(() => {
    if (!supported) return;
    const load = () => voices();
    load();
    window.speechSynthesis.addEventListener?.("voiceschanged", load);
    return () => {
      window.speechSynthesis.removeEventListener?.("voiceschanged", load);
      window.speechSynthesis.cancel();
    };
  }, [supported]);

  if (!supported) return null;

  function toggle() {
    if (speaking) {
      window.speechSynthesis.cancel();
      setSpeaking(false);
      return;
    }
    setNote("");
    const wanted = lang === "ha" ? "ha" : "en";
    const voice = voices().find((v) => v.lang.toLowerCase().replace("_", "-").startsWith(wanted));
    if (lang === "ha" && !voice) {
      setNote(t("This phone has no Hausa voice installed, so it cannot read Hausa aloud. You can add one in the phone's text-to-speech settings."));
      return;
    }
    const utterance = new SpeechSynthesisUtterance(text);
    if (voice) {
      utterance.voice = voice;
      utterance.lang = voice.lang;
    } else {
      utterance.lang = "en-NG";
    }
    utterance.rate = 0.9;
    utterance.onend = () => setSpeaking(false);
    utterance.onerror = () => setSpeaking(false);
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
    setSpeaking(true);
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

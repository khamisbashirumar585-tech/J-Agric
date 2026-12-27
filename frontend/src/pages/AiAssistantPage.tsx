import { FormEvent, useEffect, useRef, useState } from "react";
import { ArrowUp, Camera, Mic, MessageSquarePlus, Square, Volume2, VolumeX, X } from "lucide-react";
import Orb from "../components/Orb";
import { Alert, SignInPrompt, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fileToJpegDataUrl } from "../lib/photo";
import { MIC_ERRORS, canListen, canSpeak, listen, speak, stopSpeaking, unlockSpeech } from "../lib/speech";
import { formatDate } from "../lib/types";
import { useI18n } from "../lib/i18n";

const PREFILL_KEY = "jagric_prefill";
const STARTERS = [
  "Why are my maize leaves turning yellow?",
  "How do I store cowpea so weevils do not spoil it?",
  "When should I plant millet?",
];

type ChatMessage = { role: "user" | "assistant"; content: string; image?: string };
const PHOTO_MARK = "\n[Photo attached]";
type Conversation = { id: string; title: string | null; language: string; created_at: string };

export default function AiAssistantPage() {
  const { user, loading: authLoading } = useAuth();
  const { lang: appLang, t } = useI18n();
  const [language, setLanguage] = useState<"en" | "ha">(appLang);
  const [message, setMessage] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [disclaimer, setDisclaimer] = useState("");
  const [demoMode, setDemoMode] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const listRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const stopListening = useRef<(() => void) | null>(null);
  const [photo, setPhoto] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const [voiceMode, setVoiceMode] = useState(false); // speak every answer, and send what you say without tapping
  const [speaking, setSpeaking] = useState(false);
  const [voiceNote, setVoiceNote] = useState("");

  useEffect(() => {
    // Scroll the message list itself; scrollIntoView would also drag the whole page.
    const list = listRef.current;
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: "smooth" });
  }, [messages]);

  // A question typed on the home page is carried here once.
  useEffect(() => {
    try {
      const carried = sessionStorage.getItem(PREFILL_KEY);
      if (carried && user && user.role === "farmer") {
        setMessage(carried);
        sessionStorage.removeItem(PREFILL_KEY);
      }
    } catch {
      /* storage blocked */
    }
  }, [user]);

  useEffect(() => () => {
    stopListening.current?.();
    stopSpeaking();
  }, []);

  useEffect(() => {
    api.publicGet<{ demo_mode: boolean }>("/ai/status").then((status) => setDemoMode(status.demo_mode)).catch(() => undefined);
  }, []);

  function loadConversations() {
    api.get<Conversation[]>("/ai/conversations").then(setConversations).catch(() => undefined);
  }
  useEffect(() => {
    if (user) loadConversations();
  }, [user]);

  async function openConversation(id: string) {
    setError("");
    try {
      const history = await api.get<ChatMessage[]>(`/ai/conversations/${id}/messages`);
      setMessages(history.filter((item) => item.role === "user" || item.role === "assistant"));
      setConversationId(id);
      setDisclaimer("");
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  function newChat() {
    setConversationId(null);
    setMessages([]);
    setDisclaimer("");
    setError("");
  }

  async function send(text: string) {
    const typed = text.trim();
    const sentPhoto = photo;
    const sentMessage = typed || (sentPhoto ? (language === "ha" ? "Don Allah duba wannan hoton." : "Please look at this photo.") : "");
    if (!sentMessage) return;
    stopSpeaking();
    setSpeaking(false);
    setMessage("");
    setPhoto(null);
    setError("");
    setLoading(true);
    setMessages((current) => [...current, { role: "user", content: sentMessage, image: sentPhoto ?? undefined }]);
    try {
      const data = await api.post<{ conversation_id: string; reply: string; disclaimer: string }>("/ai/chat", {
        message: sentMessage,
        language,
        conversation_id: conversationId,
        image: sentPhoto ?? undefined,
      });
      if (!conversationId) loadConversations();
      setConversationId(data.conversation_id);
      setDisclaimer(data.disclaimer);
      setMessages((current) => [...current, { role: "assistant", content: data.reply }]);
      if (voiceMode) readAloud(data.reply);
    } catch (caught) {
      // Take the unanswered question back out so the person can resend it.
      setMessages((current) => current.slice(0, -1));
      setMessage(typed);
      setPhoto(sentPhoto);
      setError(errorMessage(caught, "The assistant could not respond."));
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    void send(message);
  }

  function readAloud(text: string) {
    setVoiceNote("");
    const started = speak(text, language, () => setSpeaking(false));
    if (started) setSpeaking(true);
    else setVoiceNote(language === "ha" ? t("This phone has no Hausa voice installed, so it cannot read Hausa aloud. You can add one in the phone's text-to-speech settings.") : t("This phone cannot read aloud."));
  }

  function toggleMic() {
    if (listening) {
      stopListening.current?.();
      return;
    }
    stopSpeaking();
    setSpeaking(false);
    setVoiceNote("");
    setError("");
    setListening(true);
    stopListening.current = listen(
      language === "ha" ? "ha-NG" : "en-NG",
      (text) => setMessage(text),
      (finalText) => {
        setListening(false);
        if (finalText && voiceMode) void send(finalText);
      },
      (code) => {
        setListening(false);
        setVoiceNote(t(MIC_ERRORS[code] ?? "Voice typing did not work. Please type your question."));
      },
    );
  }

  function toggleVoiceMode() {
    if (!voiceMode) unlockSpeech(); // must happen inside this tap
    else {
      stopSpeaking();
      setSpeaking(false);
    }
    setVoiceMode((on) => !on);
  }

  async function pickPhoto(file: File | undefined) {
    if (!file) return;
    setError("");
    try {
      setPhoto(await fileToJpegDataUrl(file, 1280, 0.82));
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  if (authLoading) return <Spinner />;
  if (!user) return <SignInPrompt message="Sign in to ask the agricultural assistant questions. Your conversations stay private to your account." />;
  if (user.role !== "farmer") {
    return <section className="notice-page"><div className="notice-card"><h1>Farmers only</h1><p>The AI assistant is available to registered farmers.</p></div></section>;
  }

  return (
    <section className="chat-page">
      <div className="chat-shell">
        <aside className="chat-sidebar">
          <span className="chat-bot-icon"><Orb size={44} /></span>
          <h1>Agricultural guidance</h1>
          <p>Ask about crops, soil, irrigation, pests, livestock, storage, or farming practices.</p>
          <div className="language-control">
            <button type="button" className={language === "en" ? "active" : ""} onClick={() => setLanguage("en")}>English</button>
            <button type="button" className={language === "ha" ? "active" : ""} onClick={() => setLanguage("ha")}>Hausa</button>
          </div>
          <button type="button" className="button button-secondary new-chat" onClick={newChat}><MessageSquarePlus size={16} /> New chat</button>
          {conversations.length > 0 && (
            <nav className="conversation-list" aria-label="Previous conversations">
              <h2>Previous chats</h2>
              {conversations.slice(0, 15).map((item) => (
                <button type="button" key={item.id} className={item.id === conversationId ? "active" : ""} onClick={() => void openConversation(item.id)}>
                  <span>{item.title || "Conversation"}</span><small>{formatDate(item.created_at)}</small>
                </button>
              ))}
            </nav>
          )}
        </aside>

        <div className="chat-main">
          {demoMode && (
            <div className="demo-banner" role="note">
              Demo mode: the AI service is not connected yet, so answers come from a small built-in set of general tips. They are not AI-generated.
            </div>
          )}
          <div className="chat-messages" aria-live="polite" ref={listRef}>
            <div className="chat-thread">
              {messages.length === 0 && (
                <div className="chat-empty">
                  <Orb size={60} />
                  <h2>{language === "ha" ? "Me kake buƙata a gonarka yau?" : "What does your farm need today?"}</h2>
                  <p>{language === "ha" ? "Yi tambaya game da noma." : "Ask an agricultural question to begin."}</p>
                  <div className="chip-row">
                    {STARTERS.map((text) => (
                      <button type="button" className="chip" key={text} onClick={() => setMessage(t(text))}>{t(text)}</button>
                    ))}
                  </div>
                </div>
              )}
              {messages.map((item, index) => (
                <div className={`chat-message ${item.role}`} key={`${item.role}-${index}`}>
                  <span className="chat-avatar" aria-hidden="true">{item.role === "assistant" ? <Orb size={34} /> : null}</span>
                  <div>
                    {item.image && <img className="chat-photo" src={item.image} alt={t("Your photo")} />}
                    {item.content.endsWith(PHOTO_MARK) ? <>{item.content.slice(0, -PHOTO_MARK.length)}<span className="chat-photo-note"><Camera size={14} aria-hidden="true" /> {t("Photo attached")}</span></> : item.content}
                    {item.role === "assistant" && canSpeak() && index === messages.length - 1 && (
                      <button type="button" className="chat-speak" onClick={() => (speaking ? (stopSpeaking(), setSpeaking(false)) : readAloud(item.content))}>
                        {speaking ? <><Square size={14} aria-hidden="true" /> {t("Stop")}</> : <><Volume2 size={14} aria-hidden="true" /> {t("Listen")}</>}
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {loading && (
                <div className="chat-message assistant">
                  <span className="chat-avatar" aria-hidden="true"><Orb size={34} /></span>
                  <div><span className="typing" role="status" aria-label="Thinking"><i /><i /><i /></span></div>
                </div>
              )}
            </div>
          </div>

          {disclaimer && <p className="chat-disclaimer">{disclaimer}</p>}
          <Alert kind="error">{error}</Alert>

          {voiceNote && <p className="chat-voice-note" role="status">{voiceNote}</p>}
          {!canListen() && <p className="chat-voice-note muted">{t("Tip: to speak your question, tap the microphone key on your phone's keyboard.")}</p>}
          {photo && (
            <div className="chat-photo-preview">
              <img src={photo} alt={t("Your photo")} />
              <span>{t("This photo will be sent with your question.")}</span>
              <button type="button" aria-label={t("Remove photo")} onClick={() => setPhoto(null)}><X size={16} /></button>
            </div>
          )}

          <form className="chat-composer" onSubmit={handleSubmit}>
            <input ref={fileRef} type="file" accept="image/*" hidden onChange={(event) => { void pickPhoto(event.target.files?.[0]); event.target.value = ""; }} />
            <button type="button" className="composer-tool" aria-label={t("Add a photo")} title={t("Add a photo")} onClick={() => fileRef.current?.click()}><Camera size={20} /></button>
            {canListen() && (
              <button type="button" className={`composer-tool${listening ? " is-live" : ""}`} aria-label={listening ? t("Stop listening") : t("Speak your question")} aria-pressed={listening} onClick={toggleMic}><Mic size={20} /></button>
            )}
            {canSpeak() && (
              <button type="button" className={`composer-tool${voiceMode ? " is-on" : ""}`} aria-label={t("Voice mode")} aria-pressed={voiceMode} title={t("Voice mode: speak your question and hear the answer")} onClick={toggleVoiceMode}>{voiceMode ? <Volume2 size={20} /> : <VolumeX size={20} />}</button>
            )}
            <label className="sr-only" htmlFor="assistant-message">Agricultural question</label>
            <input id="assistant-message" value={message} onChange={(event) => setMessage(event.target.value)} placeholder={listening ? t("Listening…") : language === "ha" ? "Yi tambayar noma" : "Ask a farming question"} maxLength={4000} />
            <button type="submit" aria-label="Send message" disabled={loading || (!message.trim() && !photo)}><ArrowUp size={20} /></button>
          </form>
        </div>
      </div>
    </section>
  );
}

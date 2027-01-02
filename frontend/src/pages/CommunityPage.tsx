import { Camera, Flag, Mic, Megaphone, Send, Square, Trash2, Video, VolumeX, X } from "lucide-react";
import { ChangeEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Alert, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import {
  canRecord,
  ChatMessage,
  ChatPage,
  ChatRooms,
  clock,
  mb,
  mergeMessages,
  RECORDING_ERRORS,
  Recording,
  startRecording,
  useMediaUrl,
  when,
} from "../lib/chat";
import { useT } from "../lib/i18n";

const POLL_MS = 4000;
const MAX_VOICE_SECONDS = 120;

function PictureBubble({ message }: { message: ChatMessage }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const { url, error, loading } = useMediaUrl(message.id, true);
  if (error) return <p className="community-note">{t(error)}</p>;
  if (loading || !url) return <div className="community-photo placeholder" aria-busy="true" />;
  return (
    <button type="button" className={`community-photo ${open ? "open" : ""}`} onClick={() => setOpen(!open)} aria-label={t("Show picture bigger")}>
      <img src={url} alt={message.body || t("Picture shared in the chat")} />
    </button>
  );
}

function VoiceBubble({ message }: { message: ChatMessage }) {
  const t = useT();
  const [wanted, setWanted] = useState(false);
  const { url, error, loading } = useMediaUrl(message.id, wanted);
  if (error) return <p className="community-note">{t(error)}</p>;
  if (url) return <audio className="community-audio" controls autoPlay src={url} />;
  return (
    <button type="button" className="community-play" onClick={() => setWanted(true)} disabled={loading}>
      <Mic size={18} /> {loading ? t("Loading…") : `${t("Play voice note")}${message.media?.duration_s ? ` (${clock(message.media.duration_s)})` : ""}`}
    </button>
  );
}

function VideoBubble({ message }: { message: ChatMessage }) {
  const t = useT();
  const [wanted, setWanted] = useState(false);
  const { url, error, loading } = useMediaUrl(message.id, wanted);
  if (error) return <p className="community-note">{t(error)}</p>;
  if (url) return <video className="community-video" controls playsInline autoPlay src={url} />;
  return (
    <button type="button" className="community-play" onClick={() => setWanted(true)} disabled={loading}>
      <Video size={18} /> {loading ? t("Loading…") : `${t("Play video")}${message.media ? ` (${mb(message.media.size)})` : ""}`}
    </button>
  );
}

function Bubble({
  message,
  canModerate,
  onRemove,
  onReport,
  onMute,
}: {
  message: ChatMessage;
  canModerate: boolean;
  onRemove: (message: ChatMessage) => void;
  onReport: (message: ChatMessage) => void;
  onMute: (message: ChatMessage) => void;
}) {
  const t = useT();
  const gone = message.deleted;
  return (
    <li className={`community-msg ${message.mine ? "mine" : ""} ${message.is_announcement ? "announcement" : ""} ${gone ? "gone" : ""}`}>
      <div className="community-bubble">
        <p className="community-from">
          {message.is_announcement && <Megaphone size={14} aria-hidden />} <strong>{message.mine ? t("You") : message.sender.name}</strong>
          {message.sender.is_staff && <span className="community-staff">{t(message.sender.role)}</span>}
        </p>
        {gone ? (
          <p className="community-note">{t("This message was removed.")}</p>
        ) : (
          <>
            {message.kind === "photo" && message.media && !message.media.expired && <PictureBubble message={message} />}
            {message.kind === "voice" && message.media && !message.media.expired && <VoiceBubble message={message} />}
            {message.kind === "video" && message.media && !message.media.expired && <VideoBubble message={message} />}
            {message.media?.expired && <p className="community-note">{t("This file was removed to save space.")}</p>}
            {message.body && <p className="community-text" translate="no">{message.body}</p>}
          </>
        )}
        <p className="community-meta">
          <span>{when(message.created_at)}</span>
          {canModerate && message.report_count > 0 && !gone && <span className="community-reported">{t("Reported")} ×{message.report_count}</span>}
        </p>
        {!gone && (
          <div className="community-actions">
            {!message.mine && !message.reported_by_me && (
              <button type="button" onClick={() => onReport(message)}><Flag size={14} /> {t("Report")}</button>
            )}
            {!message.mine && message.reported_by_me && <span className="community-note">{t("You reported this.")}</span>}
            {(message.mine || canModerate) && (
              <button type="button" onClick={() => onRemove(message)}><Trash2 size={14} /> {t("Remove")}</button>
            )}
            {canModerate && !message.mine && !message.sender.is_staff && (
              <button type="button" onClick={() => onMute(message)}><VolumeX size={14} /> {t("Stop this person posting")}</button>
            )}
          </div>
        )}
      </div>
    </li>
  );
}

export default function CommunityPage() {
  const t = useT();
  const { user } = useAuth();
  const [rooms, setRooms] = useState<ChatRooms | null>(null);
  const [roomError, setRoomError] = useState("");
  const [roomKey, setRoomKey] = useState("");
  const chosen = useRef(false); // true once the person picks a room themselves
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [canModerate, setCanModerate] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [recording, setRecording] = useState<{ handle: Recording; seconds: number } | null>(null);
  const cursor = useRef<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const photoInput = useRef<HTMLInputElement>(null);
  const videoInput = useRef<HTMLInputElement>(null);

  const loadRooms = useCallback(async () => {
    try {
      const result = await api.get<ChatRooms>("/chat/rooms");
      setRooms(result);
      if (!chosen.current) {
        // Farmers and local staff open their own area's group first; state staff (28 rooms) open General.
        const own = result.rooms.length <= 2 ? result.rooms.find((room) => room.kind === "lga") : undefined;
        setRoomKey(own?.key ?? "general");
      }
      setRoomError("");
    } catch (caught) {
      setRoomError(errorMessage(caught));
    }
  }, []);

  useEffect(() => {
    void loadRooms();
    const timer = window.setInterval(() => document.visibilityState === "visible" && void loadRooms(), 20_000);
    return () => window.clearInterval(timer);
  }, [loadRooms]);

  // Open a room: the latest messages, then keep asking for anything new while the page is showing.
  useEffect(() => {
    if (!roomKey) return;
    let cancelled = false;
    setMessages([]);
    setHasMore(false);
    setLoading(true);
    setError("");
    cursor.current = null;
    stick.current = true;
    const track = (page: ChatPage) => {
      const newest = page.messages.reduce<string | null>((latest, message) => (!latest || message.created_at > latest ? message.created_at : latest), cursor.current);
      cursor.current = newest;
      setCanModerate(page.room.can_moderate);
    };
    api
      .get<ChatPage>(`/chat/rooms/${encodeURIComponent(roomKey)}/messages?limit=40&seen=true`)
      .then((page) => {
        if (cancelled) return;
        track(page);
        setMessages(page.messages);
        setHasMore(page.has_more);
        if (!page.messages.length) cursor.current = page.server_time;
      })
      .catch((caught) => !cancelled && setError(errorMessage(caught)))
      .finally(() => !cancelled && setLoading(false));
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "visible" || cursor.current === null) return;
      // Ask from a few seconds earlier so nothing slips between two asks; messages are matched by id.
      const since = new Date(Date.parse(cursor.current) - 5000).toISOString();
      api
        .get<ChatPage>(`/chat/rooms/${encodeURIComponent(roomKey)}/messages?since=${encodeURIComponent(since)}&seen=true`)
        .then((page) => {
          if (cancelled) return;
          track(page);
          if (page.messages.length) setMessages((current) => mergeMessages(current, page.messages));
        })
        .catch(() => undefined);
    }, POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [roomKey]);

  useEffect(() => {
    if (stick.current) bottom.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  useEffect(() => () => recording?.handle.cancel(), [recording]);

  useEffect(() => {
    if (!recording) return;
    const timer = window.setInterval(() => {
      setRecording((current) => (current ? { ...current, seconds: current.seconds + 1 } : current));
    }, 1000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recording !== null]);

  async function loadEarlier() {
    const oldest = messages[0];
    if (!oldest) return;
    stick.current = false;
    try {
      const page = await api.get<ChatPage>(`/chat/rooms/${encodeURIComponent(roomKey)}/messages?limit=40&before=${encodeURIComponent(oldest.created_at)}`);
      setMessages((current) => mergeMessages(current, page.messages));
      setHasMore(page.has_more);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  function add(message: ChatMessage) {
    stick.current = true;
    cursor.current = message.created_at > (cursor.current ?? "") ? message.created_at : cursor.current;
    setMessages((current) => mergeMessages(current, [message]));
  }

  async function sendText(event: FormEvent) {
    event.preventDefault();
    const body = text.trim();
    if (!body || sending) return;
    setSending(true);
    setError("");
    setNotice("");
    try {
      add(await api.post<ChatMessage>(`/chat/rooms/${encodeURIComponent(roomKey)}/messages`, { body }));
      setText("");
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setSending(false);
    }
  }

  async function sendFile(kind: "photo" | "video" | "voice", file: File, seconds = 0) {
    if (!rooms) return;
    const limit = kind === "photo" ? rooms.limits.photo_bytes : kind === "video" ? rooms.limits.video_bytes : rooms.limits.voice_bytes;
    if (file.size > limit) {
      setError(
        kind === "video"
          ? `${t("That video is")} ${mb(file.size)}. ${t("The limit is")} ${mb(limit)}. ${t("Record a shorter video, about 15 seconds.")}`
          : `${t("That file is too large. The limit is")} ${mb(limit)}.`,
      );
      return;
    }
    setSending(true);
    setError("");
    setNotice(kind === "video" ? t("Sending your video. This can take a minute on a slow network…") : t("Sending…"));
    try {
      const form = new FormData();
      form.append("kind", kind);
      form.append("file", file);
      form.append("caption", kind === "voice" ? "" : text.trim());
      form.append("duration", String(Math.round(seconds)));
      add(await api.postForm<ChatMessage>(`/chat/rooms/${encodeURIComponent(roomKey)}/media`, form));
      if (kind !== "voice") setText("");
      setNotice("");
    } catch (caught) {
      setNotice("");
      setError(errorMessage(caught));
    } finally {
      setSending(false);
    }
  }

  function picked(kind: "photo" | "video") {
    return (event: ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0];
      event.target.value = "";
      if (file) void sendFile(kind, file);
    };
  }

  async function beginRecording() {
    setError("");
    try {
      setRecording({ handle: await startRecording(), seconds: 0 });
    } catch (caught) {
      const name = caught instanceof DOMException ? caught.name : "";
      setError(t(RECORDING_ERRORS[name] ?? "Voice notes do not work on this phone or browser. Type a message instead."));
    }
  }

  async function finishRecording() {
    if (!recording) return;
    const { handle } = recording;
    setRecording(null);
    try {
      const { file, seconds } = await handle.stop();
      await sendFile("voice", file, seconds);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  useEffect(() => {
    if (recording && recording.seconds >= MAX_VOICE_SECONDS) void finishRecording();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recording?.seconds]);

  async function remove(message: ChatMessage) {
    if (!window.confirm(t("Remove this message for everyone?"))) return;
    try {
      await api.del(`/chat/messages/${message.id}`);
      setMessages((current) => mergeMessages(current, [{ ...message, deleted: true, body: null, media: null }]));
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  async function report(message: ChatMessage) {
    const reason = window.prompt(t("Why are you reporting this message? (optional)")) ;
    if (reason === null) return;
    try {
      await api.post(`/chat/messages/${message.id}/report`, { reason });
      setMessages((current) => mergeMessages(current, [{ ...message, reported_by_me: true }]));
      setNotice(t("Thank you. Staff in your area will look at it."));
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  async function mute(message: ChatMessage) {
    if (!window.confirm(`${t("Prevent")} ${message.sender.name} ${t("from posting for 24 hours?")}`)) return;
    try {
      await api.post(`/chat/users/${message.sender.id}/mute`, { room: roomKey, hours: 24 });
      setNotice(`${message.sender.name} ${t("cannot post for 24 hours.")}`);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  if (!user) return null;
  const room = rooms?.rooms.find((candidate) => candidate.key === roomKey);
  const roomLabel = (r: { name: string; unread: number }) => `${r.name}${r.unread ? ` (${r.unread})` : ""}`;
  const muted = rooms?.muted ?? false;

  return (
    <section className="dashboard-page community-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">{t("Community")}</p>
          <h1>{t("Community chat")}</h1>
          <p className="muted">{t("Talk with farmers, extension officers and your local government office. Share messages, voice notes, pictures and short videos.")}</p>
        </div>
      </div>
      <Alert kind="error">{roomError}</Alert>
      {rooms?.needs_profile && (
        <Alert kind="info">
          {t("Add your farm details to join the group for your local government area.")} <Link to="/farmer/register">{t("Add farm details")}</Link>
        </Alert>
      )}
      {muted && <Alert kind="error">{t("You cannot post in the community chat right now. Please contact your local government office.")}</Alert>}

      {rooms && rooms.rooms.length <= 4 ? (
        <div className="community-tabs" role="tablist">
          {rooms.rooms.map((candidate) => (
            <button key={candidate.key} type="button" role="tab" aria-selected={candidate.key === roomKey} className={candidate.key === roomKey ? "active" : ""} onClick={() => { chosen.current = true; setRoomKey(candidate.key); }}>
              {candidate.name}
              {candidate.unread > 0 && candidate.key !== roomKey && <span className="community-dot">{candidate.unread > 99 ? "99+" : candidate.unread}</span>}
            </button>
          ))}
        </div>
      ) : (
        rooms && (
          <label className="community-select">{t("Room")}
            <select value={roomKey} onChange={(event) => { chosen.current = true; setRoomKey(event.target.value); }}>
              {rooms.rooms.map((candidate) => <option key={candidate.key} value={candidate.key}>{roomLabel(candidate)}</option>)}
            </select>
          </label>
        )
      )}

      <div className="community-board">
        <div className="community-scroll" onScroll={(event) => {
          const box = event.currentTarget;
          stick.current = box.scrollHeight - box.scrollTop - box.clientHeight < 120;
        }}>
          {hasMore && <button type="button" className="button button-secondary community-earlier" onClick={() => void loadEarlier()}>{t("Show earlier messages")}</button>}
          {loading && <Spinner />}
          {!loading && messages.length === 0 && !error && (
            <p className="community-empty">{t("No messages yet. Say hello and start the conversation.")}</p>
          )}
          <ul className="community-list">
            {messages.map((message) => (
              <Bubble key={message.id} message={message} canModerate={canModerate} onRemove={remove} onReport={report} onMute={mute} />
            ))}
          </ul>
          <div ref={bottom} />
        </div>

        <Alert kind="error">{error}</Alert>
        {notice && <Alert kind="info">{notice}</Alert>}

        {recording ? (
          <div className="community-recording" role="status">
            <span className="community-rec-dot" aria-hidden /> {t("Recording")} {clock(recording.seconds)}
            <button type="button" className="button button-secondary" onClick={() => { recording.handle.cancel(); setRecording(null); }}><X size={16} /> {t("Cancel")}</button>
            <button type="button" className="button button-primary" onClick={() => void finishRecording()}><Send size={16} /> {t("Send")}</button>
          </div>
        ) : (
          <form className="community-composer" onSubmit={sendText}>
            <button type="button" className="community-tool" onClick={() => photoInput.current?.click()} disabled={sending || muted || !room} aria-label={t("Send a picture")}><Camera size={20} /></button>
            <button type="button" className="community-tool" onClick={() => videoInput.current?.click()} disabled={sending || muted || !room} aria-label={t("Send a video")}><Video size={20} /></button>
            <input
              value={text}
              onChange={(event) => setText(event.target.value)}
              maxLength={rooms?.limits.text ?? 2000}
              placeholder={muted ? t("You cannot post right now") : t("Write a message")}
              aria-label={t("Write a message")}
              disabled={muted || !room}
            />
            {text.trim() || !canRecord() ? (
              <button type="submit" className="community-send" disabled={sending || muted || !text.trim()} aria-label={t("Send")}><Send size={20} /></button>
            ) : (
              <button type="button" className="community-send" onClick={() => void beginRecording()} disabled={sending || muted || !room} aria-label={t("Record a voice note")}><Mic size={20} /></button>
            )}
            <input ref={photoInput} type="file" accept="image/*" hidden onChange={picked("photo")} />
            <input ref={videoInput} type="file" accept="video/*" hidden onChange={picked("video")} />
          </form>
        )}
        <p className="community-rules">
          <Square size={10} aria-hidden /> {t("Do not share your NIN, password or bank details here. Everyone in the room can see what you send. Staff can remove messages.")}
        </p>
      </div>
    </section>
  );
}

import { useCallback, useEffect, useState } from "react";
import { WifiOff } from "lucide-react";
import { useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";
import { flushQueue, onQueueChange, queuedFor } from "../lib/offline";

/** Shows when the phone is offline or entries are waiting, and sends them when the connection returns. */
export default function OfflineBanner() {
  const { user } = useAuth();
  const t = useT();
  const [online, setOnline] = useState(typeof navigator === "undefined" ? true : navigator.onLine);
  const [pending, setPending] = useState(0);
  const [message, setMessage] = useState("");

  const refresh = useCallback(() => setPending(queuedFor(user?.id).length), [user?.id]);
  const flush = useCallback(async () => {
    if (!user || !navigator.onLine || queuedFor(user.id).length === 0) return;
    const result = await flushQueue(user.id);
    refresh();
    if (result.sent || result.rejected) {
      setMessage(`${t("Sent")}: ${result.sent}${result.rejected ? ` · ${t("Not accepted by the server")}: ${result.rejected}` : ""}`);
      window.setTimeout(() => setMessage(""), 8000);
    }
  }, [user, refresh, t]);

  useEffect(() => {
    refresh();
    void flush();
    const goOnline = () => { setOnline(true); void flush(); };
    const goOffline = () => setOnline(false);
    window.addEventListener("online", goOnline);
    window.addEventListener("offline", goOffline);
    const off = onQueueChange(refresh);
    return () => {
      window.removeEventListener("online", goOnline);
      window.removeEventListener("offline", goOffline);
      off();
    };
  }, [flush, refresh]);

  if (online && pending === 0 && !message) return null;
  return (
    <div className="offline-banner print-hide" role="status">
      {!online && <span><WifiOff size={16} aria-hidden="true" /> {t("You are offline. You can still enter readings, farm records and prices. They will be sent when you are back online.")}</span>}
      {pending > 0 && <span>{t("Waiting to send")}: {pending}{online && <button type="button" onClick={() => void flush()}>{t("Send now")}</button>}</span>}
      {message && <span>{message}</span>}
    </div>
  );
}

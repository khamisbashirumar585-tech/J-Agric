import { FormEvent, useEffect, useState } from "react";
import { Alert } from "./ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { User } from "../lib/types";

/** The person's email address: add, change or remove it, confirm it, and choose whether to get notices. */
export default function EmailSettings() {
  const { user, refresh } = useAuth();
  const [email, setEmail] = useState(user?.email ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  useEffect(() => setEmail(user?.email ?? ""), [user?.email]);
  if (!user) return null;

  const confirmed = Boolean(user.email && user.email_verified);
  const changed = email.trim().toLowerCase() !== (user.email ?? "").toLowerCase();

  async function run(work: () => Promise<unknown>, success: string) {
    setBusy(true);
    setError("");
    setDone("");
    try {
      await work();
      await refresh();
      setDone(success);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function save(event: FormEvent) {
    event.preventDefault();
    const value = email.trim();
    void run(
      () => api.put<User>("/auth/email", { email: value || null }),
      value ? (user?.email_ready === false ? "Email address saved." : "Email address saved. We sent you a link to confirm it.") : "Email address removed.",
    );
  }

  return (
    <form className="table-card form-grid" onSubmit={save}>
      <h2 className="full-width">Email</h2>
      <Alert kind="error">{error}</Alert>
      {done && <Alert kind="success">{done}</Alert>}
      <label className="full-width">Email address
        <input type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="name@example.com" autoComplete="email" />
      </label>
      {user.email && !changed && (
        <p className="full-width muted">
          {confirmed ? "This address is confirmed." : "This address is not confirmed yet. Open the link in the email we sent you. Check the spam folder too."}
        </p>
      )}
      {user.email_ready === false && (
        <p className="full-width muted">The site cannot send email yet. Your address is saved and notices will start when it can.</p>
      )}
      <div className="full-width form-actions">
        <button className="button button-primary" disabled={busy || !changed}>{busy ? "Saving…" : "Save email"}</button>
        {user.email && !changed && !confirmed && user.email_ready !== false && (
          <button type="button" className="button button-secondary" disabled={busy} onClick={() => void run(() => api.post("/auth/email/resend", {}), "We sent you a new link. Check your inbox and spam folder.")}>
            Send the link again
          </button>
        )}
      </div>
      {confirmed && (
        <label className="full-width checkbox-row">
          <input type="checkbox" checked={user.email_notices !== false} disabled={busy} onChange={(event) => void run(() => api.put("/auth/email/preferences", { notices: event.target.checked }), event.target.checked ? "You will get notices by email." : "You will not get notices by email.")} />
          <span>Send my notices by email too (complaint updates, programmes and announcements)</span>
        </label>
      )}
    </form>
  );
}

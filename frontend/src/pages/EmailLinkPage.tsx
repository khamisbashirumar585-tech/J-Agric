import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Alert, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";

/** Opened from the link in an email: confirms the address, or stops notices. */
export default function EmailLinkPage({ mode }: { mode: "verify" | "unsubscribe" }) {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [state, setState] = useState<"working" | "done" | "failed">("working");
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!token) {
      setState("failed");
      setMessage("This link is incomplete. Open it again from the email, or ask for a new link in My account.");
      return;
    }
    let cancelled = false;
    api
      .post<{ email?: string }>(mode === "verify" ? "/auth/email/verify" : "/auth/email/unsubscribe", { token })
      .then((result) => {
        if (cancelled) return;
        setState("done");
        setMessage(result.email ?? "");
      })
      .catch((caught) => {
        if (cancelled) return;
        setState("failed");
        setMessage(errorMessage(caught));
      });
    return () => {
      cancelled = true;
    };
  }, [mode, token]);

  return (
    <section className="dashboard-page narrow">
      <div className="table-card">
        <h1>{mode === "verify" ? "Confirm your email" : "Stop email notices"}</h1>
        {state === "working" && <Spinner />}
        {state === "done" && (
          <>
            <Alert kind="success">
              {mode === "verify"
                ? `Thank you. ${message} is confirmed. You will now get your notices by email as well.`
                : `Done. We will not send notices to ${message} any more.`}
            </Alert>
            <p className="muted">
              {mode === "verify" ? "You can turn email notices off at any time in My account." : "You can turn them on again in My account, under Email."}
            </p>
          </>
        )}
        {state === "failed" && <Alert kind="error">{message}</Alert>}
        <p><Link to="/account">Go to My account</Link></p>
      </div>
    </section>
  );
}

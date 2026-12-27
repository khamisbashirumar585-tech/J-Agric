import { FormEvent, useState } from "react";
import { ArrowRight, Eye, EyeOff, LockKeyhole, Phone, ShieldCheck } from "lucide-react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { Alert } from "../components/ui";
import { errorMessage } from "../lib/api";
import { roleHome, useAuth } from "../lib/auth";

const NOT_STAFF = "This account is a farmer account. Farmers sign in on the main sign-in page.";

export default function AdminLoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, signIn, signOut } = useAuth();
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const from = (location.state as { from?: string } | null)?.from;

  if (user && user.role !== "farmer") {
    return <Navigate to={from && !from.startsWith("/admin/login") ? from : roleHome(user.role)} replace />;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const me = await signIn(phone, password);
      if (me.role === "farmer") {
        signOut();
        setError(NOT_STAFF);
        return;
      }
      navigate(from && !from.startsWith("/admin/login") ? from : roleHome(me.role), { replace: true });
    } catch (caught) {
      setError(errorMessage(caught, "Sign in failed. Please try again."));
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="auth-page">
      <div className="auth-card staff-card">
        <div className="auth-brand">
          <span className="brand-mark staff-mark" aria-hidden="true"><ShieldCheck size={22} /></span>
          <span><strong>J-AGRIC AI</strong><small>Staff access</small></span>
        </div>

        <div className="auth-heading">
          <h1>Administrator sign in</h1>
          <p>For LGA administrators, state administrators, extension officers and the super administrator.</p>
        </div>

        {user && user.role === "farmer" && (
          <div className="staff-note" role="status">
            <p>You are signed in as a farmer. Sign out to use a staff account.</p>
            <button className="button button-secondary" type="button" onClick={signOut}>Sign out</button>
          </div>
        )}

        <form onSubmit={handleSubmit} className="auth-form">
          <label htmlFor="phone">Staff phone number</label>
          <div className="input-with-icon">
            <Phone size={18} aria-hidden="true" />
            <input id="phone" name="phone" type="tel" value={phone} onChange={(event) => setPhone(event.target.value)} placeholder="08012345678" autoComplete="tel" required />
          </div>

          <label htmlFor="password">Password</label>
          <div className="input-with-icon">
            <LockKeyhole size={18} aria-hidden="true" />
            <input
              id="password"
              name="password"
              type={showPassword ? "text" : "password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Enter your password"
              autoComplete="current-password"
              required
            />
            <button className="password-toggle" type="button" aria-label={showPassword ? "Hide password" : "Show password"} onClick={() => setShowPassword((visible) => !visible)}>
              {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </div>

          <Alert kind="error">{error}</Alert>

          <button className="button button-primary auth-submit" type="submit" disabled={loading}>
            {loading ? "Signing in..." : "Sign in to the dashboard"}
            {!loading && <ArrowRight size={18} />}
          </button>
        </form>

        <p className="auth-help">
          Not staff? <Link to="/login">Farmer sign in</Link>
        </p>
      </div>
    </section>
  );
}

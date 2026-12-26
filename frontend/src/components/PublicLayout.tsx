import { useEffect, useState } from "react";
import { Bell, Languages, Leaf, LogOut, Menu, UserRound, X } from "lucide-react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { API_CONFIGURED, NOT_CONFIGURED_MESSAGE, api } from "../lib/api";
import { roleHome, useAuth } from "../lib/auth";
import { ROLE_LABELS } from "../lib/types";
import { useI18n } from "../lib/i18n";
import OfflineBanner from "./OfflineBanner";
import { ErrorBoundary } from "./ui";

export default function PublicLayout() {
  const [menuOpen, setMenuOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const location = useLocation();
  const navigate = useNavigate();
  const { user, signOut } = useAuth();
  const { lang, setLang, t } = useI18n();

  const closeMenu = () => setMenuOpen(false);
  const isLanding = location.pathname === "/";
  const isAdmin = user?.role === "lga_admin" || user?.role === "state_admin" || user?.role === "super_admin";
  const isStateLevel = user?.role === "state_admin" || user?.role === "super_admin";

  useEffect(() => {
    window.scrollTo(0, 0);
    closeMenu();
  }, [location.pathname]);

  useEffect(() => {
    if (!user) {
      setUnread(0);
      return;
    }
    let cancelled = false;
    const load = () => {
      api.get<{ count: number }>("/notifications/unread/count")
        .then((result) => !cancelled && setUnread(result.count))
        .catch(() => undefined);
    };
    load();
    const timer = window.setInterval(load, 60_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [user, location.pathname]);

  function handleSignOut() {
    signOut();
    closeMenu();
    navigate("/");
  }

  return (
    <div className="site-shell">
      <a className="skip-link" href="#main-content" onClick={(event) => { event.preventDefault(); document.getElementById("main-content")?.focus(); }}>Skip to main content</a>
      <header className="site-header print-hide">
        <div className="header-inner">
          <Link className="brand" to="/" onClick={closeMenu} aria-label="J-AGRIC AI home">
            <span className="brand-mark" aria-hidden="true"><Leaf size={22} /></span>
            <span>
              <strong>J-AGRIC AI</strong>
              <small>Jigawa State</small>
            </span>
          </Link>

          <button type="button" className="nav-lang" onClick={() => setLang(lang === "ha" ? "en" : "ha")} aria-label="Change language: English or Hausa">
            <Languages size={16} aria-hidden="true" /> {lang === "ha" ? "English" : "Hausa"}
          </button>

          <button
            className="menu-button"
            type="button"
            aria-expanded={menuOpen}
            aria-controls="primary-navigation"
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? <X size={22} /> : <Menu size={22} />}
            <span className="sr-only">Toggle navigation</span>
          </button>

          <nav id="primary-navigation" className={`primary-nav ${menuOpen ? "is-open" : ""}`} aria-label="Primary navigation">
            {isLanding && !user && (
              <>
                <a href="#services" onClick={closeMenu}>Services</a>
                <a href="#how-it-works" onClick={closeMenu}>How it works</a>
              </>
            )}
            {!isLanding && <Link to="/" onClick={closeMenu}>{t("Home")}</Link>}
            {user && <NavLink to={roleHome(user.role)} onClick={closeMenu}>{user.role === "farmer" ? t("My dashboard") : t("Dashboard")}</NavLink>}
            {user?.role === "farmer" && <NavLink to="/complaints/new" onClick={closeMenu}>{t("Report a problem")}</NavLink>}
            {!user && <NavLink to="/complaints/track" onClick={closeMenu}>{t("Track complaint")}</NavLink>}
            {(!user || user.role === "farmer") && <NavLink to="/ai-assistant" onClick={closeMenu}>{t("AI assistant")}</NavLink>}
            {(!user || user.role === "farmer") && <NavLink to="/crop-doctor" onClick={closeMenu}>{t("Crop Doctor")}</NavLink>}
            {(!user || user.role === "farmer") && <NavLink to="/storage" onClick={closeMenu}>{t("Storage")}</NavLink>}
            {user?.role === "farmer" && <NavLink to="/farm" onClick={closeMenu}>{t("Farm records")}</NavLink>}
            {user?.role === "farmer" && <NavLink to="/weather" onClick={closeMenu}>{t("Weather")}</NavLink>}
            {user?.role === "farmer" && <NavLink to="/markets" onClick={closeMenu}>{t("Market prices")}</NavLink>}
            {user?.role === "farmer" && <NavLink to="/inputs" onClick={closeMenu}>{t("Seed and fertiliser")}</NavLink>}
            {isAdmin && <NavLink to="/admin/operations" onClick={closeMenu}>{t("Operations")}</NavLink>}
            <NavLink to="/programmes" onClick={closeMenu}>{t("Programmes")}</NavLink>
            {isAdmin && <NavLink to="/admin/staff" onClick={closeMenu}>Staff</NavLink>}
            {isStateLevel && <NavLink to="/admin/programmes" onClick={closeMenu}>Manage programmes</NavLink>}
            {user && (
              <NavLink className="nav-bell" to="/notifications" onClick={closeMenu} aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`}>
                <Bell size={18} aria-hidden="true" />
                <span className="nav-bell-text">{t("Notifications")}</span>
                {unread > 0 && <span className="badge-count">{unread > 99 ? "99+" : unread}</span>}
              </NavLink>
            )}
            {user ? (
              <>
                <NavLink className="nav-user" to="/account" onClick={closeMenu} title={ROLE_LABELS[user.role]}>
                  <UserRound size={18} aria-hidden="true" /> {user.full_name.split(" ")[0]}
                </NavLink>
                <button type="button" className="nav-signout" onClick={handleSignOut}><LogOut size={16} aria-hidden="true" /> {t("Sign out")}</button>
              </>
            ) : (
              <>
                <NavLink to="/farmer/register" onClick={closeMenu}>{t("Register")}</NavLink>
                <NavLink className="nav-login" to="/login" onClick={closeMenu}>{t("Sign in")}</NavLink>
              </>
            )}
          </nav>
        </div>
      </header>

      {!API_CONFIGURED && (
        <div className="form-message form-error" role="alert" style={{ margin: 0, borderRadius: 0, textAlign: "center" }}>
          {NOT_CONFIGURED_MESSAGE} <Link to="/status">Open system check</Link>
        </div>
      )}
      <OfflineBanner />
      <main id="main-content" tabIndex={-1}>
        <ErrorBoundary key={location.pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>

      <footer className="site-footer print-hide" id="contact">
        <div className="footer-inner">
          <div>
            <div className="brand brand-footer">
              <span className="brand-mark" aria-hidden="true"><Leaf size={22} /></span>
              <span><strong>J-AGRIC AI</strong><small>Jigawa State</small></span>
            </div>
            <p>Digital agricultural information and citizen services.</p>
          </div>
          <div>
            <h2>Farmers</h2>
            <Link to="/farmer/register">Farmer registration</Link>
            <Link to="/complaints/track">Track a complaint</Link>
            <Link to="/ai-assistant">AI assistant</Link>
            <Link to="/crop-doctor">Crop Doctor</Link>
            <Link to="/storage">Storage monitor</Link>
            <Link to="/programmes">Government programmes</Link>
          </div>
          <div>
            <h2>Government staff</h2>
            <Link to="/login">Staff sign in</Link>
          </div>
        </div>
        <div className="footer-bottom">© {new Date().getFullYear()} J-AGRIC AI</div>
      </footer>
    </div>
  );
}

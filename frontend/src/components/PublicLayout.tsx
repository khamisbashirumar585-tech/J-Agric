import { useEffect, useMemo, useState } from "react";
import {
  ShieldCheck,
  Activity,
  Bell,
  Bot,
  ClipboardCheck,
  CloudSun,
  Ellipsis,
  IdCard,
  Languages,
  LayoutDashboard,
  LogOut,
  FileText,
  Megaphone,
  Menu,
  MessagesSquare,
  Mail,
  Moon,
  NotebookPen,
  PackageOpen,
  SearchCheck,
  Settings2,
  Sparkles,
  Sprout,
  Stethoscope,
  Store,
  Map as MapIcon,
  Sun,
  UserRound,
  Users,
  Warehouse,
  X,
  type LucideIcon,
} from "lucide-react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { API_CONFIGURED, NOT_CONFIGURED_MESSAGE, api } from "../lib/api";
import { roleHome, useAuth } from "../lib/auth";
import { ROLE_LABELS } from "../lib/types";
import { useI18n } from "../lib/i18n";
import { useMotion, useTheme } from "../lib/theme";
import AgriBackdrop from "./AgriBackdrop";
import Avatar from "./Avatar";
import LocationGate from "./LocationGate";
import PrivacyBanner from "./PrivacyBanner";
import OfflineBanner from "./OfflineBanner";
import { ErrorBoundary } from "./ui";

type NavItem = { to: string; label: string; icon: LucideIcon; group?: string };

/** How strongly the moving farm backdrop shows: loud on the front door, quiet on data-heavy pages. */
function backdropStrength(path: string, signedIn: boolean): number {
  if (path === "/") return 1;
  if (path.startsWith("/admin") || path.includes("dashboard") || path.startsWith("/officer")) return 0.35;
  if (path === "/login" || path === "/farmer/register" || !signedIn) return 0.8;
  return 0.5;
}

export default function PublicLayout() {
  const [menuOpen, setMenuOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [chatUnread, setChatUnread] = useState(0);
  const location = useLocation();
  const navigate = useNavigate();
  const { user, signOut } = useAuth();
  const { lang, setLang, t } = useI18n();
  const { theme, toggle: toggleTheme } = useTheme();
  const motion = useMotion();

  const isLanding = location.pathname === "/";
  const isFarmer = user?.role === "farmer";
  const isAdmin = user?.role === "lga_admin" || user?.role === "state_admin" || user?.role === "super_admin";
  const isStateLevel = user?.role === "state_admin" || user?.role === "super_admin";

  const closeAll = () => {
    setMenuOpen(false);
    setMoreOpen(false);
  };

  useEffect(() => {
    window.scrollTo(0, 0);
    closeAll();
  }, [location.pathname]);

  useEffect(() => {
    if (!moreOpen) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && setMoreOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [moreOpen]);

  useEffect(() => {
    if (!user) {
      setUnread(0);
      setChatUnread(0);
      return;
    }
    let cancelled = false;
    const load = () => {
      api.get<{ count: number }>("/notifications/unread/count")
        .then((result) => !cancelled && setUnread(result.count))
        .catch(() => undefined);
      api.get<{ count: number }>("/chat/unread/count")
        .then((result) => !cancelled && setChatUnread(result.count))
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
    closeAll();
    navigate("/");
  }

  // The signed-in menu: the first four go on the phone tab bar, everything shows in the side rail and "More".
  const items = useMemo<NavItem[]>(() => {
    if (!user) return [];
    const home: NavItem = { to: roleHome(user.role), label: isFarmer ? "My dashboard" : "Dashboard", icon: LayoutDashboard };
    if (isFarmer) {
      return [
        home,
        { to: "/ai-assistant", label: "AI assistant", icon: Bot, group: "Ask and diagnose" },
        { to: "/crop-doctor", label: "Crop Doctor", icon: Stethoscope, group: "Ask and diagnose" },
        { to: "/farm", label: "Farm records", icon: NotebookPen, group: "My farm" },
        { to: "/storage", label: "Storage", icon: Warehouse, group: "Ask and diagnose" },
        { to: "/weather", label: "Weather", icon: CloudSun, group: "My farm" },
        { to: "/markets", label: "Market prices", icon: Store, group: "My farm" },
        { to: "/inputs", label: "Seed and fertiliser", icon: PackageOpen, group: "My farm" },
        { to: "/complaints/new", label: "Report a problem", icon: ClipboardCheck, group: "Services" },
        { to: "/programmes", label: "Programmes", icon: Megaphone, group: "Services" },
        { to: "/community", label: "Community", icon: MessagesSquare, group: "Services" },
        { to: "/notifications", label: "Notifications", icon: Bell, group: "Services" },
      ];
    }
    const list: NavItem[] = [home];
    if (isAdmin) list.push({ to: "/admin/operations", label: "Operations", icon: Activity });
    if (isAdmin) list.push({ to: "/admin/reports", label: "Ministry report", icon: FileText });
    list.push({ to: "/admin/map", label: "Field map", icon: MapIcon });
    list.push({ to: "/programmes", label: "Programmes", icon: Megaphone });
    list.push({ to: "/community", label: "Community", icon: MessagesSquare });
    if (isAdmin) list.push({ to: "/admin/announce", label: "Announcements", icon: Mail });
    if (isAdmin) list.push({ to: "/admin/verification", label: "Verification", icon: ShieldCheck });
    if (isAdmin) list.push({ to: "/admin/id-cards", label: "ID cards", icon: IdCard });
    if (isAdmin) list.push({ to: "/admin/staff", label: "Staff", icon: Users });
    if (isStateLevel) list.push({ to: "/admin/ai-check", label: "AI check", icon: Sparkles });
    if (isStateLevel) list.push({ to: "/admin/hausa", label: "Hausa review", icon: Languages });
    if (isStateLevel) list.push({ to: "/admin/email-check", label: "Email check", icon: Mail });
    if (isStateLevel) list.push({ to: "/admin/programmes", label: "Manage programmes", icon: Settings2 });
    list.push({ to: "/notifications", label: "Notifications", icon: Bell });
    return list;
  }, [user, isFarmer, isAdmin, isStateLevel]);

  const tabItems = items.slice(0, 4);
  const groups = useMemo(() => {
    const order: string[] = [];
    const map: Record<string, NavItem[]> = {};
    for (const item of items) {
      const key = item.group ?? "";
      if (!map[key]) {
        map[key] = [];
        order.push(key);
      }
      map[key].push(item);
    }
    return order.map((key) => ({ key, list: map[key] }));
  }, [items]);

  const unreadBadge = unread > 0 ? <span className="badge-count">{unread > 99 ? "99+" : unread}</span> : null;
  const chatBadge = chatUnread > 0 ? <span className="badge-count">{chatUnread > 99 ? "99+" : chatUnread}</span> : null;
  const badgeFor = (to: string) => (to === "/notifications" ? unreadBadge : to === "/community" ? chatBadge : null);
  const initial = user?.full_name?.trim().charAt(0).toUpperCase() ?? "";

  return (
    <div className={`site-shell${user ? " has-rail" : ""}${location.pathname === "/ai-assistant" ? " is-chat" : ""}`}>
      <AgriBackdrop strength={backdropStrength(location.pathname, Boolean(user))} />
      <a className="skip-link" href="#main-content" onClick={(event) => { event.preventDefault(); document.getElementById("main-content")?.focus(); }}>{t("Skip to main content")}</a>

      <header className="site-header print-hide">
        <div className="header-inner">
          <Link className="brand" to="/" onClick={closeAll} aria-label="J-AGRIC AI home">
            <span className="brand-mark" aria-hidden="true"><Sprout size={20} /></span>
            <span>
              <strong>J-AGRIC AI</strong>
              <small>Jigawa State</small>
            </span>
          </Link>

          {!user && (
            <nav id="primary-navigation" className={`primary-nav ${menuOpen ? "is-open" : ""}`} aria-label="Primary navigation">
              {isLanding && (
                <>
                  <a href="#services" onClick={closeAll}>{t("Services")}</a>
                  <a href="#how-it-works" onClick={closeAll}>{t("How it works")}</a>
                </>
              )}
              {!isLanding && <Link to="/" onClick={closeAll}>{t("Home")}</Link>}
              <NavLink to="/crop-doctor" onClick={closeAll}>{t("Crop Doctor")}</NavLink>
              <NavLink to="/complaints/track" onClick={closeAll}>{t("Track complaint")}</NavLink>
              <NavLink to="/programmes" onClick={closeAll}>{t("Programmes")}</NavLink>
              <NavLink to="/farmer/register" onClick={closeAll}>{t("Register")}</NavLink>
            </nav>
          )}

          <span className="header-spacer" />

          <div className="header-tools">
            <button type="button" className="nav-lang" onClick={() => setLang(lang === "ha" ? "en" : "ha")} aria-label="Change language: English or Hausa">
              <Languages size={16} aria-hidden="true" /> <span className="lang-label">{lang === "ha" ? "English" : "Hausa"}</span>
            </button>
            <button
              type="button"
              className="tool-button"
              onClick={toggleTheme}
              aria-label={theme === "dark" ? t("Switch to light mode") : t("Switch to dark mode")}
              title={theme === "dark" ? t("Switch to light mode") : t("Switch to dark mode")}
            >
              {theme === "dark" ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
            </button>
            {user ? (
              <>
                <NavLink className="nav-bell" to="/notifications" aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`}>
                  <Bell size={18} aria-hidden="true" />
                  <span className="nav-bell-text">{t("Notifications")}</span>
                  {unreadBadge}
                </NavLink>
                <NavLink className="avatar-chip" to="/account" title={ROLE_LABELS[user.role]}>
                  {isFarmer ? <Avatar userId={user.id} name={user.full_name} size={26} /> : <span aria-hidden="true">{initial || <UserRound size={16} />}</span>}
                  <span>{user.full_name.split(" ")[0]}</span>
                </NavLink>
                <button type="button" className="nav-signout" onClick={handleSignOut}><LogOut size={16} aria-hidden="true" /> {t("Sign out")}</button>
              </>
            ) : (
              <>
                <NavLink className="primary-nav-login nav-login" to="/login" onClick={closeAll}>{t("Sign in")}</NavLink>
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
              </>
            )}
          </div>
        </div>
      </header>

      {!API_CONFIGURED && (
        <div className="form-message form-error setup-banner" role="alert">
          {NOT_CONFIGURED_MESSAGE} <Link to="/status">Open system check</Link>
        </div>
      )}
      <OfflineBanner />

      <div className="app-body">
        {user && (
          <aside className="app-rail print-hide" aria-label="Main menu">
            {groups.map(({ key, list }) => (
              <div key={key || "main"}>
                {key && <p className="rail-group">{t(key)}</p>}
                <ul className="rail-list">
                  {list.map((item) => (
                    <li key={item.to}>
                      <NavLink to={item.to} className="rail-link">
                        <item.icon size={19} aria-hidden="true" />
                        <span>{t(item.label)}</span>
                        {badgeFor(item.to)}
                      </NavLink>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            <p className="rail-group">{t("Account")}</p>
            <ul className="rail-list">
              <li>
                <NavLink to="/account" className="rail-link">
                  <UserRound size={19} aria-hidden="true" />
                  <span>{t("My account")}</span>
                </NavLink>
              </li>
            </ul>
          </aside>
        )}

        <div className="app-content">
          <main id="main-content" tabIndex={-1}>
            <ErrorBoundary key={location.pathname}>
              <PrivacyBanner />
              <LocationGate>
                <Outlet />
              </LocationGate>
            </ErrorBoundary>
          </main>

          <footer className="site-footer print-hide" id="contact">
            <div className="footer-inner">
              <div>
                <div className="brand brand-footer">
                  <span className="brand-mark" aria-hidden="true"><Sprout size={20} /></span>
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
                <Link to="/admin/login">Staff sign in</Link>
              </div>
            </div>
            <div className="footer-bottom">
              <span>© {new Date().getFullYear()} J-AGRIC AI · <Link to="/privacy">{t("Privacy notice")}</Link></span>
              <button type="button" className="motion-toggle" onClick={motion.toggle} aria-pressed={motion.on}>
                {motion.on ? t("Animated background: on") : t("Animated background: off")}
              </button>
            </div>
          </footer>
        </div>
      </div>

      {user && (
        <>
          <nav className="tabbar print-hide" aria-label="Quick menu">
            {tabItems.map((item) => (
              <NavLink key={item.to} to={item.to} className="tab-link">
                <item.icon size={22} aria-hidden="true" />
                <span>{t(item.label)}</span>
              </NavLink>
            ))}
            <button type="button" className="tab-link" aria-expanded={moreOpen} aria-haspopup="dialog" onClick={() => setMoreOpen((open) => !open)}>
              <Ellipsis size={22} aria-hidden="true" />
              <span>{t("More")}</span>
            </button>
          </nav>
          {moreOpen && (
            <>
              <div className="sheet-backdrop" onClick={() => setMoreOpen(false)} />
              <div className="more-sheet" role="dialog" aria-modal="true" aria-label={t("More")}>
                <div className="sheet-grip" aria-hidden="true" />
                <ul className="sheet-grid">
                  {items.map((item) => (
                    <li key={item.to}>
                      <NavLink to={item.to} className="sheet-tile" onClick={() => setMoreOpen(false)}>
                        <item.icon size={24} aria-hidden="true" />
                        <span>{t(item.label)}</span>
                        {badgeFor(item.to)}
                      </NavLink>
                    </li>
                  ))}
                  <li>
                    <NavLink to="/account" className="sheet-tile" onClick={() => setMoreOpen(false)}>
                      <UserRound size={24} aria-hidden="true" />
                      <span>{t("My account")}</span>
                    </NavLink>
                  </li>
                </ul>
                <div className="sheet-actions">
                  <button type="button" className="button button-secondary" onClick={handleSignOut}>
                    <LogOut size={16} aria-hidden="true" /> {t("Sign out")}
                  </button>
                </div>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}

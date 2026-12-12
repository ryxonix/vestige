import { useEffect, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";

import { useHealth } from "./hooks";
import { Icon } from "./components/Icon";
import Archive from "./pages/Archive";
import NewScan from "./pages/NewScan";
import Overview from "./pages/Overview";
import ScanDetail from "./pages/ScanDetail";
import Settings from "./pages/Settings";

const NAV = [
  { to: "/", label: "Overview", code: "01", end: true },
  { to: "/new", label: "New scan", code: "02", end: false },
  { to: "/scans", label: "Archive", code: "03", end: false },
  { to: "/settings", label: "Settings", code: "04", end: false },
];

function sectionFor(pathname: string): string {
  if (pathname === "/") return "Overview";
  if (pathname.startsWith("/new")) return "New scan";
  if (pathname.startsWith("/scans/")) return "Case file";
  if (pathname.startsWith("/scans")) return "Archive";
  if (pathname.startsWith("/settings")) return "Settings";
  return "Not found";
}

function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const date = now.toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
  const time = now.toLocaleTimeString("en-GB", { hour12: false });
  return (
    <span className="top-clock mono" title="Local time">
      {date} <span className="clock-sep">/</span> {time}
    </span>
  );
}

function Logo() {
  return (
    <svg
      className="brand-mark"
      width="30"
      height="30"
      viewBox="0 0 30 30"
      fill="none"
      aria-hidden="true"
    >
      <rect x="1" y="1" width="28" height="28" stroke="currentColor" strokeWidth="1.4" />
      <path d="M7.5 7.5L15 20.5L22.5 7.5" stroke="currentColor" strokeWidth="1.4" />
      <rect x="21" y="21" width="7" height="7" fill="#a43b25" />
    </svg>
  );
}

function Sidebar() {
  const health = useHealth(6000);
  const online = health.data?.ok === true;
  return (
    <aside className="sidebar">
      <Link to="/" className="brand" aria-label="Vestige overview">
        <Logo />
        <span className="brand-copy">
          <span className="brand-name">VESTIGE</span>
          <span className="brand-sub">extension evidence</span>
        </span>
      </Link>

      <nav className="nav" aria-label="Primary">
        <div className="nav-label">Workbench</div>
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) => `nav-item ${isActive ? "is-active" : ""}`}
          >
            <span className="nav-code">{item.code}</span>
            <span className="nav-text">{item.label}</span>
            <Icon name="chevronRight" size={12} className="nav-chevron" />
          </NavLink>
        ))}
      </nav>

      <div className="sidebar-spacer" />

      <div className="sidebar-note">
        <div className="sidebar-note-kicker">Evidence discipline</div>
        <p>
          Behavior, not intent. Every number is traceable to a captured object or
          an empty collection.
        </p>
      </div>

      <div className="sidebar-foot">
        <div className="rail-row">
          <span className={`status-dot ${online ? "is-online" : "is-offline"}`} />
          <span className="rail-key">engine</span>
          <span className="rail-value">{online ? "local" : health.loading ? "…" : "offline"}</span>
        </div>
        <div className="rail-row">
          <span className="rail-spacer" aria-hidden="true" />
          <span className="rail-key">store</span>
          <span className="rail-value rail-path" title={health.data?.data_root}>
            {health.data?.data_root ?? "…"}
          </span>
        </div>
        <div className="rail-row">
          <span className="rail-spacer" aria-hidden="true" />
          <span className="rail-key">build</span>
          <span className="rail-value">v{health.data?.version ?? "0.2.0"}</span>
        </div>
        <div className="rail-links">
          <a
            href="https://github.com/ryxonix/vestige"
            target="_blank"
            rel="noreferrer"
            className="rail-link"
          >
            source <Icon name="arrowUpRight" size={11} />
          </a>
          <a
            href="https://ryxonix.github.io/vestige/"
            target="_blank"
            rel="noreferrer"
            className="rail-link"
          >
            published evidence <Icon name="arrowUpRight" size={11} />
          </a>
        </div>
      </div>
    </aside>
  );
}

function Topbar() {
  const location = useLocation();
  const health = useHealth(4000);
  const running = health.data?.running;

  return (
    <div className="topbar">
      <div className="topbar-crumb mono">
        <span>VESTIGE</span>
        <span className="crumb-sep">/</span>
        <span className="crumb-current">{sectionFor(location.pathname)}</span>
      </div>
      <div className="topbar-side">
        <Clock />
        <span className="topbar-divider" aria-hidden="true" />
        {running ? (
          <Link to={`/scans/${running}`} className="engine-state is-busy">
            <span className="live-dot" />
            scan in progress
          </Link>
        ) : (
          <span className="engine-state">
            <span className="status-dot is-online" />
            127.0.0.1 · engine ready
          </span>
        )}
      </div>
    </div>
  );
}

function MobileNav() {
  return (
    <nav className="mobile-nav" aria-label="Primary">
      {NAV.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.end}
          className={({ isActive }) => `mobile-nav-item ${isActive ? "is-active" : ""}`}
        >
          <span className="nav-code">{item.code}</span>
          <span>{item.label}</span>
        </NavLink>
      ))}
    </nav>
  );
}

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
  }, [pathname]);
  return null;
}

export default function App() {
  return (
    <div className="app-shell">
      <Sidebar />
      <div className="app-main">
        <Topbar />
        <MobileNav />
        <ScrollToTop />
        <main className="app-content">
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/new" element={<NewScan />} />
            <Route path="/scans" element={<Archive />} />
            <Route path="/scans/:scanId" element={<ScanDetail />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

function NotFound() {
  return (
    <div className="page">
      <div className="empty-ledger">
        <div className="kicker">404 · no such file</div>
        <h2>This page is not in the ledger.</h2>
        <p className="muted">The address does not match any view on this machine.</p>
        <Link className="btn btn-primary" to="/">
          Return to overview
        </Link>
      </div>
    </div>
  );
}

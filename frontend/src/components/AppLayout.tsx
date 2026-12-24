import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router";

import { useSession } from "../auth/session";

interface NavItem {
  to: string;
  label: string;
  icon: string;
  show: boolean;
}

const ICONS: Record<string, string> = {
  dashboard: "M3 10.5L10 4l7 6.5V17a1 1 0 01-1 1h-4v-5H8v5H4a1 1 0 01-1-1z",
  assets: "M3 6.5L10 3l7 3.5v7L10 17l-7-3.5zM3 6.5L10 10l7-3.5M10 10v7",
  reservations: "M5 3v3M15 3v3M3.5 8h13M4 5h12a1 1 0 011 1v10a1 1 0 01-1 1H4a1 1 0 01-1-1V6a1 1 0 011-1z",
  loans: "M4 10h9M10 6l4 4-4 4M16 4v12",
  maintenance: "M13.5 3.5a3.5 3.5 0 00-4.4 4.4L3.5 13.5l3 3 5.6-5.6a3.5 3.5 0 004.4-4.4l-2 2-2-.5-.5-2z",
  audit: "M6 3h6l4 4v10H6zM12 3v4h4M8 10h6M8 13h6",
  transfers: "M6 4v10M3 11l3 3 3-3M14 16V6M11 9l3-3 3 3",
  admin: "M10 10a3 3 0 100-6 3 3 0 000 6zM4 17a6 6 0 0112 0",
};

function Icon({ name }: { name: string }) {
  return (
    <svg viewBox="0 0 20 20" className="size-5 shrink-0" aria-hidden>
      <path d={ICONS[name]} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function AppLayout() {
  const { user, isAdmin, isStaffAnywhere, isManagerAnywhere, logout, expired } = useSession();
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const menuButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      menuButton.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const items: NavItem[] = [
    { to: "/", label: "Dashboard", icon: "dashboard", show: true },
    { to: "/assets", label: "Inventory", icon: "assets", show: true },
    { to: "/reservations", label: "Reservations", icon: "reservations", show: true },
    { to: "/loans", label: "Loans", icon: "loans", show: true },
    { to: "/maintenance", label: "Maintenance", icon: "maintenance", show: true },
    { to: "/audit", label: "Audit trail", icon: "audit", show: isManagerAnywhere },
    { to: "/transfers", label: "Import & export", icon: "transfers", show: isStaffAnywhere },
    { to: "/admin", label: "Administration", icon: "admin", show: isManagerAnywhere },
  ];

  const roleSummary = isAdmin
    ? "System administrator"
    : (user?.memberships ?? []).map((m) => `${m.department_code.toUpperCase()} · ${m.role}`).join(", ") || "No department";

  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-0.5 px-3">
      {items
        .filter((i) => i.show)
        .map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === "/"}
            onClick={() => setOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                isActive ? "bg-white/12 text-white" : "text-brand-100/85 hover:bg-white/6 hover:text-white"
              }`
            }
          >
            <Icon name={item.icon} />
            {item.label}
          </NavLink>
        ))}
    </nav>
  );

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[15.5rem_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2">
        Skip to content
      </a>
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-brand-900 py-5 transition-[transform,visibility] lg:visible lg:sticky lg:top-0 lg:h-screen lg:w-auto lg:translate-x-0 ${
          open ? "translate-x-0" : "invisible -translate-x-full"
        }`}
      >
        <div className="mb-6 flex items-center gap-2.5 px-6">
          <img src="/favicon.svg" alt="" className="size-8" />
          <div className="leading-tight">
            <p className="text-sm font-semibold text-white">Campus Asset Hub</p>
            <p className="text-xs text-brand-100/70">Equipment &amp; lending</p>
          </div>
        </div>
        {nav}
        <div className="mt-auto border-t border-white/10 px-6 pt-4">
          <p className="truncate text-sm font-medium text-white">{user?.display_name}</p>
          <p className="truncate text-xs text-brand-100/70" title={roleSummary}>
            {roleSummary}
          </p>
          <div className="mt-3 flex gap-3 text-xs">
            <NavLink to="/account" onClick={() => setOpen(false)} className="text-brand-100 hover:text-white">
              Account
            </NavLink>
            <button
              type="button"
              className="text-brand-100 hover:text-white"
              onClick={async () => {
                await logout();
                navigate("/login");
              }}
            >
              Sign out
            </button>
          </div>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-brand-900/40 lg:hidden" aria-hidden onClick={() => setOpen(false)} />}

      <div className="min-w-0">
        <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-line bg-surface/90 px-4 py-3 backdrop-blur lg:hidden">
          <button
            ref={menuButton}
            type="button"
            className="rounded-md p-1.5 text-ink hover:bg-canvas"
            aria-label={open ? "Close navigation" : "Open navigation"}
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            <svg viewBox="0 0 20 20" className="size-6" aria-hidden>
              <path d="M3 6h14M3 10h14M3 14h14" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
            </svg>
          </button>
          <span className="font-semibold">Campus Asset Hub</span>
        </header>
        {expired && (
          <div role="alert" className="border-b border-amber-200 bg-amber-50 px-6 py-2 text-sm text-amber-900">
            Your session expired. Please sign in again.
          </div>
        )}
        <main id="main" className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

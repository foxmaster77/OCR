import { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  Activity,
  Building2,
  FileCheck2,
  FileSpreadsheet,
  FlaskConical,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Package,
  ScanLine,
  Shield,
  Sun,
  X,
} from "lucide-react";
import type { HealthStatus, UserRecord } from "../types/api";

interface LayoutProps {
  health: HealthStatus | null;
  user: UserRecord;
  onLogout: () => void;
  darkMode: boolean;
  onToggleDark: () => void;
  children: React.ReactNode;
}

const BASE_NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/upload", label: "Scan invoice", icon: ScanLine },
  { to: "/review", label: "OCR review", icon: FileCheck2 },
  { to: "/invoices", label: "Invoice history", icon: History },
  { to: "/inventory", label: "Inventory", icon: Package },
  { to: "/suppliers", label: "Suppliers", icon: Building2 },
  { to: "/reports", label: "Reports", icon: FileSpreadsheet },
  { to: "/research-lab", label: "Research Lab", icon: FlaskConical },
];

export function Layout({ health, user, onLogout, darkMode, onToggleDark, children }: LayoutProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const navItems =
    user.role === "ADMIN"
      ? [...BASE_NAV_ITEMS, { to: "/security", label: "Security", icon: Shield }]
      : BASE_NAV_ITEMS;

  const navContent = (
    <nav className="flex flex-col gap-1 px-3 py-4" aria-label="Main navigation">
      {navItems.map(({ to, label, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === "/"}
          onClick={() => setMobileOpen(false)}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
              isActive
                ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                : "text-slate-300 hover:bg-navy-800 hover:text-white border border-transparent"
            }`
          }
        >
          <Icon className="h-4 w-4 shrink-0" />
          <span>{label}</span>
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-clinical-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col justify-between bg-navy-900 text-white lg:flex">
        <div>
          <div className="flex items-center gap-3 border-b border-navy-800 px-5 py-5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500 font-bold text-navy-950 shadow-sm">
              P
            </div>
            <div>
              <div className="text-sm font-bold tracking-wider">PHARMA OCR</div>
              <div className="text-[11px] uppercase tracking-widest text-emerald-300/90">
                Invoice Intelligence
              </div>
            </div>
          </div>
          {navContent}
        </div>
        <div className="border-t border-navy-800 p-4 text-xs text-slate-300">
          <div className="flex items-center gap-2">
            <span
              className={`h-2 w-2 rounded-full ${
                health?.database_connected ? "bg-emerald-400" : "bg-amber-400"
              }`}
            />
            <span className="font-medium text-white">Local CPU Engine</span>
          </div>
          <div className="mt-1 text-[11px] text-slate-400">
            {health ? `${health.ocr_backend}` : "Connecting..."}
          </div>
          <div className="mt-1 text-[11px] text-slate-400">
            RBAC Active · {user.role}
          </div>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="w-64 bg-navy-900 text-white shadow-xl">
            <div className="flex items-center justify-between border-b border-navy-800 px-4 py-4">
              <span className="text-sm font-bold tracking-wider">PHARMA OCR</span>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                className="rounded p-1 text-slate-300 hover:bg-navy-800"
                aria-label="Close navigation"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {navContent}
          </div>
          <div className="flex-1 bg-slate-900/50 backdrop-blur-xs" onClick={() => setMobileOpen(false)} />
        </div>
      )}

      {/* Main Content Shell */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white/85 px-4 py-3 backdrop-blur-md dark:border-slate-800 dark:bg-slate-900/85 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-lg border border-slate-200 p-2 text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="hidden items-center gap-2 text-xs text-slate-500 dark:text-slate-400 sm:flex">
              <Activity className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              <span>
                {health
                  ? `API ${health.status.toUpperCase()} · DB ${health.database_connected ? "Connected" : "Offline"} · OCR ${
                      health.ocr_warmed ? "Warmed" : "Lazy Ready"
                    }`
                  : "Checking backend health..."}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span className="hidden rounded-lg bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300 sm:inline-flex">
              {user.username} ({user.role})
            </span>
            <button
              type="button"
              onClick={onToggleDark}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700"
            >
              {darkMode ? <Sun className="h-3.5 w-3.5 text-amber-400" /> : <Moon className="h-3.5 w-3.5" />}
              <span>{darkMode ? "Light" : "Dark"}</span>
            </button>
            <button
              type="button"
              onClick={onLogout}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300"
              aria-label="Sign out"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Sign out</span>
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1600px] flex-1 p-4 sm:p-6">{children}</main>
      </div>
    </div>
  );
}

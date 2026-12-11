import { useState } from "react";
import { Lock, ShieldCheck, UserPlus } from "lucide-react";
import { api } from "../api/client";
import type { UserRecord } from "../types/api";

interface AuthGateProps {
  setupRequired: boolean;
  backendUnavailable?: boolean;
  onAuthenticated: (user: UserRecord) => void;
}

export function AuthGate({ setupRequired, backendUnavailable = false, onAuthenticated }: AuthGateProps) {
  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const res = setupRequired
        ? await api.setupAdmin({ username: username.trim(), full_name: fullName.trim(), password })
        : await api.login({ username: username.trim(), password });
      onAuthenticated(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-clinical-50 px-4 py-10 dark:bg-slate-950">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-navy-900 text-emerald-400 dark:bg-emerald-600 dark:text-white">
            {setupRequired ? <UserPlus className="h-5 w-5" /> : <Lock className="h-5 w-5" />}
          </div>
          <div>
            <div className="text-xs font-semibold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
              PHARMA OCR · Local Access Control
            </div>
            <h1 className="font-serif text-2xl font-semibold text-navy-900 dark:text-white">
              {setupRequired ? "Initial administrator setup" : "Department sign in"}
            </h1>
          </div>
        </div>

        <p className="mt-3 text-xs text-slate-600 dark:text-slate-400">
          {setupRequired
            ? "Create the first local department Administrator account. No default passwords exist in code."
            : "Sign in with your assigned department credentials. All sessions expire automatically and execute locally."}
        </p>

        {backendUnavailable && (
          <div
            role="status"
            className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200"
          >
            <div className="font-semibold">Local FastAPI + PaddleOCR Backend Not Connected</div>
            <p className="mt-1">
              This static web UI requires the local Python backend for OCR, authentication, and SQLite storage. Launch{" "}
              <code className="rounded bg-amber-100 px-1 py-0.5 dark:bg-amber-900/60">.\start.ps1</code> on Windows and open{" "}
              <code className="rounded bg-amber-100 px-1 py-0.5 dark:bg-amber-900/60">http://localhost:5173</code>, or
              configure <code className="rounded bg-amber-100 px-1 py-0.5 dark:bg-amber-900/60">/api/(.*)</code> rewrites to a running backend.
            </p>
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300"
          >
            {error}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-4">
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300">Username</span>
            <input
              type="text"
              required
              autoFocus
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder={setupRequired ? "e.g., pharmacy_admin" : "Enter username"}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500/40 dark:border-slate-700 dark:bg-slate-800"
            />
          </label>

          {setupRequired && (
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300">Full name</span>
              <input
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="e.g., Chief Pharmacist"
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500/40 dark:border-slate-700 dark:bg-slate-800"
              />
            </label>
          )}

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-slate-700 dark:text-slate-300">Password</span>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={setupRequired ? "Min 8 chars, include letter & digit" : "Enter password"}
              className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500/40 dark:border-slate-700 dark:bg-slate-800"
            />
          </label>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-xl bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-navy-800 disabled:opacity-50 dark:bg-emerald-600 dark:hover:bg-emerald-500"
          >
            {submitting
              ? "Verifying..."
              : setupRequired
                ? "Create administrator & continue"
                : "Sign in"}
          </button>
        </form>

        <div className="mt-6 flex items-center gap-2 border-t border-slate-100 pt-4 text-[11px] text-slate-500 dark:border-slate-800">
          <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-600" />
          <span>PBKDF2-SHA256 hashed credentials · Server-side RBAC · 100% Local SQLite</span>
        </div>
      </div>
    </div>
  );
}

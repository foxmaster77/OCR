import { useEffect, useState } from "react";
import { Shield, ShieldAlert, UserPlus } from "lucide-react";
import { api } from "../api/client";
import type { SecurityEventRecord, UserRecord, UserRole } from "../types/api";

export function SecurityAdminPage() {
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [events, setEvents] = useState<SecurityEventRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState<UserRole>("OPERATOR");
  const [password, setPassword] = useState("");

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [u, ev] = await Promise.all([api.listUsers(), api.listSecurityEvents(50)]);
      setUsers(u);
      setEvents(ev);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load security administration data");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      await api.createUser({ username: username.trim(), full_name: fullName.trim(), role, password });
      setNotice(`Created ${role} account '${username.trim()}'.`);
      setUsername("");
      setFullName("");
      setPassword("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
    }
  };

  const toggleActive = async (u: UserRecord) => {
    setError(null);
    try {
      await api.updateUser(u.id, { is_active: !u.is_active });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="text-xs font-semibold uppercase tracking-widest text-emerald-700 dark:text-emerald-400">
          Administrator Console
        </p>
        <h1 className="mt-1 font-serif text-3xl font-semibold text-navy-900 dark:text-white">
          Access control &amp; security audit
        </h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Manage local department roles (ADMIN, OPERATOR, AUDITOR) and inspect security &amp; backup events.
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </div>
      )}

      <form
        onSubmit={(e) => void handleCreateUser(e)}
        className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900 sm:grid-cols-2 lg:grid-cols-5"
      >
        <input
          type="text"
          required
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          placeholder="Username (min 3 chars)"
          className="min-w-0 rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
        />
        <input
          type="text"
          required
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          placeholder="Full name"
          className="min-w-0 rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
        />
        <select
          value={role}
          onChange={(e) => setRole(e.target.value as UserRole)}
          className="min-w-0 rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
        >
          <option value="OPERATOR">Store Operator</option>
          <option value="AUDITOR">Read-Only Auditor</option>
          <option value="ADMIN">Administrator</option>
        </select>
        <input
          type="password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Password (letter + digit, 8+)"
          className="min-w-0 rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
        />
        <button
          type="submit"
          className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 dark:bg-emerald-600"
        >
          <UserPlus className="h-3.5 w-3.5" />
          Provision user
        </button>
      </form>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center gap-2 text-sm font-semibold text-navy-900 dark:text-white">
            <Shield className="h-4 w-4 text-emerald-600" />
            Department Users ({users.length})
          </div>
          <table className="mt-3 w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 uppercase text-slate-500 dark:border-slate-800">
                <th className="py-2 pr-3">Username</th>
                <th className="py-2 pr-3">Role</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={4} className="py-6 text-center text-slate-400">
                    Loading users...
                  </td>
                </tr>
              ) : (
                users.map((u) => (
                  <tr key={u.id} className="border-b border-slate-100 last:border-none dark:border-slate-800">
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-navy-900 dark:text-white">{u.username}</div>
                      <div className="text-[11px] text-slate-500">{u.full_name}</div>
                    </td>
                    <td className="py-2.5 pr-3 font-mono font-semibold">{u.role}</td>
                    <td className="py-2.5 pr-3">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                          u.is_active ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-600"
                        }`}
                      >
                        {u.is_active ? "ACTIVE" : "DISABLED"}
                      </span>
                    </td>
                    <td className="py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => void toggleActive(u)}
                        className="rounded border border-slate-200 px-2 py-1 text-[11px] font-medium hover:bg-slate-100 dark:border-slate-700"
                      >
                        {u.is_active ? "Disable" : "Enable"}
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center gap-2 text-sm font-semibold text-navy-900 dark:text-white">
            <ShieldAlert className="h-4 w-4 text-amber-600" />
            Security &amp; Audit Events
          </div>
          <div className="mt-3 max-h-72 space-y-2 overflow-y-auto text-xs">
            {events.map((ev) => (
              <div key={ev.id} className="rounded-lg bg-slate-50 px-3 py-2 dark:bg-slate-800/60">
                <div className="flex justify-between font-mono text-[11px]">
                  <span className="font-semibold text-navy-900 dark:text-white">{ev.event_type}</span>
                  <span className="text-slate-400">{new Date(ev.created_at).toLocaleString()}</span>
                </div>
                <div className="mt-0.5 text-slate-600 dark:text-slate-300">
                  {ev.username || "anonymous"} ({ev.role || "—"}) · {ev.detail || ""}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

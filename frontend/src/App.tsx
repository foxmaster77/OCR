import { Suspense, lazy, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { api } from "./api/client";
import { Layout } from "./components/Layout";
import { AuthGate } from "./pages/AuthGate";
import type { AuthStatusResponse, HealthStatus, UserRecord } from "./types/api";

const DashboardPage = lazy(() => import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const UploadPage = lazy(() => import("./pages/UploadPage").then((m) => ({ default: m.UploadPage })));
const ReviewWorkspacePage = lazy(() =>
  import("./pages/ReviewWorkspacePage").then((m) => ({ default: m.ReviewWorkspacePage }))
);
const InvoicesPage = lazy(() => import("./pages/InvoicesPage").then((m) => ({ default: m.InvoicesPage })));
const InventoryPage = lazy(() => import("./pages/InventoryPage").then((m) => ({ default: m.InventoryPage })));
const SuppliersPage = lazy(() => import("./pages/SuppliersPage").then((m) => ({ default: m.SuppliersPage })));
const ReportsPage = lazy(() => import("./pages/ReportsPage").then((m) => ({ default: m.ReportsPage })));
const ResearchLabPage = lazy(() => import("./pages/ResearchLabPage").then((m) => ({ default: m.ResearchLabPage })));
const SecurityAdminPage = lazy(() =>
  import("./pages/SecurityAdminPage").then((m) => ({ default: m.SecurityAdminPage }))
);

function RouteFallback() {
  return (
    <div
      role="status"
      aria-live="polite"
      className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900"
    >
      Loading workspace...
    </div>
  );
}

export function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [authState, setAuthState] = useState<AuthStatusResponse | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [backendUnavailable, setBackendUnavailable] = useState(false);
  const [darkMode, setDarkMode] = useState(false);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", darkMode);
  }, [darkMode]);

  useEffect(() => {
    void api.health().then(setHealth).catch(() => setHealth(null));
    void api
      .authStatus()
      .then((res) => {
        setBackendUnavailable(false);
        setAuthState(res);
      })
      .catch(() => {
        setBackendUnavailable(true);
        setAuthState({ setup_required: false, authenticated: false, user: null });
      })
      .finally(() => setAuthLoading(false));
  }, []);

  const handleAuthenticated = (user: UserRecord) => {
    setAuthState({ setup_required: false, authenticated: true, user });
  };

  const handleLogout = () => {
    void api.logout().finally(() => {
      setAuthState((prev) => ({
        setup_required: prev?.setup_required ?? false,
        authenticated: false,
        user: null,
      }));
    });
  };

  if (authLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-clinical-50 text-sm text-slate-500 dark:bg-slate-950">
        Verifying local session...
      </div>
    );
  }

  if (!authState?.authenticated || !authState.user) {
    return (
      <AuthGate
        setupRequired={Boolean(authState?.setup_required)}
        backendUnavailable={backendUnavailable}
        onAuthenticated={handleAuthenticated}
      />
    );
  }

  return (
    <BrowserRouter>
      <Layout
        health={health}
        user={authState.user}
        onLogout={handleLogout}
        darkMode={darkMode}
        onToggleDark={() => setDarkMode((d) => !d)}
      >
        <Suspense fallback={<RouteFallback />}>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/upload" element={<UploadPage />} />
            <Route path="/review" element={<ReviewWorkspacePage userRole={authState.user.role} />} />
            <Route path="/review/:id" element={<ReviewWorkspacePage userRole={authState.user.role} />} />
            <Route path="/invoices" element={<InvoicesPage />} />
            <Route path="/inventory" element={<InventoryPage />} />
            <Route path="/suppliers" element={<SuppliersPage userRole={authState.user.role} />} />
            <Route path="/reports" element={<ReportsPage userRole={authState.user.role} />} />
            <Route path="/research-lab" element={<ResearchLabPage />} />
            {authState.user.role === "ADMIN" && <Route path="/security" element={<SecurityAdminPage />} />}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </Layout>
    </BrowserRouter>
  );
}

export default App;

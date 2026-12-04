import { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { api } from "./api/client";
import { Layout } from "./components/Layout";
import { DashboardPage } from "./pages/DashboardPage";
import { InventoryPage } from "./pages/InventoryPage";
import { InvoicesPage } from "./pages/InvoicesPage";
import { ReportsPage } from "./pages/ReportsPage";
import { ResearchLabPage } from "./pages/ResearchLabPage";
import { ReviewWorkspacePage } from "./pages/ReviewWorkspacePage";
import { SuppliersPage } from "./pages/SuppliersPage";
import { UploadPage } from "./pages/UploadPage";
import type { HealthStatus } from "./types/api";

export function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [darkMode, setDarkMode] = useState(false);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", darkMode);
  }, [darkMode]);

  useEffect(() => {
    void api.health().then(setHealth).catch(() => setHealth(null));
  }, []);

  return (
    <BrowserRouter>
      <Layout health={health} darkMode={darkMode} onToggleDark={() => setDarkMode((d) => !d)}>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/upload" element={<UploadPage />} />
          <Route path="/review" element={<ReviewWorkspacePage />} />
          <Route path="/review/:id" element={<ReviewWorkspacePage />} />
          <Route path="/invoices" element={<InvoicesPage />} />
          <Route path="/inventory" element={<InventoryPage />} />
          <Route path="/suppliers" element={<SuppliersPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/research-lab" element={<ResearchLabPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}

export default App;

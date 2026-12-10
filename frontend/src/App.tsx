import { QueryClientProvider } from "@tanstack/react-query";
import { Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/layout/AppShell";
import { ThemeProvider } from "@/hooks/useTheme";
import { DashboardPage } from "@/pages/DashboardPage";
import { DataPreviewPage } from "@/pages/DataPreviewPage";
import { JobWizardPage } from "@/pages/JobWizardPage";
import { MasterConversionPage } from "@/pages/MasterConversionPage";
import { NewProcessingPage } from "@/pages/NewProcessingPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { ValidationReportsPage } from "@/pages/ValidationReportsPage";
import { queryClient } from "@/services/queryClient";

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DashboardPage />} />
        <Route path="new" element={<NewProcessingPage />} />
        <Route path="convert" element={<MasterConversionPage />} />
        {/* The job id lives in the URL so a refresh resumes the right step. */}
        <Route path="jobs/:jobId" element={<JobWizardPage />} />
        <Route path="jobs/:jobId/preview" element={<DataPreviewPage />} />
        <Route path="jobs/:jobId/reports" element={<ValidationReportsPage />} />
        <Route path="preview" element={<DataPreviewPage />} />
        <Route path="reports" element={<ValidationReportsPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="dashboard" element={<Navigate to="/" replace />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <AppRoutes />
      </ThemeProvider>
    </QueryClientProvider>
  );
}

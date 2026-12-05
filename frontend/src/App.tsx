import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { DemoProvider } from './context/DemoContext';
import { ProtectedRoute, AdminRoute, PublicOnlyRoute } from './components/auth/RouteGuards';

import { LandingPage } from './pages/public/LandingPage';
import { SignInPage } from './pages/public/SignInPage';
import { SignUpPage } from './pages/public/SignUpPage';
import { PrivacyPage } from './pages/public/PrivacyPage';
import { TermsPage } from './pages/public/TermsPage';

import { UserLayout } from './components/layout/UserLayout';
import { AdminLayout } from './components/layout/AdminLayout';

import { MyDayPage } from './pages/user/MyDayPage';
import { DailyCheckinPage } from './pages/user/DailyCheckinPage';
import { MyProgressPage } from './pages/user/MyProgressPage';
import { UserBehaviouralInsightsPage } from './pages/user/UserBehaviouralInsightsPage';
import { UserWhatIfPage } from './pages/user/UserWhatIfPage';
import { AskTwinPage } from './pages/user/AskTwinPage';
import { SuggestionsPage } from './pages/user/SuggestionsPage';
import { MyHistoryPage } from './pages/user/MyHistoryPage';
import { UserSettingsPage } from './pages/user/UserSettingsPage';

import { AdminOverviewPage } from './pages/admin/AdminOverviewPage';
import { AdminUsersPage } from './pages/admin/AdminUsersPage';
import { AdminAuditPage } from './pages/admin/AdminAuditPage';
import { AdminAnalyticsPage } from './pages/admin/AdminAnalyticsPage';
import { AdminSecurityPage } from './pages/admin/AdminSecurityPage';
import { AdminHealthPage } from './pages/admin/AdminHealthPage';
import { AdminConfigurationPage } from './pages/admin/AdminConfigurationPage';

import { BehaviouralInsightsPage } from './pages/BehaviouralInsightsPage';
import { DriftDetectionPage } from './pages/DriftDetectionPage';
import { RecommendationsPage } from './pages/RecommendationsPage';
import { SimulationPage } from './pages/SimulationPage';
import { AgentWorkspacePage } from './pages/AgentWorkspacePage';
import { ExecutionHistoryPage } from './pages/ExecutionHistoryPage';

export function AppRoutes() {
  return (
    <Routes>
      {/* Public Routes */}
      <Route path="/" element={<LandingPage />} />
      <Route
        path="/signin"
        element={
          <PublicOnlyRoute>
            <SignInPage />
          </PublicOnlyRoute>
        }
      />
      <Route
        path="/signup"
        element={
          <PublicOnlyRoute>
            <SignUpPage />
          </PublicOnlyRoute>
        }
      />
      <Route path="/privacy" element={<PrivacyPage />} />
      <Route path="/terms" element={<TermsPage />} />

      {/* Personal User Workspace (9-Module Consumer Experience) */}
      <Route
        path="/app"
        element={
          <ProtectedRoute>
            <UserLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<MyDayPage />} />
        <Route path="checkin" element={<DailyCheckinPage />} />
        <Route path="progress" element={<MyProgressPage />} />
        <Route path="insights" element={<UserBehaviouralInsightsPage />} />
        <Route path="what-if" element={<UserWhatIfPage />} />
        <Route path="ask" element={<AskTwinPage />} />
        <Route path="suggestions" element={<SuggestionsPage />} />
        <Route path="history" element={<MyHistoryPage />} />
        <Route path="settings" element={<UserSettingsPage />} />
        <Route path="patterns" element={<Navigate to="/app/insights" replace />} />
      </Route>

      {/* Administrator Technical & Operational Console (Strictly Role-Separated) */}
      <Route
        path="/admin"
        element={
          <ProtectedRoute>
            <AdminRoute>
              <AdminLayout />
            </AdminRoute>
          </ProtectedRoute>
        }
      >
        <Route index element={<AdminOverviewPage />} />
        <Route path="users" element={<AdminUsersPage />} />
        <Route path="audit" element={<AdminAuditPage />} />
        <Route path="executions" element={<ExecutionHistoryPage />} />
        <Route path="analytics" element={<AdminAnalyticsPage />} />
        <Route path="insights" element={<BehaviouralInsightsPage />} />
        <Route path="drift" element={<DriftDetectionPage />} />
        <Route path="recommendations" element={<RecommendationsPage />} />
        <Route path="simulation" element={<SimulationPage />} />
        <Route path="agent" element={<AgentWorkspacePage />} />
        <Route path="security" element={<AdminSecurityPage />} />
        <Route path="health" element={<AdminHealthPage />} />
        <Route path="configuration" element={<AdminConfigurationPage />} />
      </Route>

      {/* Legacy Direct Routes Redirect Cleanly */}
      <Route path="/overview" element={<Navigate to="/app" replace />} />
      <Route path="/insights" element={<Navigate to="/admin/insights" replace />} />
      <Route path="/drift" element={<Navigate to="/admin/drift" replace />} />
      <Route path="/recommendations" element={<Navigate to="/admin/recommendations" replace />} />
      <Route path="/simulation" element={<Navigate to="/admin/simulation" replace />} />
      <Route path="/agent" element={<Navigate to="/admin/agent" replace />} />
      <Route path="/history" element={<Navigate to="/app/history" replace />} />

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export const App: React.FC = () => {
  return (
    <AuthProvider>
      <DemoProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </DemoProvider>
    </AuthProvider>
  );
};

export default App;

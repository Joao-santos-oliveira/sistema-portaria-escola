import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { getStoredToken, getStoredUser } from './lib/api';
import { AppLayout } from './components/AppLayout';
import { LoginPage } from './pages/LoginPage';
import { HubPage } from './pages/HubPage';
import { DashboardPage } from './pages/DashboardPage';
import { ClassroomsPage } from './pages/ClassroomsPage';
import { AnalyticsBiPage } from './pages/AnalyticsBiPage';
import { StudentsPage } from './pages/StudentsPage';
import { ReportsPage } from './pages/ReportsPage';
import { SettingsPage } from './pages/SettingsPage';
import { User } from './types';

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const token = getStoredToken();
  if (!token) {
    return <Navigate to="/login" replace />;
  }
  return <AppLayout>{children}</AppLayout>;
}

function AdminRoute({ children }: { children: React.ReactNode }) {
  const token = getStoredToken();
  if (!token) {
    return <Navigate to="/login" replace />;
  }
  const user = getStoredUser<User>();
  if (user?.role === 'sala') {
    return <Navigate to="/salas" replace />;
  }
  return <AppLayout>{children}</AppLayout>;
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route
          path="/"
          element={
            <AdminRoute>
              <HubPage />
            </AdminRoute>
          }
        />
        <Route
          path="/portaria"
          element={
            <AdminRoute>
              <DashboardPage />
            </AdminRoute>
          }
        />
        <Route
          path="/salas"
          element={
            <ProtectedRoute>
              <ClassroomsPage mode="chamada" />
            </ProtectedRoute>
          }
        />
        <Route
          path="/salas/grade"
          element={
            <ProtectedRoute>
              <ClassroomsPage mode="grade" />
            </ProtectedRoute>
          }
        />
        <Route
          path="/salas/direcao"
          element={
            <AdminRoute>
              <ClassroomsPage mode="direcao" />
            </AdminRoute>
          }
        />
        <Route
          path="/analytics"
          element={
            <AdminRoute>
              <AnalyticsBiPage />
            </AdminRoute>
          }
        />
        <Route
          path="/alunos"
          element={
            <AdminRoute>
              <StudentsPage />
            </AdminRoute>
          }
        />
        <Route
          path="/relatorios"
          element={
            <AdminRoute>
              <ReportsPage />
            </AdminRoute>
          }
        />
        <Route
          path="/configuracoes"
          element={
            <AdminRoute>
              <SettingsPage />
            </AdminRoute>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

import { useTranslation } from "react-i18next";
import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "./AuthContext";

function LoadingScreen() {
  const { t } = useTranslation();
  return (
    <div
      className="min-h-screen flex items-center justify-center bg-slate-50 p-4"
      role="status"
      aria-live="polite"
    >
      <div className="text-center space-y-2">
        <div className="h-8 w-8 mx-auto rounded-full border-4 border-blue-600 border-t-transparent animate-spin" />
        <p className="text-sm font-medium text-slate-700">{t("app.loading")}</p>
      </div>
    </div>
  );
}

export function ProtectedRoute() {
  const { user, memberships, isRestoring } = useAuth();
  const location = useLocation();

  if (isRestoring) {
    return <LoadingScreen />;
  }
  if (!user) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }
  if (memberships.length === 0 && location.pathname !== "/onboarding") {
    return <Navigate to="/onboarding" replace />;
  }
  return <Outlet />;
}

export function OnboardingRoute() {
  const { user, memberships, isRestoring } = useAuth();

  if (isRestoring) {
    return <LoadingScreen />;
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  if (memberships.length > 0) {
    return <Navigate to="/dashboard" replace />;
  }
  return <Outlet />;
}

export function PublicAuthRoute() {
  const { user, memberships, isRestoring } = useAuth();

  if (isRestoring) {
    return <LoadingScreen />;
  }
  if (user) {
    return (
      <Navigate
        to={memberships.length > 0 ? "/dashboard" : "/onboarding"}
        replace
      />
    );
  }
  return <Outlet />;
}

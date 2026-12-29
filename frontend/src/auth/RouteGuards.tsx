import { useTranslation } from "react-i18next";
import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useAuth } from "./AuthContext";

function LoadingScreen({
  serverWaking,
  onRetry,
}: {
  serverWaking?: boolean;
  onRetry?: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div
      className="min-h-screen flex items-center justify-center bg-slate-50 p-4"
      role="status"
      aria-live="polite"
    >
      <div className="text-center space-y-3 max-w-sm">
        <div className="h-8 w-8 mx-auto rounded-full border-4 border-blue-600 border-t-transparent animate-spin" />
        <p className="text-sm font-medium text-slate-700">
          {serverWaking ? t("app.serverWaking") : t("app.loading")}
        </p>
        {serverWaking && onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="min-h-11 px-4 rounded-lg bg-blue-600 text-sm font-medium text-white hover:bg-blue-700"
          >
            {t("app.tryAgain")}
          </button>
        )}
      </div>
    </div>
  );
}

export function ProtectedRoute() {
  const { user, memberships, isRestoring, serverWaking, retryConnection } =
    useAuth();
  const location = useLocation();

  if (isRestoring || (serverWaking && !user)) {
    return (
      <LoadingScreen
        serverWaking={serverWaking}
        onRetry={() => void retryConnection()}
      />
    );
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
  const { user, memberships, isRestoring, serverWaking, retryConnection } =
    useAuth();

  if (isRestoring || (serverWaking && !user)) {
    return (
      <LoadingScreen
        serverWaking={serverWaking}
        onRetry={() => void retryConnection()}
      />
    );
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

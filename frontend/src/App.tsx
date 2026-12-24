import { QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { createQueryClient } from "./api/hooks";
import { AuthProvider } from "./auth/AuthContext";
import {
  OnboardingRoute,
  ProtectedRoute,
  PublicAuthRoute,
} from "./auth/RouteGuards";
import { AppShell } from "./components/AppShell";
import { ErrorBoundary } from "./components/ErrorBoundary";

const LoginPage = lazy(() =>
  import("./pages/LoginPage").then((m) => ({ default: m.LoginPage }))
);
const RegisterPage = lazy(() =>
  import("./pages/RegisterPage").then((m) => ({ default: m.RegisterPage }))
);
const OnboardingPage = lazy(() =>
  import("./pages/OnboardingPage").then((m) => ({ default: m.OnboardingPage }))
);
const DashboardPage = lazy(() =>
  import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage }))
);
const BuyersPage = lazy(() =>
  import("./pages/BuyersPage").then((m) => ({ default: m.BuyersPage }))
);
const BuyerDetailPage = lazy(() =>
  import("./pages/BuyerDetailPage").then((m) => ({ default: m.BuyerDetailPage }))
);
const InvoicesPage = lazy(() =>
  import("./pages/InvoicesPage").then((m) => ({ default: m.InvoicesPage }))
);
const InvoiceFormPage = lazy(() =>
  import("./pages/InvoiceFormPage").then((m) => ({ default: m.InvoiceFormPage }))
);
const InvoiceDetailPage = lazy(() =>
  import("./pages/InvoiceDetailPage").then((m) => ({
    default: m.InvoiceDetailPage,
  }))
);
const InvoiceImportPage = lazy(() =>
  import("./pages/InvoiceImportPage").then((m) => ({
    default: m.InvoiceImportPage,
  }))
);
const PaymentsPage = lazy(() =>
  import("./pages/PaymentsPage").then((m) => ({ default: m.PaymentsPage }))
);
const PaymentFormPage = lazy(() =>
  import("./pages/PaymentFormPage").then((m) => ({ default: m.PaymentFormPage }))
);
const PaymentDetailPage = lazy(() =>
  import("./pages/PaymentDetailPage").then((m) => ({
    default: m.PaymentDetailPage,
  }))
);
const PublicAcceptancePage = lazy(() =>
  import("./pages/PublicAcceptancePage").then((m) => ({
    default: m.PublicAcceptancePage,
  }))
);
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);
const StatementsPage = lazy(() =>
  import("./pages/StatementsPage").then((m) => ({ default: m.StatementsPage }))
);
const RemindersPage = lazy(() =>
  import("./pages/RemindersPage").then((m) => ({ default: m.RemindersPage }))
);
const ReminderDetailPage = lazy(() =>
  import("./pages/ReminderDetailPage").then((m) => ({
    default: m.ReminderDetailPage,
  }))
);
const ClaimsPage = lazy(() =>
  import("./pages/ClaimsPage").then((m) => ({ default: m.ClaimsPage }))
);
const NewClaimPage = lazy(() =>
  import("./pages/NewClaimPage").then((m) => ({ default: m.NewClaimPage }))
);
const ClaimDetailPage = lazy(() =>
  import("./pages/ClaimDetailPage").then((m) => ({ default: m.ClaimDetailPage }))
);
const NotificationsPage = lazy(() =>
  import("./pages/NotificationsPage").then((m) => ({
    default: m.NotificationsPage,
  }))
);
const PublicUnsubscribePage = lazy(() =>
  import("./pages/PublicUnsubscribePage").then((m) => ({
    default: m.PublicUnsubscribePage,
  }))
);
const NotFoundPage = lazy(() =>
  import("./pages/NotFoundPage").then((m) => ({ default: m.NotFoundPage }))
);

function RouteFallback() {
  return (
    <div className="min-h-[40vh] flex items-center justify-center p-6 text-sm text-slate-600">
      Loading...
    </div>
  );
}

export function AppRoutes() {
  return (
    <Suspense fallback={<RouteFallback />}>
      <Routes>
        <Route element={<PublicAuthRoute />}>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
        </Route>

        <Route path="/accept/:token" element={<PublicAcceptancePage />} />
        <Route path="/unsubscribe/:token" element={<PublicUnsubscribePage />} />

        <Route element={<OnboardingRoute />}>
          <Route path="/onboarding" element={<OnboardingPage />} />
        </Route>

        <Route element={<ProtectedRoute />}>
          <Route element={<AppShell />}>
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/buyers" element={<BuyersPage />} />
            <Route path="/buyers/:buyerId" element={<BuyerDetailPage />} />
            <Route path="/invoices" element={<InvoicesPage />} />
            <Route path="/invoices/new" element={<InvoiceFormPage />} />
            <Route path="/invoices/import" element={<InvoiceImportPage />} />
            <Route path="/invoices/:invoiceId" element={<InvoiceDetailPage />} />
            <Route path="/invoices/:invoiceId/edit" element={<InvoiceFormPage />} />
            <Route path="/payments" element={<PaymentsPage />} />
            <Route path="/payments/new" element={<PaymentFormPage />} />
            <Route path="/payments/:paymentId" element={<PaymentDetailPage />} />
            <Route path="/statements" element={<StatementsPage />} />
            <Route path="/reminders" element={<RemindersPage />} />
            <Route path="/reminders/:reminderId" element={<ReminderDetailPage />} />
            <Route path="/claims" element={<ClaimsPage />} />
            <Route path="/claims/new" element={<NewClaimPage />} />
            <Route path="/claims/:claimId" element={<ClaimDetailPage />} />
            <Route path="/notifications" element={<NotificationsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
          </Route>
        </Route>

        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
  );
}

export function App() {
  const [queryClient] = useState(() => createQueryClient());
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AuthProvider>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}

export default App;

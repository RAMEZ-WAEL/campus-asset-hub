import { Navigate, Outlet, RouterProvider, createBrowserRouter, useLocation } from "react-router";

import { useSession } from "./auth/session";
import { AppLayout } from "./components/AppLayout";
import { ErrorState, Spinner } from "./components/ui/Feedback";
import { AccountPage } from "./pages/AccountPage";
import { AdminPage } from "./pages/AdminPage";
import { AssetDetailPage } from "./pages/AssetDetailPage";
import { AssetFormPage } from "./pages/AssetFormPage";
import { AssetsPage } from "./pages/AssetsPage";
import { AuditPage } from "./pages/AuditPage";
import { DashboardPage } from "./pages/DashboardPage";
import { LoansPage } from "./pages/LoansPage";
import { LoginPage } from "./pages/LoginPage";
import { MaintenancePage } from "./pages/MaintenancePage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { ReservationsPage } from "./pages/ReservationsPage";
import { TransfersPage } from "./pages/TransfersPage";

function RequireAuth() {
  const { user, loading, error, retry } = useSession();
  const location = useLocation();
  if (loading) return <Spinner label="Loading your workspace" />;
  // A server that is down is not the same as being signed out: say so and keep the address.
  if (!user && error) return <ErrorState error={error} onRetry={retry} />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <Outlet />;
}

/** Last resort for a bug in a screen: a readable page with a way out instead of a blank one. */
function CrashPage() {
  return (
    <div className="mx-auto max-w-md px-6 py-24 text-center" role="alert">
      <h1 className="text-xl font-semibold">This page could not be shown</h1>
      <p className="mt-2 text-sm text-muted">Your data is safe. Reload the page, or go back to the dashboard.</p>
      <a href="/" className="mt-4 inline-block text-sm font-medium text-brand-700 hover:underline">
        Go to the dashboard
      </a>
    </div>
  );
}

const router = createBrowserRouter([
  { path: "/login", element: <LoginPage />, errorElement: <CrashPage /> },
  {
    element: <RequireAuth />,
    errorElement: <CrashPage />,
    children: [
      {
        element: <AppLayout />,
        children: [
          { index: true, element: <DashboardPage /> },
          { path: "assets", element: <AssetsPage /> },
          { path: "assets/new", element: <AssetFormPage /> },
          { path: "assets/:id", element: <AssetDetailPage /> },
          { path: "assets/:id/edit", element: <AssetFormPage /> },
          { path: "reservations", element: <ReservationsPage /> },
          { path: "loans", element: <LoansPage /> },
          { path: "maintenance", element: <MaintenancePage /> },
          { path: "audit", element: <AuditPage /> },
          { path: "transfers", element: <TransfersPage /> },
          { path: "admin", element: <AdminPage /> },
          { path: "account", element: <AccountPage /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
]);

export function App() {
  return <RouterProvider router={router} />;
}

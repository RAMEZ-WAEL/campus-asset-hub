import { Navigate, Outlet, RouterProvider, createBrowserRouter, useLocation } from "react-router";

import { useSession } from "./auth/session";
import { AppLayout } from "./components/AppLayout";
import { Spinner } from "./components/ui/Feedback";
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
  const { user, loading } = useSession();
  const location = useLocation();
  if (loading) return <Spinner label="Loading your workspace" />;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <Outlet />;
}

const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  {
    element: <RequireAuth />,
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

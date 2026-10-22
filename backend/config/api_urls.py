from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from apps.accounts import api as accounts
from apps.assets import api as assets
from apps.audit import api as audit
from apps.common.api import HealthView
from apps.dashboard.api import DashboardView
from apps.loans import api as loans
from apps.maintenance import api as maintenance
from apps.organization import api as organization
from apps.reservations import api as reservations
from apps.transfers import api as transfers

router = DefaultRouter()
router.include_root_view = False
router.register("users", accounts.UserAdminViewSet, basename="user")
router.register("directory", accounts.DirectoryViewSet, basename="directory")
router.register("departments", organization.DepartmentViewSet, basename="department")
router.register("memberships", organization.MembershipViewSet, basename="membership")
router.register("categories", assets.CategoryViewSet, basename="category")
router.register("assets", assets.AssetViewSet, basename="asset")
router.register("reservations", reservations.ReservationViewSet, basename="reservation")
router.register("loans", loans.LoanViewSet, basename="loan")
router.register("maintenance", maintenance.TicketViewSet, basename="maintenance")
router.register("audit-events", audit.AuditEventViewSet, basename="audit-event")
router.register("imports", transfers.ImportJobViewSet, basename="import")

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("auth/csrf/", accounts.CsrfView.as_view(), name="auth-csrf"),
    path("auth/login/", accounts.LoginView.as_view(), name="auth-login"),
    path("auth/logout/", accounts.LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", accounts.MeView.as_view(), name="auth-me"),
    path("auth/password/", accounts.PasswordChangeView.as_view(), name="auth-password"),
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("", include(router.urls)),
]

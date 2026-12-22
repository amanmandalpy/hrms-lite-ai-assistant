from django.conf import settings
from . import views
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.dashboard, name="dashboard"),
    path("", include("accounts.urls")),
    path("employees/", views.employee_list, name="employee_list"),
    path("attendance/", views.attendance_list, name="attendance_list"),
    path(
        "attendance/create/",
        views.attendance_create,
        name="attendance_create",
    ),
    path(
        "attendance/<int:pk>/edit/",
        views.attendance_update,
        name="attendance_update",
    ),
    path(
        "attendance/<int:pk>/delete/",
        views.attendance_delete,
        name="attendance_delete",
    ),
    path(
        "employees/create/",
        views.employee_create,
        name="employee_create",
    ),
    path(
        "employees/<int:pk>/",
        views.employee_detail,
        name="employee_detail",
    ),
    path(
        "employees/<int:pk>/edit/",
        views.employee_update,
        name="employee_update",
    ),
    path("api/", include("employees.urls")),
    path("api/auth/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("api/", include("leave_management.urls")),
    path("api/", include("attendance.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/ai/", include("ai_assistant.urls")),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    path(
        "api/redoc/",
        SpectacularRedocView.as_view(url_name="schema"),
        name="redoc",
    ),
    path("leaves/", views.leave_list, name="leave_list"),
    path("leaves/apply/", views.leave_create, name="leave_create"),
    path(
        "leaves/<int:pk>/review/",
        views.leave_review,
        name="leave_review",
    ),
]
if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT,
    )

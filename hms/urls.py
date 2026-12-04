from django.contrib import admin
from django.urls import path, include

from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
)

urlpatterns = [
    path("admin/", admin.site.urls),

    # Authentication
    path("api/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),

    # Core Department
    path("api/core/", include("apps.core.urls")),

    # Patients Department
    path("api/", include("apps.patients.urls")),

    # Pharmacy Department
    path("api/pharmacy/", include("apps.pharmacy.urls")),
]

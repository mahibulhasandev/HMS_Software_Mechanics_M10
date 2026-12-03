from django.contrib import admin
from django.urls import include, path
from hms.doctor_panel import doctor_panel_view

urlpatterns = [
    path("admin/", admin.site.urls),
    path("doctor-panel/", doctor_panel_view, name="doctor-panel"),
    path("api/", include("apps.clinic.urls")),
    path("api/", include("apps.doctors.urls")),
    path("api/", include("apps.patients.urls")),
    path("api/diagnostic/", include("apps.diagnostic.urls")),
]
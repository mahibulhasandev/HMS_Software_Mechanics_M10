"""
URL configuration for hms project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include

from hms.health import health_live, health_ready

urlpatterns = [
    path('admin/', admin.site.urls),
    path("api/health/live/", health_live, name="health-live"),
    path("api/health/ready/", health_ready, name="health-ready"),
    path("api/core/", include("apps.core.urls")),
    path("api/", include("apps.core.urls")),
    path("api/", include("apps.patients.urls")),
    path("api/", include("apps.clinic.urls")),
    path("api/pharmacy/", include("apps.pharmacy.urls")),
    path("api/diagnostic/", include("apps.diagnostic.urls")),
    path("api/accounting/", include("apps.accounting.urls")),
    path("api/workflow/", include("apps.workflow.urls")),
    path("api/", include("apps.hospitals.urls")),
    path("api/", include("apps.doctors.urls")),
]

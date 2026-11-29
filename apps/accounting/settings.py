INSTALLED_APPS = [
    "apps.core.apps.CoreConfig",
    "apps.hospitals.apps.HospitalsConfig",
    "apps.accounting.apps.AccountingConfig",
    "apps.clinic.apps.ClinicConfig",
    "apps.patients.apps.PatientsConfig",
    "apps.doctors",
    "apps.pharmacy",
    "apps.diagnostic.apps.DiagnosticConfig",
    'apps.management.apps.ManagementConfig',


    # Management App
    "apps.management.apps.ManagementConfig",

    "rest_framework",
    "django_filters",
]
from django.urls import path

from apps.workflow.views import (
    ManagementFailedEventsView,
    ManagementForceCompleteWorkflowView,
    ManagementReportSummaryView,
    ManagementRetryEventView,
    ManagementUnblockTaskView,
    VisitWorkflowDetailView,
)

urlpatterns = [
    path("visits/<uuid:patient_visit_id>/", VisitWorkflowDetailView.as_view(), name="workflow-visit-detail"),
    path("tasks/<uuid:task_id>/unblock/", ManagementUnblockTaskView.as_view(), name="workflow-task-unblock"),
    path("workflows/<uuid:workflow_id>/force-complete/", ManagementForceCompleteWorkflowView.as_view(), name="workflow-force-complete"),
    path("events/<uuid:event_id>/retry/", ManagementRetryEventView.as_view(), name="workflow-event-retry"),
    path("reports/summary/", ManagementReportSummaryView.as_view(), name="workflow-report-summary"),
    path("reports/failed-events/", ManagementFailedEventsView.as_view(), name="workflow-report-failed-events"),
]

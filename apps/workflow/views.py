import datetime
import uuid

from django.db.models import Count
from django.utils import timezone
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clinic.models import Appointment
from apps.patients.models import Patient, PatientVisit
from apps.patients.permissions import get_active_employee_for_hospital
from apps.workflow.models import WorkflowEvent, WorkflowInstance, WorkflowTask
from apps.workflow.permissions import authorize_management_override
from apps.workflow.serializers import (
    OverrideReasonSerializer,
    WorkflowEventSerializer,
    WorkflowInstanceDetailSerializer,
    WorkflowTaskSerializer,
)
from apps.workflow.services import WorkflowOrchestrator


def _get_hospital_id(request):
    raw = request.headers.get("X-Hospital-ID") or request.query_params.get("hospital")
    if not raw:
        raise ValidationError({"hospital": "Hospital context (X-Hospital-ID header) is required."})
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({"hospital": "Invalid hospital UUID."})


def _resolve_retry_handler(event: WorkflowEvent, *, actor_user, actor_employee):
    if event.event_type == "accounting.payment_recorded":
        def _payment_retry_handler(evt, workflow):
            if workflow is None or not evt.payload.get("is_visit_settled"):
                return
            billing_task = (
                WorkflowTask.objects.select_for_update()
                .filter(workflow=workflow, task_type=WorkflowTask.TaskType.BILLING_SETTLEMENT)
                .first()
            )
            if billing_task is not None and billing_task.status in (
                WorkflowTask.Status.READY,
                WorkflowTask.Status.IN_PROGRESS,
            ):
                WorkflowOrchestrator.complete_task(
                    billing_task.id,
                    actor_user=actor_user,
                    actor_employee=actor_employee,
                    reason="All active visit invoices settled (event retry).",
                    check_completion=False,
                )
            WorkflowOrchestrator.try_complete_visit(workflow.id)

        return _payment_retry_handler
    return None


class BaseWorkflowAPIView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]


class VisitWorkflowDetailView(BaseWorkflowAPIView):
    """GET /api/workflow/visits/<uuid:patient_visit_id>/"""

    def get(self, request, patient_visit_id):
        hospital_id = _get_hospital_id(request)
        if not request.user.is_superuser:
            employee = get_active_employee_for_hospital(request.user, hospital_id)
            if not employee:
                raise PermissionDenied("You do not have active, approved staff access for this hospital.")

        workflow = (
            WorkflowInstance.objects.select_related("patient_visit")
            .prefetch_related("tasks", "events", "transitions")
            .filter(hospital_id=hospital_id, patient_visit_id=patient_visit_id)
            .first()
        )
        if not workflow:
            raise NotFound("Workflow not found for this patient visit in this hospital.")

        return Response(WorkflowInstanceDetailSerializer(workflow).data, status=status.HTTP_200_OK)


class ManagementUnblockTaskView(BaseWorkflowAPIView):
    """POST /api/workflow/tasks/<uuid:task_id>/unblock/"""

    def post(self, request, task_id):
        hospital_id = _get_hospital_id(request)
        serializer = OverrideReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            task = WorkflowOrchestrator.override_unblock_task(
                task_id,
                actor_user=request.user,
                hospital_id=hospital_id,
                reason=serializer.validated_data["reason"],
            )
        except WorkflowTask.DoesNotExist:
            raise NotFound("Workflow task not found in this hospital.")

        return Response(WorkflowTaskSerializer(task).data, status=status.HTTP_200_OK)


class ManagementForceCompleteWorkflowView(BaseWorkflowAPIView):
    """POST /api/workflow/workflows/<uuid:workflow_id>/force-complete/"""

    def post(self, request, workflow_id):
        hospital_id = _get_hospital_id(request)
        serializer = OverrideReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            workflow = WorkflowOrchestrator.override_force_complete_workflow(
                workflow_id,
                actor_user=request.user,
                hospital_id=hospital_id,
                reason=serializer.validated_data["reason"],
            )
        except WorkflowInstance.DoesNotExist:
            raise NotFound("Workflow not found in this hospital.")

        hydrated = (
            WorkflowInstance.objects.select_related("patient_visit")
            .prefetch_related("tasks", "events", "transitions")
            .get(pk=workflow.id)
        )
        return Response(WorkflowInstanceDetailSerializer(hydrated).data, status=status.HTTP_200_OK)


class ManagementRetryEventView(BaseWorkflowAPIView):
    """POST /api/workflow/events/<uuid:event_id>/retry/"""

    def post(self, request, event_id):
        hospital_id = _get_hospital_id(request)
        actor_employee = authorize_management_override(request.user, hospital_id)

        event_ref = WorkflowEvent.objects.filter(pk=event_id, hospital_id=hospital_id).first()
        if not event_ref:
            raise NotFound("Workflow event not found in this hospital.")

        handler = _resolve_retry_handler(
            event_ref, actor_user=request.user, actor_employee=actor_employee
        )
        if handler is None:
            raise ValidationError({
                "event_type": f"Retry replay is not supported for event type '{event_ref.event_type}'."
            })
        event = WorkflowOrchestrator.retry_event(
            event_id,
            hospital_id=hospital_id,
            handler=handler,
        )
        return Response(WorkflowEventSerializer(event).data, status=status.HTTP_200_OK)


class ManagementReportSummaryView(BaseWorkflowAPIView):
    """GET /api/workflow/reports/summary/?date=YYYY-MM-DD"""

    def get(self, request):
        hospital_id = _get_hospital_id(request)
        authorize_management_override(request.user, hospital_id)

        raw_date = request.query_params.get("date")
        if raw_date:
            try:
                target_date = datetime.date.fromisoformat(raw_date)
            except ValueError:
                raise ValidationError({"date": "Invalid date format. Use YYYY-MM-DD."})
        else:
            target_date = timezone.localdate()

        total_patients = Patient.objects.filter(hospital_id=hospital_id).count()

        appt_counts = {st: 0 for st in Appointment.Status.values}
        for row in (
            Appointment.objects.filter(hospital_id=hospital_id, appointment_date=target_date)
            .values("status")
            .annotate(count=Count("id"))
        ):
            appt_counts[row["status"]] = row["count"]
        appt_summary = {
            "total": sum(appt_counts.values()),
            **appt_counts,
        }

        visit_counts = {st: 0 for st in PatientVisit.Status.values}
        for row in (
            PatientVisit.objects.filter(hospital_id=hospital_id)
            .values("status")
            .annotate(count=Count("id"))
        ):
            visit_counts[row["status"]] = row["count"]
        visit_summary = {
            "active": visit_counts[PatientVisit.Status.REGISTERED] + visit_counts[PatientVisit.Status.IN_PROGRESS],
            **visit_counts,
        }

        task_status_keys = WorkflowTask.Status.values
        overall_tasks = {st: 0 for st in task_status_keys}
        dept_map = {}
        for row in (
            WorkflowTask.objects.filter(hospital_id=hospital_id)
            .values("department_type", "status")
            .annotate(count=Count("id"))
        ):
            dept = row["department_type"]
            st = row["status"]
            cnt = row["count"]
            if st in overall_tasks:
                overall_tasks[st] += cnt
            if dept not in dept_map:
                dept_map[dept] = {"department_type": dept, **{k: 0 for k in task_status_keys}}
            if st in dept_map[dept]:
                dept_map[dept][st] += cnt

        failed_events_count = WorkflowEvent.objects.filter(
            hospital_id=hospital_id,
            status=WorkflowEvent.Status.FAILED,
        ).count()

        return Response(
            {
                "hospital_id": hospital_id,
                "date": target_date.isoformat(),
                "patients": {"total": total_patients},
                "appointments_today": appt_summary,
                "patient_visits": visit_summary,
                "workflow_tasks": {
                    **overall_tasks,
                    "by_department": [dept_map[k] for k in sorted(dept_map.keys())],
                },
                "failed_events_count": failed_events_count,
            },
            status=status.HTTP_200_OK,
        )


class ManagementFailedEventsView(BaseWorkflowAPIView):
    """GET /api/workflow/reports/failed-events/"""

    def get(self, request):
        hospital_id = _get_hospital_id(request)
        authorize_management_override(request.user, hospital_id)

        events = WorkflowEvent.objects.filter(
            hospital_id=hospital_id,
            status=WorkflowEvent.Status.FAILED,
        ).order_by("-created_at")
        return Response(WorkflowEventSerializer(events, many=True).data, status=status.HTTP_200_OK)

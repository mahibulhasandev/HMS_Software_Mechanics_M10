import uuid
from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import ProtectedError, Q
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.patients.models import PatientVisit
from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    DiagnosticReport,
    DiagnosticTest,
    ReportAccessToken,
    ReportDelivery,
    TestCategory,
    TestOrder,
    TestOrderItem,
    TestResult,
)
from .permissions import (
    IsHospitalStaffForDiagnostic,
    get_active_employee_for_hospital,
    get_employee_model_and_enums,
    get_hospital_user_id,
    resolve_request_hospital_id,
)
from .serializers import (
    DiagnosticReportSerializer,
    DiagnosticTestSerializer,
    ReportDeliverySerializer,
    TestCategorySerializer,
    TestOrderItemSerializer,
    TestOrderSerializer,
    TestResultSerializer,
)
from .services import (
    _ensure_items_cancellable,
    attach_test_order_to_invoice,
    cancel_test_order,
    issue_report_access_token,
    record_report_delivery,
    reject_report,
    resolve_report_access_token,
    submit_report_for_verification,
    sync_test_order_status,
    verify_report,
)


class BaseDiagnosticViewSet(viewsets.ModelViewSet):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsHospitalStaffForDiagnostic]

    def _requested_hospital(self):
        return resolve_request_hospital_id(self.request)

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        hospital_id = self._requested_hospital()

        if user.is_superuser:
            return qs.filter(hospital_id=hospital_id) if hospital_id else qs

        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = (
            get_employee_model_and_enums()
        )
        if Employee is None:
            return qs.none()

        read_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.LAB_TECHNICIAN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
            EmployeeRole.RECEPTIONIST,
            EmployeeRole.ACCOUNTANT,
        }

        if hospital_id:
            employee = get_active_employee_for_hospital(user, hospital_id)
            if not employee or employee.role not in read_roles:
                return qs.none()
            return qs.filter(hospital_id=hospital_id)

        hospital_ids = Employee.objects.filter(
            user=user,
            role__in=read_roles,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).values_list("hospital_id", flat=True)
        return qs.filter(hospital_id__in=hospital_ids)

    def _ensure_hospital_access(self, hospital_id):
        user = self.request.user
        if user.is_superuser:
            return
        employee = get_active_employee_for_hospital(user, hospital_id)
        if employee is None:
            raise PermissionDenied("You are not an active employee of this hospital.")
        self.request.active_employee = employee

    def perform_create(self, serializer):
        hospital_id = serializer.validated_data.get("hospital_id")
        if not hospital_id:
            raise ValidationError({"hospital_id": "Hospital ID is required."})
        self._ensure_hospital_access(hospital_id)
        serializer.save()

    def perform_update(self, serializer):
        instance = serializer.instance
        target_hospital_id = serializer.validated_data.get(
            "hospital_id", instance.hospital_id
        )
        if str(target_hospital_id) != str(instance.hospital_id):
            raise ValidationError({
                "hospital_id": "Changing hospital ownership is not allowed."
            })
        self._ensure_hospital_access(instance.hospital_id)
        serializer.save()

    def perform_destroy(self, instance):
        self._ensure_hospital_access(instance.hospital_id)
        if not self.request.user.is_superuser:
            Employee, EmployeeRole, _, _ = get_employee_model_and_enums()
            employee = get_active_employee_for_hospital(
                self.request.user, instance.hospital_id
            )
            if Employee is None or not employee or employee.role != EmployeeRole.HOSPITAL_ADMIN:
                raise PermissionDenied("Only a Hospital Administrator can delete records.")
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": "Cannot delete this record because related records exist."
            })


class TestCategoryViewSet(BaseDiagnosticViewSet):
    queryset = TestCategory.objects.all()
    serializer_class = TestCategorySerializer
    filterset_fields = ["hospital_id", "is_active"]
    search_fields = ["name"]


class DiagnosticTestViewSet(BaseDiagnosticViewSet):
    queryset = DiagnosticTest.objects.select_related("category").all()
    serializer_class = DiagnosticTestSerializer
    filterset_fields = ["hospital_id", "category", "sample_type", "is_active"]
    search_fields = ["test_code", "name", "sample_type"]


class TestOrderViewSet(BaseDiagnosticViewSet):
    queryset = TestOrder.objects.select_related(
        "patient", "patient_visit", "internal_prescription"
    ).prefetch_related("items", "items__diagnostic_test").all()
    serializer_class = TestOrderSerializer
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    filterset_fields = ["hospital_id", "patient", "patient_visit", "source_type", "status"]
    search_fields = ["id", "patient__patient_number", "patient__phone", "status"]

    @staticmethod
    def _parse_order_date(query_params, parameter):
        raw_value = query_params.get(parameter)
        if raw_value in (None, ""):
            return None
        parsed = parse_date(raw_value)
        if parsed is None:
            raise ValidationError({parameter: "Use a valid date in YYYY-MM-DD format."})
        return parsed

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        params = self.request.query_params

        order_status = params.get("status")
        valid_statuses = {value for value, _label in TestOrder.Status.choices}
        if order_status and order_status not in valid_statuses:
            raise ValidationError({"status": f"Choose one of: {', '.join(sorted(valid_statuses))}."})

        start_date = self._parse_order_date(params, "date_from")
        end_date = self._parse_order_date(params, "date_to")
        if start_date and end_date and start_date > end_date:
            raise ValidationError({"date_to": "Must be on or after date_from."})

        # TestOrder.created_at is the canonical queue date. Use half-open
        # timestamp bounds so the hospital/created_at index remains usable.
        current_tz = timezone.get_current_timezone()
        if start_date:
            start_at = timezone.make_aware(datetime.combine(start_date, time.min), current_tz)
            queryset = queryset.filter(created_at__gte=start_at)
        if end_date:
            end_at = timezone.make_aware(
                datetime.combine(end_date + timedelta(days=1), time.min), current_tz
            )
            queryset = queryset.filter(created_at__lt=end_at)
        return queryset

    @action(detail=True, methods=["post"], url_path="attach-to-invoice")
    def attach_to_invoice(self, request, pk=None):
        order = self.get_object()
        self._ensure_hospital_access(order.hospital_id)
        invoice_id = request.data.get("invoice_id")
        department_id = request.data.get("department_id")
        if not invoice_id or not department_id:
            raise ValidationError({
                "invoice_id": "Invoice ID is required.",
                "department_id": "Diagnostic department ID is required.",
            })
        try:
            invoice, created_items = attach_test_order_to_invoice(
                test_order=order,
                invoice_id=invoice_id,
                department_id=department_id,
            )
        except (DjangoValidationError, ValueError) as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": str(exc)}
            raise ValidationError(detail)
        return Response({
            "invoice_id": str(invoice.id),
            "invoice_number": invoice.invoice_number,
            "new_invoice_items": len(created_items),
            "subtotal": invoice.subtotal,
            "total": invoice.total,
            "status": invoice.status,
        })

    def perform_create(self, serializer):
        hospital_id = serializer.validated_data.get("hospital_id")
        if not hospital_id:
            raise ValidationError({"hospital_id": "Hospital ID is required."})
        self._ensure_hospital_access(hospital_id)
        visit = serializer.validated_data.get("patient_visit")
        with transaction.atomic():
            if visit is not None:
                from apps.workflow.models import WorkflowInstance

                WorkflowInstance.objects.select_for_update().filter(patient_visit_id=visit.pk).first()
                locked_visit = PatientVisit.objects.select_for_update().get(pk=visit.pk)
                if locked_visit.status in (PatientVisit.Status.COMPLETED, PatientVisit.Status.CANCELLED):
                    raise ValidationError({
                        "patient_visit": f"Cannot create a diagnostic test order for a {locked_visit.status} patient visit."
                    })
            order = serializer.save(
                created_by_hospital_user_id=get_hospital_user_id(self.request.user, hospital_id)
            )
            from apps.workflow.integrations import on_diagnostic_order_created

            on_diagnostic_order_created(order)

    @action(detail=False, methods=["post"], url_path="create-with-items")
    def create_with_items(self, request):
        """Atomically create one order, its initial items, and its Workflow event."""
        payload = request.data.copy()
        items_data = payload.pop("items", None)
        if not isinstance(items_data, list) or not items_data:
            raise ValidationError({"items": "Provide at least one diagnostic test item."})

        allowed_item_fields = {
            "diagnostic_test",
            "manual_test_name",
            "manual_test_details",
        }
        item_errors = []
        for item in items_data:
            if not isinstance(item, dict):
                item_errors.append({"non_field_errors": ["Each item must be an object."]})
                continue
            unexpected = set(item) - allowed_item_fields
            if unexpected:
                item_errors.append({
                    "non_field_errors": [
                        f"Unsupported item fields: {', '.join(sorted(unexpected))}."
                    ]
                })
            else:
                item_errors.append(None)
        if any(item_errors):
            raise ValidationError({"items": item_errors})

        order_serializer = self.get_serializer(data=payload)
        order_serializer.is_valid(raise_exception=True)
        hospital_id = order_serializer.validated_data.get("hospital_id")
        if not hospital_id:
            raise ValidationError({"hospital_id": "Hospital ID is required."})
        self._ensure_hospital_access(hospital_id)

        with transaction.atomic():
            visit = order_serializer.validated_data.get("patient_visit")
            if visit is not None:
                from apps.workflow.models import WorkflowInstance

                WorkflowInstance.objects.select_for_update().filter(
                    patient_visit_id=visit.pk
                ).first()
                locked_visit = PatientVisit.objects.select_for_update().get(pk=visit.pk)
                if locked_visit.hospital_id != hospital_id:
                    raise ValidationError({
                        "patient_visit": "Visit does not belong to this hospital."
                    })
                if locked_visit.patient_id != order_serializer.validated_data["patient"].pk:
                    raise ValidationError({
                        "patient_visit": "Visit does not belong to the selected patient."
                    })
                if locked_visit.status in (
                    PatientVisit.Status.COMPLETED,
                    PatientVisit.Status.CANCELLED,
                ):
                    raise ValidationError({
                        "patient_visit": f"Cannot create a diagnostic test order for a {locked_visit.status} patient visit."
                    })

            order = order_serializer.save(
                created_by_hospital_user_id=get_hospital_user_id(request.user, hospital_id)
            )
            item_serializers = [
                TestOrderItemSerializer(
                    data={
                        "hospital_id": str(hospital_id),
                        "test_order": str(order.id),
                        **item_data,
                    },
                    context=self.get_serializer_context(),
                )
                for item_data in items_data
            ]
            validation_errors = []
            for item_serializer in item_serializers:
                item_serializer.is_valid()
                validation_errors.append(item_serializer.errors or None)
            if any(validation_errors):
                raise ValidationError({"items": validation_errors})

            for item_serializer in item_serializers:
                item_serializer.save()

            from apps.workflow.integrations import on_diagnostic_order_created

            on_diagnostic_order_created(order)

        order = self.get_queryset().get(pk=order.pk)
        return Response(
            self.get_serializer(order).data,
            status=status.HTTP_201_CREATED,
        )

    def perform_update(self, serializer):
        instance = serializer.instance
        hospital_id = instance.hospital_id
        self._ensure_hospital_access(hospital_id)
        if (
            "hospital_id" in serializer.validated_data
            and str(serializer.validated_data["hospital_id"]) != str(hospital_id)
        ):
            raise ValidationError({"hospital_id": "Hospital cannot be changed for an existing test order."})
        with transaction.atomic():
            if instance.patient_visit_id:
                from apps.workflow.models import WorkflowInstance

                WorkflowInstance.objects.select_for_update().filter(
                    patient_visit_id=instance.patient_visit_id
                ).first()
                PatientVisit.objects.select_for_update().get(pk=instance.patient_visit_id)
            locked_order = TestOrder.objects.select_for_update().get(
                pk=instance.pk,
                hospital_id=hospital_id,
            )
            report = (
                DiagnosticReport.objects.select_for_update()
                .filter(test_order_id=locked_order.id, hospital_id=hospital_id)
                .first()
            )
            if locked_order.status in (TestOrder.Status.CANCELLED, TestOrder.Status.COMPLETED):
                raise ValidationError({
                    "status": f"Cannot modify a {locked_order.status} diagnostic test order."
                })
            if report is not None and (
                report.status == DiagnosticReport.Status.VERIFIED
                or report.released_at is not None
            ):
                raise ValidationError({
                    "report": "Cannot modify a test order after its diagnostic report has been verified or released."
                })
            old_status = locked_order.status
            serializer.instance = locked_order
            order = serializer.save(hospital_id=hospital_id)
            if order.status != old_status:
                from apps.workflow.integrations import on_diagnostic_order_status_changed

                on_diagnostic_order_status_changed(order)

    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None):
        order = self.get_object()
        self._ensure_hospital_access(order.hospital_id)
        raw_reason = request.data.get("reason")
        if not isinstance(raw_reason, str) or not raw_reason.strip():
            raise ValidationError({"reason": "Cancellation reason must be a non-empty string."})
        reason = raw_reason.strip()

        actor_employee = getattr(request, "active_employee", None) or get_active_employee_for_hospital(
            request.user, order.hospital_id
        )
        updated_order = cancel_test_order(
            order.id,
            order.hospital_id,
            reason=reason,
            actor_user=request.user,
            actor_employee=actor_employee,
            processed_by_hospital_user_id=get_hospital_user_id(request.user, order.hospital_id),
        )
        updated_order = self.get_queryset().get(pk=updated_order.pk)
        return Response(self.get_serializer(updated_order).data, status=status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="patient-history")
    def patient_history(self, request):
        patient_id = request.query_params.get("patient") or request.query_params.get("patient_id")
        if not patient_id:
            raise ValidationError({"patient": "Patient ID is required."})
        try:
            patient_uuid = uuid.UUID(str(patient_id))
        except (ValueError, TypeError, AttributeError):
            raise ValidationError({"patient": "Invalid patient UUID."})

        orders_qs = self.get_queryset().filter(patient_id=patient_uuid).order_by("-created_at")
        order_ids = list(orders_qs.values_list("id", flat=True))

        results_qs = (
            TestResult.objects.filter(test_order_item__test_order_id__in=order_ids)
            .select_related("test_order_item", "test_order_item__diagnostic_test")
            .order_by("-id")
        )
        if not request.user.is_superuser:
            allowed_hospitals = set(orders_qs.values_list("hospital_id", flat=True))
            results_qs = results_qs.filter(hospital_id__in=allowed_hospitals)

        reports_qs = DiagnosticReport.objects.filter(test_order_id__in=order_ids).order_by("-verified_at", "-id")
        if not request.user.is_superuser:
            allowed_hospitals = set(orders_qs.values_list("hospital_id", flat=True))
            reports_qs = reports_qs.filter(hospital_id__in=allowed_hospitals)

        return Response({
            "patient_id": str(patient_id),
            "orders": TestOrderSerializer(orders_qs, many=True, context={"request": request}).data,
            "results": TestResultSerializer(results_qs, many=True, context={"request": request}).data,
            "reports": DiagnosticReportSerializer(reports_qs, many=True, context={"request": request}).data,
        })

    @action(detail=False, methods=["get"], url_path="patient-lookup")
    def patient_lookup(self, request):
        """
        Hospital-scoped minimal patient lookup for authorized Diagnostic staff
        (including lab_technician) when creating external/self-request orders.
        """
        hospital_id = self._requested_hospital()
        if not hospital_id:
            raise ValidationError({"hospital_id": "Hospital ID is required."})
        self._ensure_hospital_access(hospital_id)

        from apps.patients.models import Patient

        qs = Patient.objects.filter(hospital_id=hospital_id)
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(first_name__icontains=q)
                | Q(last_name__icontains=q)
                | Q(patient_number__icontains=q)
                | Q(phone__icontains=q)
            )
        patients = qs.order_by("last_name", "first_name").values(
            "id", "patient_number", "first_name", "last_name", "phone"
        )[:50]
        return Response([
            {
                "id": str(p["id"]),
                "patient_number": p["patient_number"],
                "first_name": p["first_name"],
                "last_name": p["last_name"],
                "phone": p["phone"],
            }
            for p in patients
        ])


class TestOrderItemViewSet(BaseDiagnosticViewSet):
    queryset = TestOrderItem.objects.select_related(
        "test_order", "diagnostic_test"
    ).all()
    serializer_class = TestOrderItemSerializer
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    filterset_fields = ["hospital_id", "test_order", "diagnostic_test", "status"]
    search_fields = ["status", "diagnostic_test__name", "diagnostic_test__test_code"]

    def perform_create(self, serializer):
        hospital_id = serializer.validated_data.get("hospital_id")
        if not hospital_id:
            raise ValidationError({"hospital_id": "Hospital ID is required."})
        self._ensure_hospital_access(hospital_id)
        test_order = serializer.validated_data.get("test_order")
        with transaction.atomic():
            if test_order is not None:
                visit_id = (
                    TestOrder.objects.filter(pk=test_order.pk, hospital_id=hospital_id)
                    .values_list("patient_visit_id", flat=True)
                    .first()
                )
                if visit_id:
                    from apps.workflow.models import WorkflowInstance

                    WorkflowInstance.objects.select_for_update().filter(
                        patient_visit_id=visit_id
                    ).first()
                    PatientVisit.objects.select_for_update().get(pk=visit_id)

                order = TestOrder.objects.select_for_update().get(
                    pk=test_order.pk,
                    hospital_id=hospital_id,
                )
                report = (
                    DiagnosticReport.objects.select_for_update()
                    .filter(test_order_id=order.id, hospital_id=hospital_id)
                    .first()
                )
                if order.status in (TestOrder.Status.CANCELLED, TestOrder.Status.COMPLETED):
                    raise ValidationError({
                        "test_order": f"Cannot add items to a {order.status} diagnostic test order."
                    })
                if report is not None and (
                    report.status == DiagnosticReport.Status.VERIFIED
                    or report.released_at is not None
                ):
                    raise ValidationError({
                        "report": "Cannot add items after the diagnostic report has been verified or released."
                    })
            serializer.save()

    def perform_update(self, serializer):
        instance = serializer.instance
        hospital_id = instance.hospital_id
        self._ensure_hospital_access(hospital_id)
        if (
            "hospital_id" in serializer.validated_data
            and str(serializer.validated_data["hospital_id"]) != str(hospital_id)
        ):
            raise ValidationError({"hospital_id": "Hospital cannot be changed for an existing order item."})
        if (
            "test_order" in serializer.validated_data
            and serializer.validated_data["test_order"].pk != instance.test_order_id
        ):
            raise ValidationError({"test_order": "Test order cannot be changed for an existing order item."})

        with transaction.atomic():
            visit_id = instance.test_order.patient_visit_id
            if visit_id:
                from apps.workflow.models import WorkflowInstance

                WorkflowInstance.objects.select_for_update().filter(
                    patient_visit_id=visit_id
                ).first()
                PatientVisit.objects.select_for_update().get(pk=visit_id)

            order = TestOrder.objects.select_for_update().get(
                pk=instance.test_order_id,
                hospital_id=hospital_id,
            )
            locked_item = TestOrderItem.objects.select_for_update(of=("self",)).select_related(
                "test_order", "diagnostic_test"
            ).get(pk=instance.pk, hospital_id=hospital_id)
            report = (
                DiagnosticReport.objects.select_for_update()
                .filter(test_order_id=order.id, hospital_id=hospital_id)
                .first()
            )
            serializer.instance = locked_item

            old_status = locked_item.status
            new_status = serializer.validated_data.get("status", old_status)
            if order.status in (TestOrder.Status.CANCELLED, TestOrder.Status.COMPLETED):
                raise ValidationError({
                    "status": f"Items in a {order.status} test order cannot be modified."
                })
            if locked_item.status in (TestOrderItem.Status.CANCELLED, TestOrderItem.Status.COMPLETED):
                raise ValidationError({
                    "status": f"Cannot modify a {locked_item.status} diagnostic test order item."
                })
            if report is not None and (
                report.status == DiagnosticReport.Status.VERIFIED
                or report.released_at is not None
            ):
                raise ValidationError({
                    "report": "Cannot modify test order items after the diagnostic report has been verified or released."
                })
            transitions = {
                TestOrderItem.Status.ORDERED: {
                    TestOrderItem.Status.PROCESSING,
                    TestOrderItem.Status.COMPLETED,
                    TestOrderItem.Status.CANCELLED,
                },
                TestOrderItem.Status.SAMPLE_COLLECTED: {
                    TestOrderItem.Status.PROCESSING,
                    TestOrderItem.Status.COMPLETED,
                    TestOrderItem.Status.CANCELLED,
                },
                TestOrderItem.Status.PROCESSING: {
                    TestOrderItem.Status.COMPLETED,
                    TestOrderItem.Status.CANCELLED,
                },
                TestOrderItem.Status.COMPLETED: set(),
                TestOrderItem.Status.CANCELLED: set(),
            }
            if new_status != old_status and new_status not in transitions[old_status]:
                raise ValidationError({
                    "status": f"Cannot change item status from '{old_status}' to '{new_status}'."
                })

            if new_status == TestOrderItem.Status.CANCELLED and old_status != TestOrderItem.Status.CANCELLED:
                _ensure_items_cancellable(order, [locked_item])

            update_kwargs = {}
            if new_status != old_status:
                update_kwargs["processed_by_hospital_user_id"] = get_hospital_user_id(
                    self.request.user, hospital_id
                )
            item = serializer.save(**update_kwargs)
            if item.status != old_status:
                sync_test_order_status(item.test_order_id, item.hospital_id)

    @action(detail=True, methods=["post"], url_path="collect-sample")
    def collect_sample(self, request, pk=None):
        item_ref = self.get_object()
        hospital_id = item_ref.hospital_id
        self._ensure_hospital_access(hospital_id)

        with transaction.atomic():
            visit_id = (
                TestOrder.objects.filter(pk=item_ref.test_order_id, hospital_id=hospital_id)
                .values_list("patient_visit_id", flat=True)
                .first()
            )
            if visit_id:
                from apps.workflow.models import WorkflowInstance

                WorkflowInstance.objects.select_for_update().filter(
                    patient_visit_id=visit_id
                ).first()
                PatientVisit.objects.select_for_update().get(pk=visit_id)

            order = TestOrder.objects.select_for_update().get(
                pk=item_ref.test_order_id,
                hospital_id=hospital_id,
            )
            locked_item = (
                TestOrderItem.objects.select_for_update(of=("self",))
                .select_related("test_order", "diagnostic_test")
                .get(pk=item_ref.pk, hospital_id=hospital_id)
            )
            if order.status == TestOrder.Status.CANCELLED:
                raise ValidationError({
                    "test_order": "Cannot collect sample for an item belonging to a cancelled order."
                })
            if locked_item.status in {
                TestOrderItem.Status.PROCESSING,
                TestOrderItem.Status.CANCELLED,
                TestOrderItem.Status.COMPLETED,
            }:
                raise ValidationError({
                    "status": f"Cannot collect sample for an item with status '{locked_item.status}'."
                })
            locked_item.status = TestOrderItem.Status.SAMPLE_COLLECTED
            if locked_item.sample_collected_at is None:
                locked_item.sample_collected_at = timezone.now()
            locked_item.processed_by_hospital_user_id = get_hospital_user_id(request.user, hospital_id)
            locked_item.full_clean()
            locked_item.save(update_fields=[
                "status", "sample_collected_at", "processed_by_hospital_user_id"
            ])
            sync_test_order_status(locked_item.test_order_id, hospital_id)
            locked_item.test_order.refresh_from_db(fields=["status"])

        return Response(self.get_serializer(locked_item).data)

class TestResultViewSet(BaseDiagnosticViewSet):
    queryset = TestResult.objects.select_related(
        "test_order_item", "test_order_item__diagnostic_test"
    ).all()
    serializer_class = TestResultSerializer
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    filterset_fields = ["hospital_id", "test_order_item", "flag"]
    search_fields = ["parameter_name", "result_value"]

    def perform_create(self, serializer):
        hospital_id = serializer.validated_data.get("hospital_id")
        if not hospital_id:
            raise ValidationError({"hospital_id": "Hospital ID is required."})
        self._ensure_hospital_access(hospital_id)
        order_item = serializer.validated_data.get("test_order_item")

        with transaction.atomic():
            locked_item = None
            if order_item:
                visit_id = (
                    TestOrder.objects.filter(pk=order_item.test_order_id, hospital_id=hospital_id)
                    .values_list("patient_visit_id", flat=True)
                    .first()
                )
                if visit_id:
                    from apps.workflow.models import WorkflowInstance

                    WorkflowInstance.objects.select_for_update().filter(
                        patient_visit_id=visit_id
                    ).first()
                    PatientVisit.objects.select_for_update().get(pk=visit_id)

                order = TestOrder.objects.select_for_update().get(
                    pk=order_item.test_order_id,
                    hospital_id=hospital_id,
                )
                locked_item = TestOrderItem.objects.select_for_update(of=("self",)).get(
                    pk=order_item.pk,
                    hospital_id=hospital_id,
                )
                report = (
                    DiagnosticReport.objects.select_for_update()
                    .filter(test_order_id=order.id, hospital_id=hospital_id)
                    .first()
                )
                if order.status == TestOrder.Status.CANCELLED:
                    raise ValidationError({
                        "test_order_item": "Cannot add test results for a cancelled test order."
                    })
                if locked_item.status == TestOrderItem.Status.CANCELLED:
                    raise ValidationError({
                        "test_order_item": "Cannot add test results for a cancelled order item."
                    })
                if report is not None and (
                    report.status == DiagnosticReport.Status.VERIFIED
                    or report.released_at is not None
                ):
                    raise ValidationError({
                        "report": "Cannot add test results after the diagnostic report has been verified or released."
                    })

            serializer.save(
                entered_by_hospital_user_id=get_hospital_user_id(self.request.user, hospital_id)
            )
            if locked_item:
                if locked_item.status in {
                    TestOrderItem.Status.ORDERED,
                    TestOrderItem.Status.SAMPLE_COLLECTED,
                }:
                    locked_item.status = TestOrderItem.Status.PROCESSING
                    locked_item.save(update_fields=["status"])
                sync_test_order_status(locked_item.test_order_id, locked_item.hospital_id)

    def perform_update(self, serializer):
        instance = serializer.instance
        hospital_id = instance.hospital_id
        self._ensure_hospital_access(hospital_id)

        if (
            "hospital_id" in serializer.validated_data
            and str(serializer.validated_data["hospital_id"]) != str(hospital_id)
        ):
            raise ValidationError({"hospital_id": "Hospital cannot be changed for an existing test result."})
        if (
            "test_order_item" in serializer.validated_data
            and serializer.validated_data["test_order_item"].pk != instance.test_order_item_id
        ):
            raise ValidationError({"test_order_item": "Order item cannot be changed for an existing test result."})

        with transaction.atomic():
            order_id = (
                TestOrderItem.objects.filter(pk=instance.test_order_item_id, hospital_id=hospital_id)
                .values_list("test_order_id", flat=True)
                .first()
            )
            visit_id = (
                TestOrder.objects.filter(pk=order_id, hospital_id=hospital_id)
                .values_list("patient_visit_id", flat=True)
                .first()
            )
            if visit_id:
                from apps.workflow.models import WorkflowInstance

                WorkflowInstance.objects.select_for_update().filter(
                    patient_visit_id=visit_id
                ).first()
                PatientVisit.objects.select_for_update().get(pk=visit_id)

            order = TestOrder.objects.select_for_update().get(
                pk=order_id,
                hospital_id=hospital_id,
            )
            locked_item = TestOrderItem.objects.select_for_update(of=("self",)).get(
                pk=instance.test_order_item_id,
                hospital_id=hospital_id,
            )
            report = (
                DiagnosticReport.objects.select_for_update()
                .filter(test_order_id=order.id, hospital_id=hospital_id)
                .first()
            )
            locked_result = TestResult.objects.select_for_update(of=("self",)).get(
                pk=instance.pk,
                hospital_id=hospital_id,
            )
            if order.status == TestOrder.Status.CANCELLED:
                raise ValidationError({
                    "test_order_item": "Cannot modify test results for a cancelled test order."
                })
            if locked_item.status == TestOrderItem.Status.CANCELLED:
                raise ValidationError({
                    "test_order_item": "Cannot modify test results for a cancelled order item."
                })
            if report is not None and (
                report.status == DiagnosticReport.Status.VERIFIED
                or report.released_at is not None
            ):
                raise ValidationError({
                    "report": "Cannot modify test results after the diagnostic report has been verified or released."
                })

            serializer.instance = locked_result
            serializer.save(hospital_id=hospital_id)


class DiagnosticReportViewSet(BaseDiagnosticViewSet):
    queryset = DiagnosticReport.objects.select_related(
        "test_order", "test_order__patient"
    ).all()
    serializer_class = DiagnosticReportSerializer
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    filterset_fields = ["hospital_id", "test_order", "status", "released_at"]
    search_fields = ["report_number", "status", "test_order__patient__patient_number"]

    def _require_verifier_role(self, hospital_id):
        if self.request.user.is_superuser:
            return
        Employee, EmployeeRole, _, _ = get_employee_model_and_enums()
        if Employee is None:
            raise PermissionDenied("Hospital employee RBAC is not enabled in this environment.")
        employee = get_active_employee_for_hospital(self.request.user, hospital_id)
        if not employee or employee.role not in {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.DOCTOR,
        }:
            raise PermissionDenied("Only a Hospital Admin or Doctor can verify reports.")

    def perform_create(self, serializer):
        hospital_id = serializer.validated_data.get("hospital_id")
        if not hospital_id:
            raise ValidationError({"hospital_id": "Hospital ID is required."})
        self._ensure_hospital_access(hospital_id)
        test_order = serializer.validated_data.get("test_order")
        with transaction.atomic():
            if test_order is not None:
                visit_id = (
                    TestOrder.objects.filter(pk=test_order.pk, hospital_id=hospital_id)
                    .values_list("patient_visit_id", flat=True)
                    .first()
                )
                if visit_id:
                    from apps.workflow.models import WorkflowInstance

                    WorkflowInstance.objects.select_for_update().filter(
                        patient_visit_id=visit_id
                    ).first()
                    PatientVisit.objects.select_for_update().get(pk=visit_id)

                order = TestOrder.objects.select_for_update().get(
                    pk=test_order.pk,
                    hospital_id=hospital_id,
                )
                if order.status == TestOrder.Status.CANCELLED:
                    raise ValidationError({
                        "test_order": "Cannot create a diagnostic report for a cancelled test order."
                    })
            serializer.save()

    @action(detail=True, methods=["post"], url_path="submit-for-verification")
    def submit_for_verification(self, request, pk=None):
        report = self.get_object()
        self._ensure_hospital_access(report.hospital_id)
        try:
            report = submit_report_for_verification(report)
        except (DjangoValidationError, ValueError) as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": str(exc)}
            raise ValidationError(detail)
        return Response(self.get_serializer(report).data)

    def perform_update(self, serializer):
        instance = serializer.instance
        hospital_id = instance.hospital_id
        self._ensure_hospital_access(hospital_id)
        if (
            "hospital_id" in serializer.validated_data
            and str(serializer.validated_data["hospital_id"]) != str(hospital_id)
        ):
            raise ValidationError({"hospital_id": "Hospital cannot be changed for an existing report."})
        if (
            "test_order" in serializer.validated_data
            and serializer.validated_data["test_order"].pk != instance.test_order_id
        ):
            raise ValidationError({"test_order": "Test order cannot be changed for an existing report."})

        with transaction.atomic():
            visit_id = (
                TestOrder.objects.filter(pk=instance.test_order_id, hospital_id=hospital_id)
                .values_list("patient_visit_id", flat=True)
                .first()
            )
            if visit_id:
                from apps.workflow.models import WorkflowInstance

                WorkflowInstance.objects.select_for_update().filter(
                    patient_visit_id=visit_id
                ).first()
                PatientVisit.objects.select_for_update().get(pk=visit_id)

            order = TestOrder.objects.select_for_update().get(
                pk=instance.test_order_id,
                hospital_id=hospital_id,
            )
            locked_report = DiagnosticReport.objects.select_for_update(of=("self",)).get(
                pk=instance.pk,
                hospital_id=hospital_id,
            )
            if order.status == TestOrder.Status.CANCELLED:
                raise ValidationError({
                    "status": "Reports for a cancelled test order cannot be modified."
                })
            if (
                locked_report.status == DiagnosticReport.Status.VERIFIED
                or locked_report.released_at is not None
            ):
                raise ValidationError({
                    "status": "Verified or released diagnostic reports cannot be modified."
                })
            serializer.instance = locked_report
            super().perform_update(serializer)

    @action(detail=True, methods=["post"], url_path="verify")
    def verify(self, request, pk=None):
        report = self.get_object()
        self._require_verifier_role(report.hospital_id)
        try:
            report = verify_report(
                report, get_hospital_user_id(request.user, report.hospital_id)
            )
        except (DjangoValidationError, ValueError) as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": str(exc)}
            raise ValidationError(detail)
        return Response(self.get_serializer(report).data)

    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, pk=None):
        report = self.get_object()
        self._require_verifier_role(report.hospital_id)
        raw_reason = request.data.get("reason")
        if not isinstance(raw_reason, str) or not raw_reason.strip():
            raise ValidationError({"reason": "Rejection reason must be a non-empty string."})
        reason = raw_reason.strip()
        report = reject_report(
            report,
            get_hospital_user_id(request.user, report.hospital_id),
            reason=reason,
        )
        return Response(self.get_serializer(report).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="issue-access-token")
    def issue_access_token(self, request, pk=None):
        report = self.get_object()
        self._require_verifier_role(report.hospital_id)
        try:
            token, raw_token = issue_report_access_token(
                report,
                created_by_hospital_user_id=get_hospital_user_id(request.user, report.hospital_id),
            )
        except (DjangoValidationError, ValueError) as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": str(exc)}
            raise ValidationError(detail)
        return Response({
            "access_token": raw_token,
            "expires_at": token.expires_at,
            "access_path": f"/api/diagnostic/report-access/{raw_token}/",
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="revoke-access-tokens")
    def revoke_access_tokens(self, request, pk=None):
        report = self.get_object()
        self._require_verifier_role(report.hospital_id)
        revoked_count = ReportAccessToken.objects.filter(
            report=report,
            hospital_id=report.hospital_id,
            revoked_at__isnull=True,
        ).update(revoked_at=timezone.now())
        return Response({"revoked_tokens": revoked_count})

    @action(detail=True, methods=["post"], url_path="record-delivery")
    def record_delivery(self, request, pk=None):
        report = self.get_object()
        self._ensure_hospital_access(report.hospital_id)
        method = request.data.get("method")
        delivered_to = request.data.get("delivered_to", "")
        notes = request.data.get("notes", "")
        try:
            delivery = record_report_delivery(
                report=report,
                method=method,
                delivered_by_hospital_user_id=get_hospital_user_id(request.user, report.hospital_id),
                delivered_to=delivered_to,
                notes=notes,
            )
        except (DjangoValidationError, ValueError) as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": str(exc)}
            raise ValidationError(detail)
        return Response(
            ReportDeliverySerializer(delivery).data,
            status=status.HTTP_201_CREATED,
        )


class ReportDeliveryViewSet(BaseDiagnosticViewSet):
    """Hospital-scoped read-only historical report delivery log."""

    http_method_names = ["get", "head", "options"]
    queryset = ReportDelivery.objects.select_related("report", "report__test_order").order_by("-delivered_at")
    serializer_class = ReportDeliverySerializer
    filterset_fields = ["hospital_id", "report", "method"]
    search_fields = ["delivered_to", "notes", "report__report_number"]


class PublicReportAccessView(APIView):
    """
    Patient-facing bearer-token endpoint. The token is high entropy, stored hashed,
    expires, and can be revoked by hospital staff.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request, token):
        try:
            report = resolve_report_access_token(token)
        except (DjangoValidationError, ValueError) as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": str(exc)}
            raise ValidationError(detail)

        order_items = TestOrderItem.objects.filter(
            hospital_id=report.hospital_id,
            test_order_id=report.test_order_id,
        ).exclude(status=TestOrderItem.Status.CANCELLED).select_related("diagnostic_test")

        results = TestResult.objects.filter(
            hospital_id=report.hospital_id,
            test_order_item__test_order_id=report.test_order_id,
        ).values(
            "test_order_item_id",
            "parameter_name",
            "result_value",
            "unit",
            "reference_range",
            "flag",
        )

        return Response({
            "report_number": report.report_number,
            "summary": report.summary,
            "file_url": report.file_url,
            "verified_at": report.verified_at,
            "released_at": report.released_at,
            "tests": [
                {
                    "test_order_item_id": str(item.id),
                    "test_code": item.diagnostic_test.test_code if item.diagnostic_test_id else "",
                    "test_name": item.diagnostic_test.name if item.diagnostic_test_id else item.manual_test_name,
                    "status": item.status,
                    "sample_collected_at": item.sample_collected_at,
                }
                for item in order_items
            ],
            "results": list(results),
        })

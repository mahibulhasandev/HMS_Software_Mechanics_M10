import uuid
from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.db.models import Prefetch, ProtectedError
from django.apps import apps

from .models import Patient, PatientVisit
from .serializers import (
    AccountantPatientVisitSerializer,
    PatientSerializer,
    PatientVisitSerializer,
)
from .permissions import (
    CanCheckoutPatientVisit,
    IsHospitalStaffForPatient,
    get_active_employee_for_hospital,
    get_employee_model_and_enums,
)


class PatientViewSet(viewsets.ModelViewSet):
    """
    Hospital-scoped, RBAC-protected API for Patient management.
    - List/Retrieve: Hospital Admin, Doctor, Nurse, Receptionist.
    - Create/Update: Hospital Admin, Doctor, Nurse, Receptionist.
    - Delete: Strictly Hospital Admin.
    """
    serializer_class = PatientSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsHospitalStaffForPatient]

    filterset_fields = [
        "hospital",
        "gender",
        "status",
        "blood_group",
    ]

    search_fields = [
        "patient_number",
        "first_name",
        "last_name",
        "phone",
        "email",
    ]

    def get_queryset(self):
        user = self.request.user
        qs = Patient.objects.select_related("hospital").all()
        hospital_id = (
            self.request.headers.get("X-Hospital-ID")
            or self.request.query_params.get("hospital")
        )
        if hospital_id:
            try:
                hospital_id = str(uuid.UUID(str(hospital_id).strip()))
            except (ValueError, TypeError, AttributeError):
                raise ValidationError({"hospital": "Invalid hospital UUID."})

        if user.is_superuser:
            if hospital_id:
                return qs.filter(hospital_id=hospital_id)
            return qs

        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
        if not Employee:
            # Fallback for environment without core installed
            return qs

        patient_read_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
            EmployeeRole.RECEPTIONIST,
        }

        if hospital_id:
            emp = get_active_employee_for_hospital(user, hospital_id)
            if not emp or emp.role not in patient_read_roles:
                return qs.none()
            return qs.filter(hospital_id=hospital_id)

        user_hospitals = Employee.objects.filter(
            user=user,
            hospital__status="active",
            role__in=patient_read_roles,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).values_list("hospital_id", flat=True)

        return qs.filter(hospital_id__in=user_hospitals)

    def perform_create(self, serializer):
        user = self.request.user
        target_hospital = serializer.validated_data.get("hospital")

        if not target_hospital:
            raise ValidationError({"hospital": "Hospital is required."})

        req_hid = (
            self.request.headers.get("X-Hospital-ID")
            or self.request.query_params.get("hospital")
        )
        if req_hid and str(req_hid).strip() != str(target_hospital.id):
            raise ValidationError({
                "hospital": "Hospital in payload does not match active hospital context."
            })

        if not user.is_superuser:
            Employee, EmployeeRole, _, _ = get_employee_model_and_enums()
            if Employee:
                allowed_create_roles = {
                    EmployeeRole.HOSPITAL_ADMIN,
                    EmployeeRole.DOCTOR,
                    EmployeeRole.NURSE,
                    EmployeeRole.RECEPTIONIST,
                }
                emp = get_active_employee_for_hospital(user, target_hospital.id)
                if not emp or emp.role not in allowed_create_roles:
                    raise PermissionDenied("You are not an authorized staff member for this hospital.")

        serializer.save()

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance

        if not user.is_superuser:
            Employee, _, _, _ = get_employee_model_and_enums()
            if Employee:
                emp = get_active_employee_for_hospital(user, instance.hospital_id)
                if not emp:
                    raise PermissionDenied("You are not authorized to modify patient records for this hospital.")

        target_hospital = serializer.validated_data.get("hospital")
        if (
            "hospital" in serializer.validated_data
            and target_hospital is not None
            and target_hospital.id != instance.hospital_id
        ):
            raise ValidationError({
                "hospital": "Hospital cannot be changed for an existing patient."
            })

        serializer.save(hospital=instance.hospital)

    def perform_destroy(self, instance):
        user = self.request.user
        if not user.is_superuser:
            Employee, EmployeeRole, _, _ = get_employee_model_and_enums()
            if Employee:
                emp = get_active_employee_for_hospital(user, instance.hospital_id)
                if not emp or emp.role != EmployeeRole.HOSPITAL_ADMIN:
                    raise PermissionDenied("Only a Hospital Administrator can delete patient records.")

        if apps.is_installed("apps.accounting") or apps.is_installed("accounting"):
            from apps.accounting.models import Invoice
            from apps.accounting.rls import accounting_rls_context

            with transaction.atomic():
                with accounting_rls_context(instance.hospital_id):
                    has_invoices = Invoice.objects.filter(
                        hospital_id=instance.hospital_id,
                        patient_id=instance.id,
                    ).exists()
            if has_invoices:
                raise ValidationError({
                    "detail": (
                        "Cannot delete this patient because accounting invoices exist. "
                        "Archive or deactivate the patient instead."
                    )
                })

        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": (
                    "Cannot delete this patient because historical visit, appointment, "
                    "or pharmacy records exist. Archive or deactivate the patient instead."
                )
            })

    @staticmethod
    def _serialize_diagnostic_order(order):
        report = getattr(order, "diagnostic_report", None)
        return {
            "id": str(order.id),
            "hospital_id": str(order.hospital_id),
            "patient_visit_id": str(order.patient_visit_id) if order.patient_visit_id else None,
            "source_type": order.source_type,
            "internal_prescription_id": (
                str(order.internal_prescription_id) if order.internal_prescription_id else None
            ),
            "status": order.status,
            "created_at": order.created_at,
            "items": [
                {
                    "id": str(item.id),
                    "diagnostic_test_id": str(item.diagnostic_test_id) if item.diagnostic_test_id else None,
                    "test_code": item.diagnostic_test.test_code if item.diagnostic_test else "",
                    "test_name": item.diagnostic_test.name if item.diagnostic_test else (item.manual_test_name or ""),
                    "manual_test_name": item.manual_test_name,
                    "status": item.status,
                    "price_at_order": f"{item.price_at_order:.2f}" if item.price_at_order is not None else None,
                    "results": [
                        {
                            "id": str(res.id),
                            "parameter_name": res.parameter_name,
                            "result_value": res.result_value,
                            "unit": res.unit,
                            "reference_range": res.reference_range,
                            "flag": res.flag,
                        }
                        for res in item.results.all()
                    ],
                }
                for item in order.items.all()
            ],
            "diagnostic_report": (
                {
                    "id": str(report.id),
                    "report_number": report.report_number,
                    "status": report.status,
                    "summary": report.summary,
                    "released_at": getattr(report, "released_at", None),
                }
                if report
                else None
            ),
        }

    @action(detail=True, methods=["get"], url_path="history")
    def history(self, request, pk=None):
        """
        GET /api/patients/<uuid:id>/history/
        Hospital-scoped longitudinal patient history across PatientVisits,
        Consultations, Diagnoses, Prescriptions, and Diagnostic orders/results/reports.
        """
        patient = self.get_object()
        hospital_id = patient.hospital_id

        from apps.clinic.models import Consultation, Diagnosis, Prescription
        from apps.diagnostic.models import TestOrder

        visits = (
            PatientVisit.objects.filter(hospital_id=hospital_id, patient=patient)
            .prefetch_related(
                Prefetch(
                    "consultations",
                    queryset=Consultation.objects.filter(hospital_id=hospital_id)
                    .select_related("doctor")
                    .prefetch_related(
                        Prefetch(
                            "diagnoses",
                            queryset=Diagnosis.objects.filter(hospital_id=hospital_id).order_by("created_at"),
                        ),
                        Prefetch(
                            "prescriptions",
                            queryset=Prescription.objects.filter(hospital_id=hospital_id)
                            .prefetch_related("items")
                            .order_by("prescribed_at"),
                        ),
                    )
                    .order_by("created_at"),
                ),
                Prefetch(
                    "diagnostic_orders",
                    queryset=TestOrder.objects.filter(hospital_id=hospital_id)
                    .prefetch_related("items__diagnostic_test", "items__results", "diagnostic_report")
                    .order_by("created_at"),
                ),
            )
            .order_by("-visit_date", "-created_at")
        )

        standalone_orders = (
            TestOrder.objects.filter(
                hospital_id=hospital_id,
                patient=patient,
                patient_visit__isnull=True,
            )
            .prefetch_related("items__diagnostic_test", "items__results", "diagnostic_report")
            .order_by("-created_at")
        )

        visit_entries = []
        for visit in visits:
            visit_data = PatientVisitSerializer(visit).data
            visit_data["consultations"] = [
                {
                    "id": str(cons.id),
                    "doctor_id": str(cons.doctor_id),
                    "doctor_name": cons.doctor.full_name,
                    "status": cons.status,
                    "complaints": cons.complaints,
                    "examination_notes": cons.examination_notes,
                    "advice": cons.advice,
                    "follow_up_date": cons.follow_up_date,
                    "completed_at": cons.completed_at,
                    "diagnoses": [
                        {
                            "id": str(diag.id),
                            "diagnosis_name": diag.diagnosis_name,
                            "icd_code": diag.icd_code,
                            "diagnosis_type": diag.diagnosis_type,
                            "notes": diag.notes,
                        }
                        for diag in cons.diagnoses.all()
                    ],
                    "prescriptions": [
                        {
                            "id": str(rx.id),
                            "notes": rx.notes,
                            "prescribed_at": rx.prescribed_at,
                            "items": [
                                {
                                    "id": str(item.id),
                                    "medicine_id": str(item.medicine_id) if item.medicine_id else None,
                                    "manual_medicine_name": item.manual_medicine_name,
                                    "manual_medicine_details": item.manual_medicine_details,
                                    "dosage": item.dosage,
                                    "frequency": item.frequency,
                                    "duration_days": item.duration_days,
                                    "quantity": item.quantity,
                                    "instructions": item.instructions,
                                }
                                for item in rx.items.all()
                            ],
                        }
                        for rx in cons.prescriptions.all()
                    ],
                }
                for cons in visit.consultations.all()
            ]
            visit_data["diagnostic_orders"] = [
                self._serialize_diagnostic_order(order)
                for order in visit.diagnostic_orders.all()
            ]
            visit_entries.append(visit_data)

        return Response(
            {
                "patient": PatientSerializer(patient).data,
                "visits": visit_entries,
                "standalone_diagnostic_orders": [
                    self._serialize_diagnostic_order(order) for order in standalone_orders
                ],
            }
        )


class PatientVisitViewSet(viewsets.ModelViewSet):
    """
    Hospital-scoped, RBAC-protected API for PatientVisit management.
    - List/Retrieve: Hospital Admin, Doctor, Nurse, Receptionist.
    - Create: Hospital Admin, Doctor, Nurse, Receptionist.
    - Update: Hospital Admin, Doctor, Nurse.
    - Delete: Disabled (HTTP 405) to preserve clinical visit history.
    """
    serializer_class = PatientVisitSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsHospitalStaffForPatient]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    filterset_fields = [
        "hospital",
        "patient",
        "visit_type",
        "status",
    ]

    search_fields = [
        "visit_number",
        "patient__patient_number",
        "patient__first_name",
        "patient__phone",
    ]

    ordering_fields = [
        "visit_date",
        "created_at",
    ]

    def get_serializer_class(self):
        user = getattr(self.request, "user", None)
        if user and user.is_superuser:
            return PatientVisitSerializer

        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
        if not Employee:
            return PatientVisitSerializer

        full_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
            EmployeeRole.RECEPTIONIST,
        }

        if not user or not user.is_authenticated:
            return AccountantPatientVisitSerializer

        hospital_id = (
            self.request.headers.get("X-Hospital-ID")
            or self.request.query_params.get("hospital")
        )
        if hospital_id:
            emp = get_active_employee_for_hospital(user, hospital_id)
            if emp and emp.role in full_roles:
                return PatientVisitSerializer
            return AccountantPatientVisitSerializer

        if Employee.objects.filter(
            user=user,
            hospital__status="active",
            role=EmployeeRole.ACCOUNTANT,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).exists():
            return AccountantPatientVisitSerializer

        if Employee.objects.filter(
            user=user,
            hospital__status="active",
            role__in=full_roles,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).exists():
            return PatientVisitSerializer

        return AccountantPatientVisitSerializer

    def filter_queryset(self, queryset):
        if self.get_serializer_class() is AccountantPatientVisitSerializer:
            original_search_fields = self.search_fields
            self.search_fields = ["visit_number"]
            try:
                return super().filter_queryset(queryset)
            finally:
                self.search_fields = original_search_fields
        return super().filter_queryset(queryset)

    def get_queryset(self):
        user = self.request.user
        qs = PatientVisit.objects.select_related("hospital", "patient").all()
        hospital_id = (
            self.request.headers.get("X-Hospital-ID")
            or self.request.query_params.get("hospital")
        )
        if hospital_id:
            try:
                hospital_id = str(uuid.UUID(str(hospital_id).strip()))
            except (ValueError, TypeError, AttributeError):
                raise ValidationError({"hospital": "Invalid hospital UUID."})

        if user.is_superuser:
            if hospital_id:
                return qs.filter(hospital_id=hospital_id)
            return qs

        Employee, EmployeeRole, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
        if not Employee:
            return qs

        patient_read_roles = {
            EmployeeRole.HOSPITAL_ADMIN,
            EmployeeRole.DOCTOR,
            EmployeeRole.NURSE,
            EmployeeRole.RECEPTIONIST,
            EmployeeRole.ACCOUNTANT,
        }

        if hospital_id:
            emp = get_active_employee_for_hospital(user, hospital_id)
            if not emp or emp.role not in patient_read_roles:
                return qs.none()
            return qs.filter(hospital_id=hospital_id)

        user_hospitals = Employee.objects.filter(
            user=user,
            hospital__status="active",
            role__in=patient_read_roles,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).values_list("hospital_id", flat=True)

        return qs.filter(hospital_id__in=user_hospitals)

    def perform_create(self, serializer):
        user = self.request.user
        target_hospital = serializer.validated_data.get("hospital")

        if not target_hospital:
            raise ValidationError({"hospital": "Hospital is required."})

        req_hid = (
            self.request.headers.get("X-Hospital-ID")
            or self.request.query_params.get("hospital")
        )
        if req_hid and str(req_hid).strip() != str(target_hospital.id):
            raise ValidationError({
                "hospital": "Hospital in payload does not match active hospital context."
            })

        if not user.is_superuser:
            Employee, EmployeeRole, _, _ = get_employee_model_and_enums()
            if Employee:
                allowed_create_roles = {
                    EmployeeRole.HOSPITAL_ADMIN,
                    EmployeeRole.DOCTOR,
                    EmployeeRole.NURSE,
                    EmployeeRole.RECEPTIONIST,
                }
                emp = get_active_employee_for_hospital(user, target_hospital.id)
                if not emp or emp.role not in allowed_create_roles:
                    raise PermissionDenied("You are not an authorized staff member for this hospital.")

        with transaction.atomic():
            visit = serializer.save()
            from apps.workflow.integrations import on_walk_in_visit_created

            on_walk_in_visit_created(visit)

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance

        if not user.is_superuser:
            Employee, _, _, _ = get_employee_model_and_enums()
            if Employee:
                emp = get_active_employee_for_hospital(user, instance.hospital_id)
                if not emp:
                    raise PermissionDenied("You are not authorized to modify patient visit records for this hospital.")

        target_hospital = serializer.validated_data.get("hospital")
        if (
            "hospital" in serializer.validated_data
            and target_hospital is not None
            and target_hospital.id != instance.hospital_id
        ):
            raise ValidationError({
                "hospital": "Hospital cannot be changed for an existing patient visit."
            })

        target_patient = serializer.validated_data.get("patient")
        if target_patient is not None and target_patient.hospital_id != instance.hospital_id:
            raise ValidationError({
                "patient": "Patient does not belong to this hospital."
            })

        serializer.save(hospital=instance.hospital)

    @action(
        detail=True,
        methods=["post"],
        url_path="checkout",
        permission_classes=[IsAuthenticated, CanCheckoutPatientVisit],
    )
    def checkout(self, request, pk=None):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from apps.workflow.services import WorkflowOrchestrator

        visit = self.get_object()
        actor_employee = getattr(request, "active_employee", None) or get_active_employee_for_hospital(
            request.user, visit.hospital_id
        )
        try:
            updated_visit = WorkflowOrchestrator.checkout_visit(
                visit.id,
                actor_user=request.user,
                actor_employee=actor_employee,
                reason=request.data.get("reason") or "Clinic checkout completed.",
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            raise ValidationError(detail)
        return Response(self.get_serializer(updated_visit).data)

    @action(
        detail=True,
        methods=["post"],
        url_path="cancel",
        permission_classes=[IsAuthenticated, CanCheckoutPatientVisit],
    )
    def cancel(self, request, pk=None):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from apps.workflow.integrations import on_visit_cancelled

        visit = self.get_object()
        raw_reason = request.data.get("reason")
        if not isinstance(raw_reason, str) or not raw_reason.strip():
            raise ValidationError({"reason": "Cancellation reason must be a non-empty string."})
        reason = raw_reason.strip()

        actor_employee = getattr(request, "active_employee", None) or get_active_employee_for_hospital(
            request.user, visit.hospital_id
        )
        try:
            updated_visit = on_visit_cancelled(
                visit,
                actor_user=request.user,
                actor_employee=actor_employee,
                reason=reason,
            )
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            raise ValidationError(detail)
        return Response(self.get_serializer(updated_visit).data, status=status.HTTP_200_OK)

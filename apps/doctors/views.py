from django.db.models import Q
from rest_framework import viewsets, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.doctors.models import DoctorDepartment, DoctorSpecialization, Doctor
from apps.doctors.serializers import (
    DoctorDepartmentSerializer,
    DoctorSpecializationSerializer,
    DoctorSerializer,
    DoctorSelfUpdateSerializer,
)
from apps.doctors.permissions import (
    IsHospitalStaffReadOrAdminDoctorWrite,
    get_hospital_id_from_request,
)
from apps.patients.permissions import (
    get_active_employee_for_hospital,
    get_employee_model_and_enums,
)


def _get_user_hospital_ids(user):
    Employee, _, ApprovalStatus, EmploymentStatus = get_employee_model_and_enums()
    if not Employee:
        return []
    return list(
        Employee.objects.filter(
            user=user,
            approval_status=ApprovalStatus.APPROVED,
            employment_status=EmploymentStatus.ACTIVE,
        ).values_list("hospital_id", flat=True)
    )


class DoctorDepartmentViewSet(viewsets.ModelViewSet):
    serializer_class = DoctorDepartmentSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = DoctorDepartment.objects.select_related("hospital").all()
        hospital_id = get_hospital_id_from_request(self.request)

        if user.is_superuser:
            if hospital_id:
                qs = qs.filter(hospital_id=hospital_id)
        else:
            if hospital_id:
                if not get_active_employee_for_hospital(user, hospital_id):
                    return qs.none()
                qs = qs.filter(hospital_id=hospital_id)
            else:
                qs = qs.filter(hospital_id__in=_get_user_hospital_ids(user))

        is_active = self.request.query_params.get("is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == "true")

        return qs

    def perform_create(self, serializer):
        user = self.request.user
        hospital = serializer.validated_data.get("hospital")
        if not hospital:
            raise ValidationError({"hospital": "Hospital is required."})
        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, hospital.id)
            if not employee or employee.role not in {"hospital_admin", "admin"}:
                raise PermissionDenied("Only hospital administrators can create doctor departments.")
        serializer.save()


class DoctorSpecializationViewSet(viewsets.ModelViewSet):
    serializer_class = DoctorSpecializationSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = DoctorSpecialization.objects.select_related("hospital", "department").all()
        hospital_id = get_hospital_id_from_request(self.request)

        if user.is_superuser:
            if hospital_id:
                qs = qs.filter(hospital_id=hospital_id)
        else:
            if hospital_id:
                if not get_active_employee_for_hospital(user, hospital_id):
                    return qs.none()
                qs = qs.filter(hospital_id=hospital_id)
            else:
                qs = qs.filter(hospital_id__in=_get_user_hospital_ids(user))

        department_id = self.request.query_params.get("department")
        if department_id:
            qs = qs.filter(department_id=department_id)

        is_active = self.request.query_params.get("is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active.lower() == "true")

        return qs

    def perform_create(self, serializer):
        user = self.request.user
        hospital = serializer.validated_data.get("hospital")
        if not hospital:
            raise ValidationError({"hospital": "Hospital is required."})
        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, hospital.id)
            if not employee or employee.role not in {"hospital_admin", "admin"}:
                raise PermissionDenied("Only hospital administrators can create specializations.")
        serializer.save()


class DoctorViewSet(viewsets.ModelViewSet):
    serializer_class = DoctorSerializer
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsHospitalStaffReadOrAdminDoctorWrite]

    def get_queryset(self):
        user = self.request.user
        qs = Doctor.objects.select_related(
            "hospital", "department", "specialization", "employee"
        ).all()
        hospital_id = get_hospital_id_from_request(self.request)

        if user.is_superuser:
            if hospital_id:
                qs = qs.filter(hospital_id=hospital_id)
        else:
            if hospital_id:
                if not get_active_employee_for_hospital(user, hospital_id):
                    return qs.none()
                qs = qs.filter(hospital_id=hospital_id)
            else:
                qs = qs.filter(hospital_id__in=_get_user_hospital_ids(user))

        department_id = self.request.query_params.get("department")
        specialization_id = self.request.query_params.get("specialization")
        status_param = self.request.query_params.get("status")
        search = self.request.query_params.get("search")

        if department_id:
            qs = qs.filter(department_id=department_id)
        if specialization_id:
            qs = qs.filter(specialization_id=specialization_id)
        if status_param:
            qs = qs.filter(status=status_param)
        if search:
            qs = qs.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(doctor_code__icontains=search)
            )

        return qs

    def perform_create(self, serializer):
        user = self.request.user
        hospital = serializer.validated_data.get("hospital")
        if not hospital:
            raise ValidationError({"hospital": "Hospital is required."})

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, hospital.id)
            if not employee or employee.role not in {"hospital_admin", "admin"}:
                raise PermissionDenied("Only hospital administrators can register doctors.")

        serializer.save()

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance

        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, instance.hospital_id)
            if not employee:
                raise PermissionDenied("You are not authorized for this hospital.")

            if employee.role == "doctor":
                if not instance.employee_id or instance.employee_id != employee.id:
                    raise PermissionDenied("Doctors can only update their own profile.")
                self_serializer = DoctorSelfUpdateSerializer(
                    instance, data=self.request.data, partial=True
                )
                self_serializer.is_valid(raise_exception=True)
                self_serializer.save()
                serializer.instance = self_serializer.instance
                return
            elif employee.role not in {"hospital_admin", "admin"}:
                raise PermissionDenied("You do not have permission to modify doctor profiles.")

        serializer.save()

    def perform_destroy(self, instance):
        user = self.request.user
        if not user.is_superuser:
            employee = get_active_employee_for_hospital(user, instance.hospital_id)
            if not employee or employee.role not in {"hospital_admin", "admin"}:
                raise PermissionDenied("Only hospital administrators can remove doctors.")
        instance.delete()

    @action(detail=False, methods=["get", "patch"], url_path="me")
    def me(self, request):
        hospital_id = get_hospital_id_from_request(request)
        qs = Doctor.objects.select_related(
            "hospital", "department", "specialization", "employee"
        ).filter(employee__user=request.user, status=Doctor.Status.ACTIVE)

        if hospital_id:
            qs = qs.filter(hospital_id=hospital_id)

        doctor = qs.first()
        if not doctor:
            return Response(
                {"detail": "No active doctor profile linked to this account."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if request.method == "PATCH":
            serializer = DoctorSelfUpdateSerializer(doctor, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)

        serializer = DoctorSerializer(doctor)
        return Response(serializer.data)
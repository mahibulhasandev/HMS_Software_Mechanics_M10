from rest_framework import serializers
from django.contrib.auth import get_user_model, authenticate
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone

from apps.hospitals.models import Hospital
from apps.core.models import (
    Department,
    DepartmentType,
    Employee,
    EmployeeRole,
    EmploymentStatus,
    ApprovalStatus,
    phone_validator,
)

User = get_user_model()


# ==============================================================================
# AUTHENTICATION SERIALIZERS
# ==============================================================================

class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(
        required=False,
        help_text="Email address or phone number.",
    )
    identifier = serializers.CharField(
        required=False,
        help_text="Email address or phone number.",
    )
    password = serializers.CharField(
        required=True,
        write_only=True,
        style={"input_type": "password"},
    )

    def validate(self, attrs):
        identifier = attrs.get("identifier") or attrs.get("username")
        password = attrs.get("password")

        if not identifier:
            raise serializers.ValidationError("An email or phone number is required.")

        request = self.context.get("request")
        user = authenticate(request=request, username=identifier, password=password)

        if not user:
            raise serializers.ValidationError(
                "Unable to log in with provided credentials. Please check your email/phone and password."
            )

        if not user.is_active:
            raise serializers.ValidationError(
                "This user account is inactive. Please contact support or your hospital administrator."
            )

        attrs["user"] = user
        return attrs


class UserProfileSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "phone",
            "first_name",
            "last_name",
            "full_name",
            "is_active",
            "is_superuser",
            "date_joined",
        ]
        read_only_fields = ["id", "is_active", "is_superuser", "date_joined"]


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(
        required=True,
        write_only=True,
        style={"input_type": "password"},
    )
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        style={"input_type": "password"},
    )

    def validate_old_password(self, value):
        user = self.context["request"].user
        if not user.check_password(value):
            raise serializers.ValidationError("Current password is not correct.")
        return value

    def validate_new_password(self, value):
        user = self.context["request"].user
        validate_password(value, user)
        return value

    def save(self, **kwargs):
        user = self.context["request"].user
        new_password = self.validated_data["new_password"]
        user.set_password(new_password)
        user.save()
        return user


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        return value.lower().strip()


class PasswordResetConfirmSerializer(serializers.Serializer):
    new_password = serializers.CharField(
        required=True,
        write_only=True,
        style={"input_type": "password"},
    )

    def validate_new_password(self, value):
        user = self.context.get("user")
        validate_password(value, user)
        return value


# ==============================================================================
# DEPARTMENT & EMPLOYEE SERIALIZERS
# ==============================================================================

class DepartmentSerializer(serializers.ModelSerializer):
    hospital_name = serializers.CharField(source="hospital.name", read_only=True)

    class Meta:
        model = Department
        fields = [
            "id",
            "hospital",
            "hospital_name",
            "name",
            "code",
            "department_type",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        if self.instance and "hospital" in attrs and attrs["hospital"] != self.instance.hospital:
            raise serializers.ValidationError({
                "hospital": "Hospital cannot be changed for an existing department."
            })
        return attrs


class EmployeeSerializer(serializers.ModelSerializer):
    user_details = UserProfileSerializer(source="user", read_only=True)
    hospital_name = serializers.CharField(source="hospital.name", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    approved_by_name = serializers.CharField(
        source="approved_by.user.full_name", read_only=True, default=None
    )

    class Meta:
        model = Employee
        fields = [
            "id",
            "user",
            "user_details",
            "hospital",
            "hospital_name",
            "department",
            "department_name",
            "employee_id",
            "designation",
            "role",
            "joining_date",
            "employment_status",
            "approval_status",
            "approved_by",
            "approved_by_name",
            "approved_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "approval_status",
            "approved_by",
            "approved_at",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        request = self.context.get("request")
        actor = getattr(request, "user", None)
        is_superuser = bool(actor and getattr(actor, "is_superuser", False))

        if self.instance is not None:
            if "hospital" in attrs and attrs["hospital"] != self.instance.hospital:
                raise serializers.ValidationError({
                    "hospital": "Hospital cannot be changed for an existing employee record."
                })
            if "user" in attrs and attrs["user"] != self.instance.user:
                raise serializers.ValidationError({
                    "user": "User account cannot be changed for an existing employee record."
                })

        effective_hospital = (
            self.instance.hospital if self.instance is not None else attrs.get("hospital")
        )
        department = attrs.get(
            "department",
            self.instance.department if self.instance is not None else None,
        )
        if (
            department is not None
            and effective_hospital is not None
            and department.hospital_id != effective_hospital.id
        ):
            raise serializers.ValidationError({
                "department": "Department must belong to the employee's hospital."
            })

        if attrs.get("role") == EmployeeRole.HOSPITAL_ADMIN and not is_superuser:
            if self.instance is None or self.instance.role != EmployeeRole.HOSPITAL_ADMIN:
                raise serializers.ValidationError({
                    "role": "Assigning hospital_admin privileges is not permitted."
                })

        if self.instance is not None and actor and not is_superuser and self.instance.user_id == actor.id:
            if "role" in attrs and attrs["role"] != self.instance.role:
                raise serializers.ValidationError({
                    "role": "You cannot change your own role."
                })
            if "employment_status" in attrs and attrs["employment_status"] != self.instance.employment_status:
                raise serializers.ValidationError({
                    "employment_status": "You cannot change your own employment status."
                })

        return attrs


class EmployeeRegistrationSerializer(serializers.ModelSerializer):
    """
    Handles employee application submission.
    Creates an employee record linked to an existing or newly authenticated user.
    Always initializes with approval_status = PENDING.
    """

    class Meta:
        model = Employee
        fields = [
            "id",
            "hospital",
            "department",
            "employee_id",
            "designation",
            "role",
            "joining_date",
        ]
        read_only_fields = ["id"]

    def validate_role(self, value):
        request = self.context.get("request")
        is_superuser = bool(request and getattr(request.user, "is_superuser", False))
        if value == EmployeeRole.HOSPITAL_ADMIN and not is_superuser:
            raise serializers.ValidationError(
                "Registering with hospital_admin privileges is not permitted."
            )
        return value

    def validate(self, attrs):
        hospital = attrs.get("hospital")
        department = attrs.get("department")
        employee_id = attrs.get("employee_id")
        user = self.context["request"].user

        # 1. Department must belong to selected hospital
        if department and hospital and department.hospital_id != hospital.id:
            raise serializers.ValidationError({
                "department": "The selected department does not belong to this hospital."
            })

        # 2. User cannot have duplicate employment in same hospital
        if hospital and user and Employee.objects.filter(hospital=hospital, user=user).exists():
            raise serializers.ValidationError({
                "hospital": "You already have an employment record or pending registration at this hospital."
            })

        # 3. Employee ID uniqueness within hospital
        if hospital and employee_id and Employee.objects.filter(hospital=hospital, employee_id=employee_id).exists():
            raise serializers.ValidationError({
                "employee_id": "An employee with this Employee ID already exists in this hospital."
            })

        return attrs

    def create(self, validated_data):
        user = self.context["request"].user
        validated_data["user"] = user
        validated_data["approval_status"] = ApprovalStatus.PENDING
        validated_data["employment_status"] = EmploymentStatus.ACTIVE
        validated_data["approved_by"] = None
        validated_data["approved_at"] = None
        return super().create(validated_data)


class EmployeeStatusUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Employee
        fields = ["employment_status", "designation", "department", "role"]

    def validate_department(self, department):
        employee = self.instance
        if department and department.hospital_id != employee.hospital_id:
            raise serializers.ValidationError("Department must belong to the same hospital.")
        return department

    def validate_role(self, value):
        request = self.context.get("request")
        actor = getattr(request, "user", None)
        is_superuser = bool(actor and getattr(actor, "is_superuser", False))
        if (
            value == EmployeeRole.HOSPITAL_ADMIN
            and not is_superuser
            and (self.instance is None or self.instance.role != EmployeeRole.HOSPITAL_ADMIN)
        ):
            raise serializers.ValidationError(
                "Assigning hospital_admin privileges is not permitted."
            )
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        actor = getattr(request, "user", None)
        is_superuser = bool(actor and getattr(actor, "is_superuser", False))

        if self.instance is not None and actor and not is_superuser and self.instance.user_id == actor.id:
            if "role" in attrs and attrs["role"] != self.instance.role:
                raise serializers.ValidationError({
                    "role": "You cannot change your own role."
                })
            if "employment_status" in attrs and attrs["employment_status"] != self.instance.employment_status:
                raise serializers.ValidationError({
                    "employment_status": "You cannot change your own employment status."
                })

        return attrs


ROLE_DEPARTMENT_COMPATIBILITY = {
    EmployeeRole.DOCTOR: {DepartmentType.CLINICAL},
    EmployeeRole.NURSE: {DepartmentType.CLINICAL, DepartmentType.NURSING},
    EmployeeRole.RECEPTIONIST: {DepartmentType.ADMINISTRATIVE, DepartmentType.CLINICAL},
    EmployeeRole.PHARMACIST: {DepartmentType.PHARMACY},
    EmployeeRole.LAB_TECHNICIAN: {DepartmentType.DIAGNOSTIC},
    EmployeeRole.ACCOUNTANT: {DepartmentType.ACCOUNTING},
    EmployeeRole.BLOOD_BANK_STAFF: {DepartmentType.DIAGNOSTIC, DepartmentType.CLINICAL, DepartmentType.SUPPORT},
    EmployeeRole.GENERAL_STAFF: set(DepartmentType.values),
}


class StaffOnboardingSerializer(serializers.Serializer):
    """
    Creates a User account and an Employee record atomically for the
    Hospital Administrator's authorized hospital.
    """

    first_name = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    last_name = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_null=True, allow_blank=True, default=None)
    phone = serializers.CharField(
        max_length=20,
        required=False,
        allow_null=True,
        allow_blank=True,
        default=None,
        validators=[phone_validator],
    )
    password = serializers.CharField(
        required=True,
        write_only=True,
        style={"input_type": "password"},
    )
    employee_id = serializers.CharField(max_length=50, required=True)
    designation = serializers.CharField(max_length=100, required=True)
    role = serializers.ChoiceField(choices=EmployeeRole.choices, required=True)
    department = serializers.UUIDField(required=False, allow_null=True, default=None)
    joining_date = serializers.DateField(required=False, default=timezone.localdate)
    auto_approve = serializers.BooleanField(required=False, default=True)

    def validate_role(self, value):
        if value == EmployeeRole.HOSPITAL_ADMIN:
            raise serializers.ValidationError(
                "Assigning hospital_admin privileges is not permitted through staff onboarding."
            )
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate(self, attrs):
        hospital = self.context["hospital"]

        raw_email = attrs.get("email")
        email = raw_email.strip().lower() if isinstance(raw_email, str) and raw_email.strip() else None
        raw_phone = attrs.get("phone")
        phone = raw_phone.strip() if isinstance(raw_phone, str) and raw_phone.strip() else None

        if not email and not phone:
            raise serializers.ValidationError("Either email or phone number is required.")

        if email and User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError({"email": "A user with this email already exists."})
        if phone and User.objects.filter(phone=phone).exists():
            raise serializers.ValidationError({"phone": "A user with this phone number already exists."})

        employee_id = attrs["employee_id"].strip()
        if not employee_id:
            raise serializers.ValidationError({"employee_id": "Employee ID is required."})
        if Employee.objects.filter(hospital=hospital, employee_id=employee_id).exists():
            raise serializers.ValidationError({
                "employee_id": "An employee with this Employee ID already exists in this hospital."
            })

        dept_obj = None
        dept_id = attrs.get("department")
        if dept_id is not None:
            dept_obj = Department.objects.filter(id=dept_id, hospital=hospital, is_active=True).first()
            if not dept_obj:
                raise serializers.ValidationError({
                    "department": "Active department not found in this hospital."
                })
            allowed_types = ROLE_DEPARTMENT_COMPATIBILITY.get(attrs["role"], set())
            if dept_obj.department_type not in allowed_types:
                raise serializers.ValidationError({
                    "department": (
                        f"Role '{attrs['role']}' is incompatible with department type '{dept_obj.department_type}'."
                    )
                })

        attrs["email"] = email
        attrs["phone"] = phone
        attrs["employee_id"] = employee_id
        attrs["department_obj"] = dept_obj
        return attrs

from rest_framework import serializers
from apps.doctors.models import DoctorDepartment, DoctorSpecialization, Doctor


class DoctorDepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = DoctorDepartment
        fields = [
            "id",
            "hospital",
            "name",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class DoctorSpecializationSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)

    class Meta:
        model = DoctorSpecialization
        fields = [
            "id",
            "hospital",
            "department",
            "department_name",
            "name",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        hospital = attrs.get("hospital") or getattr(self.instance, "hospital", None)
        department = attrs.get("department") or getattr(self.instance, "department", None)

        if hospital and department and department.hospital_id != hospital.id:
            raise serializers.ValidationError(
                {"department": "Department must belong to the same hospital."}
            )
        return attrs


class DoctorSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    specialization_name = serializers.CharField(
        source="specialization.name", read_only=True, default=None
    )

    class Meta:
        model = Doctor
        fields = [
            "id",
            "hospital",
            "department",
            "department_name",
            "specialization",
            "specialization_name",
            "employee",
            "doctor_code",
            "first_name",
            "last_name",
            "full_name",
            "gender",
            "date_of_birth",
            "phone",
            "email",
            "address",
            "profile_picture",
            "registration_number",
            "qualifications",
            "experience_years",
            "employment_type",
            "consultation_fee",
            "follow_up_fee",
            "status",
            "joined_date",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        hospital = attrs.get("hospital") or getattr(self.instance, "hospital", None)
        department = attrs.get("department") or getattr(self.instance, "department", None)
        specialization = attrs.get("specialization") or getattr(self.instance, "specialization", None)
        employee = attrs.get("employee") or getattr(self.instance, "employee", None)

        if hospital and department and department.hospital_id != hospital.id:
            raise serializers.ValidationError(
                {"department": "Department must belong to the same hospital."}
            )

        if hospital and specialization:
            if specialization.hospital_id != hospital.id:
                raise serializers.ValidationError(
                    {"specialization": "Specialization must belong to the same hospital."}
                )
            if department and specialization.department_id != department.id:
                raise serializers.ValidationError(
                    {"specialization": "Specialization must belong to the selected department."}
                )

        if employee:
            if hospital and employee.hospital_id != hospital.id:
                raise serializers.ValidationError(
                    {"employee": "Linked employee must belong to the same hospital."}
                )
            if employee.role != "doctor":
                raise serializers.ValidationError(
                    {"employee": "Linked employee must have the doctor role."}
                )
            if employee.approval_status != "approved":
                raise serializers.ValidationError(
                    {"employee": "Linked employee must be approved."}
                )
            if employee.employment_status != "active":
                raise serializers.ValidationError(
                    {"employee": "Linked employee must be active."}
                )

        return attrs


class DoctorSelfUpdateSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    specialization_name = serializers.CharField(
        source="specialization.name", read_only=True, default=None
    )

    class Meta:
        model = Doctor
        fields = [
            "id",
            "hospital",
            "department",
            "department_name",
            "specialization",
            "specialization_name",
            "doctor_code",
            "first_name",
            "last_name",
            "full_name",
            "gender",
            "date_of_birth",
            "phone",
            "email",
            "address",
            "profile_picture",
            "registration_number",
            "qualifications",
            "experience_years",
            "employment_type",
            "consultation_fee",
            "follow_up_fee",
            "status",
            "joined_date",
        ]
        read_only_fields = [
            "id",
            "hospital",
            "department",
            "specialization",
            "doctor_code",
            "first_name",
            "last_name",
            "gender",
            "date_of_birth",
            "registration_number",
            "experience_years",
            "employment_type",
            "consultation_fee",
            "follow_up_fee",
            "status",
            "joined_date",
        ]
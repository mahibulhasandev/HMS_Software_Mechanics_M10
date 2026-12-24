from rest_framework import serializers

from apps.patients.models import PatientVisit

from .models import (
    DiagnosticReport,
    DiagnosticTest,
    ReportDelivery,
    TestCategory,
    TestOrder,
    TestOrderItem,
    TestResult,
)


def _prescription_visit(prescription):
    consultation = getattr(prescription, "consultation", None)
    return getattr(consultation, "patient_visit", None) if consultation else None


class TestCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = TestCategory
        fields = ["id", "hospital_id", "name", "is_active"]
        read_only_fields = ["id"]

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Category name cannot be blank.")
        return value

    def validate(self, attrs):
        if self.instance and "hospital_id" in attrs and attrs["hospital_id"] != self.instance.hospital_id:
            raise serializers.ValidationError({
                "hospital_id": "Changing hospital ownership is not allowed."
            })
        return attrs

    def create(self, validated_data):
        instance = TestCategory(**validated_data)
        instance.full_clean()
        instance.save()
        return instance

    def update(self, instance, validated_data):
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.full_clean()
        instance.save()
        return instance


class DiagnosticTestSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = DiagnosticTest
        fields = [
            "id", "hospital_id", "category", "category_name", "test_code",
            "name", "price", "sample_type", "turnaround_hours", "is_active",
        ]
        read_only_fields = ["id", "category_name"]

    def validate(self, attrs):
        hospital_id = attrs.get("hospital_id", getattr(self.instance, "hospital_id", None))
        if self.instance and "hospital_id" in attrs and attrs["hospital_id"] != self.instance.hospital_id:
            raise serializers.ValidationError({
                "hospital_id": "Changing hospital ownership is not allowed."
            })

        category = attrs.get("category", getattr(self.instance, "category", None))
        if hospital_id and category and category.hospital_id != hospital_id:
            raise serializers.ValidationError({
                "category": "Selected category does not belong to this hospital."
            })

        price = attrs.get("price", getattr(self.instance, "price", None))
        if price is not None and price < 0:
            raise serializers.ValidationError({"price": "Price cannot be negative."})

        turnaround_hours = attrs.get(
            "turnaround_hours", getattr(self.instance, "turnaround_hours", None)
        )
        if turnaround_hours is not None and turnaround_hours <= 0:
            raise serializers.ValidationError({
                "turnaround_hours": "Turnaround hours must be greater than zero."
            })
        return attrs

    def create(self, validated_data):
        instance = DiagnosticTest(**validated_data)
        instance.full_clean()
        instance.save()
        return instance

    def update(self, instance, validated_data):
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.full_clean()
        instance.save()
        return instance


class TestOrderItemSerializer(serializers.ModelSerializer):
    test_name = serializers.SerializerMethodField(read_only=True)
    test_code = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = TestOrderItem
        fields = [
            "id", "hospital_id", "test_order", "diagnostic_test",
            "manual_test_name", "manual_test_details", "test_name", "test_code",
            "processed_by_hospital_user_id",
            "price_at_order", "status", "sample_collected_at",
        ]
        read_only_fields = [
            "id", "test_name", "test_code", "processed_by_hospital_user_id",
            "price_at_order", "sample_collected_at",
        ]

    def get_test_name(self, obj):
        return obj.diagnostic_test.name if obj.diagnostic_test_id else obj.manual_test_name

    def get_test_code(self, obj):
        return obj.diagnostic_test.test_code if obj.diagnostic_test_id else ""

    def validate_manual_test_name(self, value):
        return value.strip()

    def validate(self, attrs):
        if self.instance is None and attrs.get("status", TestOrderItem.Status.ORDERED) != TestOrderItem.Status.ORDERED:
            raise serializers.ValidationError({
                "status": "New diagnostic test items must start in the ordered state."
            })
        hospital_id = attrs.get("hospital_id", getattr(self.instance, "hospital_id", None))
        if self.instance and "hospital_id" in attrs and attrs["hospital_id"] != self.instance.hospital_id:
            raise serializers.ValidationError({
                "hospital_id": "Changing hospital ownership is not allowed."
            })

        order = attrs.get("test_order", getattr(self.instance, "test_order", None))
        test = attrs.get("diagnostic_test", getattr(self.instance, "diagnostic_test", None))
        manual_name = attrs.get("manual_test_name", getattr(self.instance, "manual_test_name", ""))
        manual_details = attrs.get("manual_test_details", getattr(self.instance, "manual_test_details", ""))
        if bool(test) == bool(manual_name.strip()):
            raise serializers.ValidationError({
                "diagnostic_test": "Provide exactly one of diagnostic_test or manual_test_name."
            })
        if test and manual_details.strip():
            raise serializers.ValidationError({
                "manual_test_details": "Manual test details cannot be combined with a catalog test."
            })
        if hospital_id and order and order.hospital_id != hospital_id:
            raise serializers.ValidationError({
                "test_order": "Test order does not belong to this hospital."
            })
        if hospital_id and test and test.hospital_id != hospital_id:
            raise serializers.ValidationError({
                "diagnostic_test": "Diagnostic test does not belong to this hospital."
            })
        if self.instance and self.instance.test_order_id != getattr(order, "id", self.instance.test_order_id):
            raise serializers.ValidationError({
                "test_order": "An order item cannot be moved to another test order."
            })
        return attrs

    def create(self, validated_data):
        test = validated_data.get("diagnostic_test")
        validated_data["price_at_order"] = test.price if test else None
        instance = TestOrderItem(**validated_data)
        instance.full_clean()
        instance.save()
        return instance

    def update(self, instance, validated_data):
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.price_at_order = instance.diagnostic_test.price if instance.diagnostic_test_id else None
        instance.full_clean()
        instance.save()
        return instance


class TestOrderSerializer(serializers.ModelSerializer):
    items = TestOrderItemSerializer(many=True, read_only=True)
    patient_name = serializers.CharField(source="patient.full_name", read_only=True)
    visit_number = serializers.CharField(source="patient_visit.visit_number", read_only=True)

    class Meta:
        model = TestOrder
        fields = [
            "id", "hospital_id", "patient", "patient_name", "patient_visit",
            "visit_number", "source_type", "internal_prescription",
            "external_doctor_name", "external_hospital_name",
            "external_prescription_reference", "external_prescription_file_url",
            "status", "created_by_hospital_user_id", "created_at", "items",
        ]
        read_only_fields = ["id", "created_by_hospital_user_id", "created_at", "items"]

    def validate(self, attrs):
        hospital_id = attrs.get("hospital_id", getattr(self.instance, "hospital_id", None))
        if self.instance and "hospital_id" in attrs and attrs["hospital_id"] != self.instance.hospital_id:
            raise serializers.ValidationError({
                "hospital_id": "Changing hospital ownership is not allowed."
            })

        target_status = attrs.get("status", getattr(self.instance, "status", TestOrder.Status.PENDING))
        if self.instance is None and target_status != TestOrder.Status.PENDING:
            raise serializers.ValidationError({
                "status": "New diagnostic orders must start in the pending state."
            })
        if self.instance and target_status != self.instance.status:
            if self.instance.status in (TestOrder.Status.COMPLETED, TestOrder.Status.CANCELLED):
                raise serializers.ValidationError({"status": "A terminal order cannot change status."})
            if target_status == TestOrder.Status.CANCELLED:
                raise serializers.ValidationError({
                    "status": "Use POST /api/diagnostic/test-orders/{id}/cancel/ to cancel a test order."
                })
            raise serializers.ValidationError({
                "status": "Order status is derived from its items; cancel the order or update its items."
            })
        if self.instance and "status" in attrs and target_status == TestOrder.Status.COMPLETED:
            raise serializers.ValidationError({
                "status": "Complete the required order items to complete the diagnostic order."
            })

        patient = attrs.get("patient", getattr(self.instance, "patient", None))
        visit = attrs.get("patient_visit", getattr(self.instance, "patient_visit", None))
        source = attrs.get("source_type", getattr(self.instance, "source_type", None))
        prescription = attrs.get(
            "internal_prescription",
            getattr(self.instance, "internal_prescription", None),
        )

        if not patient:
            raise serializers.ValidationError({"patient": "Patient is required."})
        if not source:
            raise serializers.ValidationError({"source_type": "Order source is required."})
        if hospital_id and patient.hospital_id != hospital_id:
            raise serializers.ValidationError({"patient": "Patient belongs to another hospital."})
        if visit:
            if visit.hospital_id != hospital_id or visit.patient_id != patient.id:
                raise serializers.ValidationError({
                    "patient_visit": "Visit must belong to this patient and hospital."
                })

        if source == TestOrder.SourceType.INTERNAL_PRESCRIPTION:
            if not prescription:
                raise serializers.ValidationError({
                    "internal_prescription": "Select an internal prescription."
                })
            if prescription.hospital_id != hospital_id:
                raise serializers.ValidationError({
                    "internal_prescription": "Prescription belongs to another hospital."
                })
            prescription_visit = _prescription_visit(prescription)
            if not prescription_visit:
                raise serializers.ValidationError({
                    "internal_prescription": "Prescription is not linked to a valid patient visit."
                })
            if not visit:
                attrs["patient_visit"] = prescription_visit
                visit = prescription_visit
            if prescription_visit.patient_id != patient.id:
                raise serializers.ValidationError({
                    "patient": "Selected prescription belongs to another patient."
                })
            if visit and prescription_visit.id != visit.id:
                raise serializers.ValidationError({
                    "patient_visit": "Selected prescription belongs to another visit."
                })
        elif prescription:
            raise serializers.ValidationError({
                "internal_prescription": "Only internal prescription orders may select this field."
            })

        if source == TestOrder.SourceType.EXTERNAL_PRESCRIPTION:
            external_values = [
                attrs.get("external_doctor_name", getattr(self.instance, "external_doctor_name", "")),
                attrs.get("external_hospital_name", getattr(self.instance, "external_hospital_name", "")),
                attrs.get("external_prescription_reference", getattr(self.instance, "external_prescription_reference", "")),
                attrs.get("external_prescription_file_url", getattr(self.instance, "external_prescription_file_url", "")),
            ]
            if not any(external_values):
                raise serializers.ValidationError({
                    "external_prescription_reference": "Provide details for the external prescription."
                })

        if visit and (
            not self.instance
            or ("patient_visit" in attrs and attrs["patient_visit"] != self.instance.patient_visit)
        ):
            if visit.status in (PatientVisit.Status.COMPLETED, PatientVisit.Status.CANCELLED):
                raise serializers.ValidationError({
                    "patient_visit": f"Cannot create a diagnostic test order for a {visit.status} patient visit."
                })

        return attrs

    def create(self, validated_data):
        instance = TestOrder(**validated_data)
        instance.full_clean()
        instance.save()
        return instance

    def update(self, instance, validated_data):
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.full_clean()
        instance.save()
        return instance


class TestResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestResult
        fields = [
            "id", "hospital_id", "test_order_item", "entered_by_hospital_user_id",
            "parameter_name", "result_value", "unit", "reference_range", "flag",
        ]
        read_only_fields = ["id", "entered_by_hospital_user_id"]

    def validate(self, attrs):
        hospital_id = attrs.get("hospital_id", getattr(self.instance, "hospital_id", None))
        if self.instance and "hospital_id" in attrs and attrs["hospital_id"] != self.instance.hospital_id:
            raise serializers.ValidationError({
                "hospital_id": "Changing hospital ownership is not allowed."
            })

        item = attrs.get("test_order_item", getattr(self.instance, "test_order_item", None))
        if hospital_id and item and item.hospital_id != hospital_id:
            raise serializers.ValidationError({
                "test_order_item": "Test order item does not belong to this hospital."
            })
        return attrs

    def create(self, validated_data):
        instance = TestResult(**validated_data)
        instance.full_clean()
        instance.save()
        return instance

    def update(self, instance, validated_data):
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.full_clean()
        instance.save()
        return instance


class DiagnosticReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = DiagnosticReport
        fields = [
            "id", "hospital_id", "test_order", "verified_by_hospital_user_id",
            "report_number", "summary", "status", "verified_at", "released_at",
            "rejection_reason", "rejected_by_hospital_user_id", "rejected_at",
            "file_url",
        ]
        read_only_fields = [
            "id", "status", "verified_by_hospital_user_id",
            "verified_at", "released_at",
            "rejection_reason", "rejected_by_hospital_user_id", "rejected_at",
        ]

    def validate(self, attrs):
        if self.instance and (
            self.instance.status == DiagnosticReport.Status.VERIFIED
            or self.instance.released_at is not None
        ):
            raise serializers.ValidationError({
                "status": "Verified or released diagnostic reports cannot be modified."
            })

        hospital_id = attrs.get("hospital_id", getattr(self.instance, "hospital_id", None))
        if self.instance and "hospital_id" in attrs and attrs["hospital_id"] != self.instance.hospital_id:
            raise serializers.ValidationError({
                "hospital_id": "Changing hospital ownership is not allowed."
            })

        order = attrs.get("test_order", getattr(self.instance, "test_order", None))
        if hospital_id and order and order.hospital_id != hospital_id:
            raise serializers.ValidationError({
                "test_order": "Test order does not belong to this hospital."
            })
        return attrs

    def create(self, validated_data):
        instance = DiagnosticReport(**validated_data)
        instance.full_clean()
        instance.save()
        return instance

    def update(self, instance, validated_data):
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.full_clean()
        instance.save()
        return instance


class ReportDeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportDelivery
        fields = [
            "id", "hospital_id", "report", "method", "delivered_to",
            "delivered_by_hospital_user_id", "delivered_at", "notes",
        ]
        read_only_fields = ["id", "delivered_by_hospital_user_id", "delivered_at"]

    def validate(self, attrs):
        hospital_id = attrs.get("hospital_id", getattr(self.instance, "hospital_id", None))
        if self.instance and "hospital_id" in attrs and attrs["hospital_id"] != self.instance.hospital_id:
            raise serializers.ValidationError({
                "hospital_id": "Changing hospital ownership is not allowed."
            })

        report = attrs.get("report", getattr(self.instance, "report", None))
        if hospital_id and report and report.hospital_id != hospital_id:
            raise serializers.ValidationError({
                "report": "Report does not belong to this hospital."
            })
        return attrs

    def create(self, validated_data):
        instance = ReportDelivery(**validated_data)
        instance.full_clean()
        instance.save()
        return instance

    def update(self, instance, validated_data):
        for key, value in validated_data.items():
            setattr(instance, key, value)
        instance.full_clean()
        instance.save()
        return instance

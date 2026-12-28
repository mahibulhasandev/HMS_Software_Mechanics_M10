from rest_framework import serializers

from apps.workflow.models import (
    WorkflowEvent,
    WorkflowInstance,
    WorkflowTask,
    WorkflowTransition,
)


class WorkflowTaskSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkflowTask
        fields = [
            "id",
            "hospital_id",
            "workflow_id",
            "patient_visit_id",
            "department_type",
            "task_type",
            "title",
            "status",
            "is_required",
            "assigned_employee_id",
            "reference_model",
            "reference_id",
            "idempotency_key",
            "override_approved",
            "started_at",
            "completed_at",
            "cancelled_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class WorkflowEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkflowEvent
        fields = [
            "id",
            "hospital_id",
            "workflow_id",
            "event_type",
            "idempotency_key",
            "source_department",
            "source_object_id",
            "payload",
            "status",
            "attempts",
            "last_error",
            "processed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class WorkflowTransitionSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkflowTransition
        fields = [
            "id",
            "hospital_id",
            "workflow_id",
            "task_id",
            "actor_user_id",
            "actor_employee_id",
            "from_status",
            "to_status",
            "is_override",
            "reason",
            "created_at",
        ]
        read_only_fields = fields


class WorkflowInstanceDetailSerializer(serializers.ModelSerializer):
    patient_visit_status = serializers.CharField(source="patient_visit.status", read_only=True)
    tasks = WorkflowTaskSerializer(many=True, read_only=True)
    events = WorkflowEventSerializer(many=True, read_only=True)
    transitions = WorkflowTransitionSerializer(many=True, read_only=True)

    class Meta:
        model = WorkflowInstance
        fields = [
            "id",
            "hospital_id",
            "patient_id",
            "patient_visit_id",
            "patient_visit_status",
            "status",
            "started_at",
            "completed_at",
            "cancelled_at",
            "created_at",
            "updated_at",
            "tasks",
            "events",
            "transitions",
        ]
        read_only_fields = fields


class OverrideReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(required=True, allow_blank=False, trim_whitespace=True)

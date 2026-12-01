import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import DepartmentType
from apps.workflow.registry import validate_department_reference


class WorkflowInstance(models.Model):
    """
    Central encounter workflow root anchored 1-to-1 to a PatientVisit.
    Sole owner of final PatientVisit.status = COMPLETED transitions.
    """

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="workflow_instances",
    )

    patient_visit = models.OneToOneField(
        "patients.PatientVisit",
        on_delete=models.PROTECT,
        related_name="workflow_instance",
    )

    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="workflow_instances",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "workflow_instances"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["hospital", "status"], name="wf_inst_hosp_status_idx"),
            models.Index(fields=["hospital", "created_at"], name="wf_inst_hosp_created_idx"),
        ]

    def clean(self):
        if self.patient_visit_id:
            if self.hospital_id and self.patient_visit.hospital_id != self.hospital_id:
                raise ValidationError({"hospital": "WorkflowInstance hospital must match PatientVisit hospital."})
            if self.patient_id and self.patient_visit.patient_id != self.patient_id:
                raise ValidationError({"patient": "WorkflowInstance patient must match PatientVisit patient."})

    def __str__(self):
        return f"Workflow({self.patient_visit_id}) [{self.status}]"


class WorkflowTask(models.Model):
    """
    Department-scoped work item coordinated by WorkflowOrchestrator.
    References department records via validated (reference_model, reference_id).
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        READY = "ready", "Ready"
        IN_PROGRESS = "in_progress", "In Progress"
        BLOCKED = "blocked", "Blocked"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        FAILED = "failed", "Failed"

    class TaskType(models.TextChoices):
        CONSULTATION = "consultation", "Consultation"
        PHARMACY_DISPENSE = "pharmacy_dispense", "Pharmacy Dispense"
        DIAGNOSTIC_ORDER = "diagnostic_order", "Diagnostic Order"
        BILLING_SETTLEMENT = "billing_settlement", "Billing Settlement"
        CLINIC_CHECKOUT = "clinic_checkout", "Clinic Checkout"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="workflow_tasks",
    )

    workflow = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        related_name="tasks",
    )

    patient_visit = models.ForeignKey(
        "patients.PatientVisit",
        on_delete=models.PROTECT,
        related_name="workflow_tasks",
    )

    department_type = models.CharField(
        max_length=30,
        choices=DepartmentType.choices,
        db_index=True,
    )

    task_type = models.CharField(
        max_length=40,
        choices=TaskType.choices,
        db_index=True,
    )

    idempotency_key = models.CharField(max_length=160)
    title = models.CharField(max_length=200, blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    is_required = models.BooleanField(default=True)
    override_approved = models.BooleanField(default=False)

    assigned_employee = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="assigned_workflow_tasks",
        null=True,
        blank=True,
    )

    reference_model = models.CharField(max_length=80, blank=True, default="")
    reference_id = models.UUIDField(null=True, blank=True, db_index=True)

    metadata = models.JSONField(default=dict, blank=True)

    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "workflow_tasks"
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["workflow", "idempotency_key"],
                name="uq_wf_task_workflow_idempotency",
            ),
            models.UniqueConstraint(
                fields=["workflow", "task_type", "reference_id"],
                condition=models.Q(reference_id__isnull=False),
                name="uq_wf_task_ref_not_null",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(reference_model="", reference_id__isnull=True)
                    | (~models.Q(reference_model="") & models.Q(reference_id__isnull=False))
                ),
                name="ck_wf_task_ref_pair",
            ),
        ]
        indexes = [
            models.Index(fields=["hospital", "department_type", "status"], name="wf_task_hosp_dept_stat_idx"),
            models.Index(fields=["workflow", "status"], name="wf_task_wf_status_idx"),
            models.Index(fields=["assigned_employee", "status"], name="wf_task_emp_status_idx"),
        ]

    def clean(self):
        if self.workflow_id:
            if self.hospital_id and self.workflow.hospital_id != self.hospital_id:
                raise ValidationError({"hospital": "WorkflowTask hospital must match WorkflowInstance hospital."})
            if self.patient_visit_id and self.workflow.patient_visit_id != self.patient_visit_id:
                raise ValidationError({"patient_visit": "WorkflowTask patient_visit must match WorkflowInstance."})

        if self.assigned_employee_id and self.hospital_id:
            if self.assigned_employee.hospital_id != self.hospital_id:
                raise ValidationError({"assigned_employee": "Assigned employee must belong to the same hospital."})

        if self.reference_model or self.reference_id:
            validate_department_reference(
                reference_model=self.reference_model,
                reference_id=self.reference_id,
                hospital_id=self.hospital_id,
                patient_visit_id=self.patient_visit_id,
                department_type=self.department_type,
            )

    def __str__(self):
        return f"{self.task_type} ({self.status})"


class WorkflowDependency(models.Model):
    """
    Directed acyclic graph edge: `task` depends on `depends_on_task`.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="workflow_dependencies",
    )

    workflow = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        related_name="dependencies",
    )

    task = models.ForeignKey(
        WorkflowTask,
        on_delete=models.PROTECT,
        related_name="dependencies",
    )

    depends_on_task = models.ForeignKey(
        WorkflowTask,
        on_delete=models.PROTECT,
        related_name="dependents",
    )

    is_blocking = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "workflow_dependencies"
        constraints = [
            models.UniqueConstraint(
                fields=["task", "depends_on_task"],
                name="uq_wf_dep_pair",
            ),
            models.CheckConstraint(
                condition=~models.Q(task=models.F("depends_on_task")),
                name="ck_wf_dep_no_self",
            ),
        ]
        indexes = [
            models.Index(fields=["workflow", "task"], name="wf_dep_wf_task_idx"),
            models.Index(fields=["workflow", "depends_on_task"], name="wf_dep_wf_parent_idx"),
        ]

    def clean(self):
        if self.task_id and self.depends_on_task_id and self.task_id == self.depends_on_task_id:
            raise ValidationError({"depends_on_task": "A task cannot depend on itself."})

        if self.workflow_id:
            if self.hospital_id and self.workflow.hospital_id != self.hospital_id:
                raise ValidationError({"hospital": "Dependency hospital must match WorkflowInstance hospital."})
            if self.task_id and self.task.workflow_id != self.workflow_id:
                raise ValidationError({"task": "Task must belong to the same workflow."})
            if self.depends_on_task_id and self.depends_on_task.workflow_id != self.workflow_id:
                raise ValidationError({"depends_on_task": "Prerequisite task must belong to the same workflow."})

    def __str__(self):
        return f"{self.task_id} -> {self.depends_on_task_id}"


class WorkflowEvent(models.Model):
    """
    PostgreSQL-backed idempotent event ledger for savepoint-isolated processing and retry.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSED = "processed", "Processed"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="workflow_events",
    )

    workflow = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        related_name="events",
        null=True,
        blank=True,
    )

    event_type = models.CharField(max_length=80, db_index=True)
    idempotency_key = models.CharField(max_length=160)
    source_department = models.CharField(max_length=30, blank=True, default="")
    source_object_id = models.UUIDField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True, default="")
    processed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "workflow_events"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["hospital", "idempotency_key"],
                name="uq_wf_event_hospital_idempotency",
            ),
        ]
        indexes = [
            models.Index(fields=["hospital", "status", "created_at"], name="wf_evt_hosp_stat_crt_idx"),
            models.Index(fields=["workflow", "created_at"], name="wf_evt_wf_crt_idx"),
        ]

    def clean(self):
        if self.workflow_id and self.hospital_id:
            if self.workflow.hospital_id != self.hospital_id:
                raise ValidationError({"workflow": "WorkflowEvent workflow must belong to the same hospital."})

    def __str__(self):
        return f"{self.event_type} [{self.status}]"


class WorkflowTransition(models.Model):
    """
    Immutable audit log of all WorkflowInstance and WorkflowTask transitions,
    including authorized Management overrides with mandatory reason.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    hospital = models.ForeignKey(
        "hospitals.Hospital",
        on_delete=models.PROTECT,
        related_name="workflow_transitions",
    )

    workflow = models.ForeignKey(
        WorkflowInstance,
        on_delete=models.PROTECT,
        related_name="transitions",
    )

    task = models.ForeignKey(
        WorkflowTask,
        on_delete=models.PROTECT,
        related_name="transitions",
        null=True,
        blank=True,
    )

    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="workflow_transitions",
        null=True,
        blank=True,
    )

    actor_employee = models.ForeignKey(
        "core.Employee",
        on_delete=models.PROTECT,
        related_name="workflow_transitions",
        null=True,
        blank=True,
    )

    from_status = models.CharField(max_length=30)
    to_status = models.CharField(max_length=30)
    is_override = models.BooleanField(default=False, db_index=True)
    reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "workflow_transitions"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(is_override=False) | ~models.Q(reason=""),
                name="ck_wf_trans_override_reason",
            ),
        ]
        indexes = [
            models.Index(fields=["workflow", "created_at"], name="wf_trans_wf_crt_idx"),
            models.Index(fields=["task", "created_at"], name="wf_trans_task_crt_idx"),
        ]

    def clean(self):
        if self.workflow_id and self.hospital_id:
            if self.workflow.hospital_id != self.hospital_id:
                raise ValidationError({"workflow": "Transition workflow must belong to the same hospital."})

        if self.task_id:
            if self.workflow_id and self.task.workflow_id != self.workflow_id:
                raise ValidationError({"task": "Transition task must belong to the same workflow."})
            if self.hospital_id and self.task.hospital_id != self.hospital_id:
                raise ValidationError({"task": "Transition task must belong to the same hospital."})

        if self.actor_employee_id and self.hospital_id:
            if self.actor_employee.hospital_id != self.hospital_id:
                raise ValidationError({"actor_employee": "Actor employee must belong to the same hospital."})

        if self.is_override and not (self.reason and self.reason.strip()):
            raise ValidationError({"reason": "An override reason is required."})

    def __str__(self):
        return f"{self.from_status} -> {self.to_status}"
